"""Provera analize po pitanjima: GET /api/exams/<id>/question-stats.

Pokretanje (iz foldera backend/):
    python tests/verify_question_stats.py

Kroz app.test_client() nad bazom iz backend/.env. Studenti predaju test
pravom rutom (POST /api/exams/<id>/submit) sa poznatim odgovorima, pa se
proverava:
- broj predatih pokusaja, odgovorenih i tacnih, procenat tacnih;
- raspodela izabranih odgovora i najcesci pogresan odgovor (i nereseno);
- neodgovorena pitanja i pitanje bez ponudjenih odgovora;
- IN_PROGRESS pokusaj i pokusaj istog pitanja u DRUGOM testu se ne broje;
- test bez pokusaja; prava pristupa (403 tudji predmet i STUDENT, 404);
- ruta samo cita (broj redova isti pre i posle poziva).
Privremeni podaci se brisu na kraju; broj redova se poredi pre i posle.
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask_jwt_extended import create_access_token  # noqa: E402

from app import app, get_db_connection  # noqa: E402

ROLE_IDS = {"ADMIN": 1, "TEACHER": 2, "STUDENT": 3}
SUBJECT_TABLES = {"STUDENT": ("student_subjects", "student_id"), "TEACHER": ("teacher_subjects", "teacher_id")}
COUNTED_TABLES = ("users", "subjects", "exams", "exam_questions", "exam_answers", "exam_test_questions",
                  "exam_attempts", "exam_attempt_answers", "student_subjects", "teacher_subjects")

TAG = uuid.uuid4().hex[:6]
created = {k: [] for k in ("subjects", "users", "exams", "questions")}
results = []


def db_exec(sql, params=()):
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        conn.commit()
        return cur.lastrowid
    finally:
        cur.close()
        conn.close()


def db_one(sql, params=()):
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(sql, params)
        return cur.fetchone()
    finally:
        cur.close()
        conn.close()


def counts():
    return {t: db_one(f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in COUNTED_TABLES}


def make_subject(label):
    sid = db_exec("INSERT INTO subjects (code, name) VALUES (%s, %s)", (f"S{label}{TAG}"[:10], f"tmp-verify {label} {TAG}"))
    created["subjects"].append(sid)
    return sid


def make_user(role, label, subject_ids=()):
    uid = db_exec(
        "INSERT INTO users (email, password_hash, role_id, display_name, is_active) VALUES (%s, '!', %s, %s, 1)",
        (f"tmp-verify-{TAG}-{label}@example.invalid", ROLE_IDS[role], f"tmp {label}"),
    )
    created["users"].append(uid)
    if role in SUBJECT_TABLES:
        table, column = SUBJECT_TABLES[role]
        for sid in subject_ids:
            db_exec(f"INSERT INTO {table} ({column}, subject_id) VALUES (%s, %s)", (uid, sid))
    with app.app_context():
        token = create_access_token(identity=str(uid), additional_claims={"role": role, "email": f"tmp-{label}"})
    return {"id": uid, "headers": {"Authorization": f"Bearer {token}"}}


def make_exam(subject_id, created_by):
    eid = db_exec(
        "INSERT INTO exams (title, subject_id, level, duration_minutes, is_published, created_by) VALUES (%s, %s, '', 30, 1, %s)",
        (f"tmp-verify {TAG}", subject_id, created_by),
    )
    created["exams"].append(eid)
    return eid


def make_question(subject_id, label, answers):
    """answers: lista (tekst, is_correct). Vraca (question_id, {tekst: answer_id})."""
    qid = db_exec(
        "INSERT INTO exam_questions (subject_id, question_text, points) VALUES (%s, %s, 1)",
        (subject_id, f"tmp-verify {label} {TAG}"),
    )
    created["questions"].append(qid)
    ids = {}
    for text, ok in answers:
        ids[text] = db_exec("INSERT INTO exam_answers (question_id, answer_text, is_correct) VALUES (%s, %s, %s)", (qid, text, int(ok)))
    return qid, ids


def attach(exam_id, question_id, order_no):
    db_exec("INSERT INTO exam_test_questions (exam_id, question_id, order_no) VALUES (%s, %s, %s)", (exam_id, question_id, order_no))


def record(case, expected, got, ok):
    results.append((case, expected, got, "OK" if ok else "PALO"))


def run():
    client = app.test_client()

    subj_a = make_subject("A")
    subj_b = make_subject("B")
    teacher_a = make_user("TEACHER", "teacher-a", [subj_a])
    teacher_b = make_user("TEACHER", "teacher-b", [subj_b])
    admin = make_user("ADMIN", "admin")
    students = [make_user("STUDENT", f"s{i}", [subj_a]) for i in range(1, 6)]
    s1, s2, s3, s_progress, s_other = students

    q1, a1 = make_question(subj_a, "q1", [("q1 tacan", True), ("q1 los A", False), ("q1 los B", False)])
    q2, a2 = make_question(subj_a, "q2", [("q2 tacan", True), ("q2 los", False)])
    q3, _ = make_question(subj_a, "q3 bez odgovora", [])
    q4, a4 = make_question(subj_a, "q4 nereseno", [("q4 tacan", True), ("q4 los 1", False), ("q4 los 2", False)])

    exam = make_exam(subj_a, teacher_a["id"])
    for order_no, qid in enumerate((q1, q2, q3, q4), start=1):
        attach(exam, qid, order_no)
    exam_other = make_exam(subj_a, teacher_a["id"])  # isto pitanje q1 u drugom testu
    attach(exam_other, q1, 1)
    exam_empty = make_exam(subj_a, teacher_a["id"])
    attach(exam_empty, q2, 1)

    def submit(exam_id, student, answers):
        r = client.post(f"/api/exams/{exam_id}/submit", headers=student["headers"], json={"answers": {str(k): v for k, v in answers.items()}})
        if r.status_code != 200:
            raise RuntimeError(f"predaja nije uspela: {r.status_code} {r.get_json()}")

    submit(exam, s1, {q1: a1["q1 tacan"], q2: a2["q2 tacan"], q4: a4["q4 los 2"]})
    submit(exam, s2, {q1: a1["q1 los A"], q4: a4["q4 los 1"]})          # q2 bez odgovora
    submit(exam, s3, {q1: a1["q1 los A"], q2: a2["q2 los"], q4: a4["q4 tacan"]})
    submit(exam_other, s_other, {q1: a1["q1 los B"]})                    # drugi test: ne broji se
    attempt = db_exec("INSERT INTO exam_attempts (exam_id, student_id, status) VALUES (%s, %s, 'IN_PROGRESS')", (exam, s_progress["id"]))
    db_exec("INSERT INTO exam_attempt_answers (attempt_id, question_id, answer_id, is_correct, points_awarded) VALUES (%s, %s, %s, 0, 0)",
            (attempt, q1, a1["q1 los B"]))                               # IN_PROGRESS: ne broji se

    def stats(user, exam_id):
        return client.get(f"/api/exams/{exam_id}/question-stats", headers=user["headers"])

    before = counts()
    r = stats(teacher_a, exam)
    body = r.get_json() or {}
    after = counts()
    record("ruta samo cita (broj redova pre/posle poziva)", "isti", "isti" if before == after else f"{before} -> {after}", before == after)
    record("TEACHER svog predmeta", "200, 3 predata pokusaja", f"{r.status_code}, attempts={body.get('attempts')}",
           r.status_code == 200 and body.get("attempts") == 3)

    by_id = {q["question_id"]: q for q in body.get("questions", [])}
    record("redosled pitanja (order_no)", str([q1, q2, q3, q4]), str([q["question_id"] for q in body.get("questions", [])]),
           [q["question_id"] for q in body.get("questions", [])] == [q1, q2, q3, q4])

    def chosen(q):
        return {a["answer_text"]: a["chosen"] for a in q.get("answers", [])}

    def mcw(q):
        m = q.get("most_common_wrong")
        return (m["answer_text"], m["chosen"]) if m else None

    expected = {
        q1: dict(answered=3, correct=1, pct=33.3, chosen={"q1 tacan": 1, "q1 los A": 2, "q1 los B": 0}, mcw=("q1 los A", 2)),
        q2: dict(answered=2, correct=1, pct=33.3, chosen={"q2 tacan": 1, "q2 los": 1}, mcw=("q2 los", 1)),
        q3: dict(answered=0, correct=0, pct=0.0, chosen={}, mcw=None),
        q4: dict(answered=3, correct=1, pct=33.3, chosen={"q4 tacan": 1, "q4 los 1": 1, "q4 los 2": 1}, mcw=("q4 los 1", 1)),
    }
    labels = {q1: "q1 (IN_PROGRESS i drugi test se ne broje)", q2: "q2 (jedan bez odgovora)",
              q3: "q3 (bez ponudjenih odgovora)", q4: "q4 (nereseno: manji id)"}
    for qid, exp in expected.items():
        q = by_id.get(qid, {})
        got = dict(answered=q.get("answered"), correct=q.get("correct"), pct=q.get("correct_pct"), chosen=chosen(q), mcw=mcw(q))
        record(labels[qid], str(exp), str(got), got == exp)

    correct_flags = {a["answer_text"]: a["is_correct"] for a in by_id.get(q1, {}).get("answers", [])}
    record("oznaka tacnog odgovora u raspodeli", "{'q1 tacan': True, ...False}", str(correct_flags),
           correct_flags == {"q1 tacan": True, "q1 los A": False, "q1 los B": False})

    r = stats(teacher_a, exam_empty)
    body = r.get_json() or {}
    q = (body.get("questions") or [{}])[0]
    record("test bez pokusaja", "200, attempts=0, pct=None, chosen 0, bez najcesceg",
           f"{r.status_code}, attempts={body.get('attempts')}, pct={q.get('correct_pct')}, chosen={chosen(q)}, mcw={mcw(q)}",
           r.status_code == 200 and body.get("attempts") == 0 and q.get("correct_pct") is None
           and set(chosen(q).values()) == {0} and mcw(q) is None)

    r = stats(admin, exam)
    record("ADMIN", "200", str(r.status_code), r.status_code == 200 and (r.get_json() or {}).get("attempts") == 3)
    r = stats(teacher_b, exam)
    record("TEACHER drugog predmeta", "403", f"{r.status_code} {r.get_json()}", r.status_code == 403)
    r = stats(s1, exam)
    record("STUDENT", "403", f"{r.status_code} {r.get_json()}", r.status_code == 403)
    missing = db_one("SELECT COALESCE(MAX(id), 0) AS m FROM exams")["m"] + 100000
    r = stats(admin, missing)
    record("nepostojeci test", "404", f"{r.status_code} {r.get_json()}", r.status_code == 404)


def cleanup():
    def ph(ids):
        return ",".join(["%s"] * len(ids))

    c = created
    if c["exams"]:
        db_exec(f"DELETE eaa FROM exam_attempt_answers eaa JOIN exam_attempts ea ON ea.id = eaa.attempt_id WHERE ea.exam_id IN ({ph(c['exams'])})", c["exams"])
        db_exec(f"DELETE FROM exam_attempts WHERE exam_id IN ({ph(c['exams'])})", c["exams"])
        db_exec(f"DELETE FROM exam_test_questions WHERE exam_id IN ({ph(c['exams'])})", c["exams"])
    if c["questions"]:
        db_exec(f"DELETE FROM exam_test_questions WHERE question_id IN ({ph(c['questions'])})", c["questions"])
        db_exec(f"DELETE FROM exam_answers WHERE question_id IN ({ph(c['questions'])})", c["questions"])
        db_exec(f"DELETE FROM exam_questions WHERE id IN ({ph(c['questions'])})", c["questions"])
    if c["exams"]:
        db_exec(f"DELETE FROM exams WHERE id IN ({ph(c['exams'])})", c["exams"])
    if c["users"]:
        db_exec(f"DELETE FROM student_subjects WHERE student_id IN ({ph(c['users'])})", c["users"])
        db_exec(f"DELETE FROM teacher_subjects WHERE teacher_id IN ({ph(c['users'])})", c["users"])
        db_exec(f"DELETE FROM users WHERE id IN ({ph(c['users'])})", c["users"])
    if c["subjects"]:
        db_exec(f"DELETE FROM subjects WHERE id IN ({ph(c['subjects'])})", c["subjects"])


def print_table():
    headers = ("Slucaj", "Ocekivano", "Dobijeno", "")
    rows = [(c, e, g if len(g) <= 90 else g[:87] + "...", s) for c, e, g, s in results]
    widths = [max(len(str(r[i])) for r in rows + [headers]) for i in range(4)]
    line = " | ".join(h.ljust(w) for h, w in zip(headers, widths))
    print(line)
    print("-" * len(line))
    for r in rows:
        print(" | ".join(str(v).ljust(w) for v, w in zip(r, widths)))
    failed = sum(1 for r in results if r[3] != "OK")
    print(f"\nUkupno: {len(results)}, palo: {failed}")
    return failed


if __name__ == "__main__":
    before = counts()
    try:
        run()
    finally:
        cleanup()
    after = counts()
    record("broj redova pre i posle testa", str(before), str(after), before == after)
    sys.exit(1 if print_table() else 0)
