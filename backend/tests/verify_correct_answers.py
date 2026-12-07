"""Provera prikaza tacnih odgovora studentu posle testa (exams.show_correct_answers).

Pokretanje (iz foldera backend/):
    python tests/verify_correct_answers.py

Kroz app.test_client() nad bazom iz backend/.env (potrebna migracija 23):
- GET /api/my-results/<attempt_id>: tacni odgovori samo kad je polje 1 i prosao je
  close_at (test bez close_at: odmah); polje 0 ili pre close_at -> bez tacnih odgovora;
- tudji pokusaj -> 403; student pre predaje i dalje ne dobija is_correct;
- PUT /api/exams/<id>/show-correct-answers: nastavnik svog predmeta i ADMIN (200),
  nastavnik drugog predmeta i student (403), neispravna vrednost (400), 404;
- POST /api/exams upisuje polje (podrazumevano 0).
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
    sid = db_exec("INSERT INTO subjects (code, name) VALUES (%s, %s)", (f"C{label}{TAG}"[:10], f"tmp-verify {label} {TAG}"))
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


def make_question(subject_id, label):
    qid = db_exec(
        "INSERT INTO exam_questions (subject_id, question_text, points) VALUES (%s, %s, 1)",
        (subject_id, f"tmp-verify {label} {TAG}"),
    )
    created["questions"].append(qid)
    ok = db_exec("INSERT INTO exam_answers (question_id, answer_text, is_correct) VALUES (%s, %s, 1)", (qid, f"tacno {label}"))
    bad = db_exec("INSERT INTO exam_answers (question_id, answer_text, is_correct) VALUES (%s, %s, 0)", (qid, f"netacno {label}"))
    return qid, ok, bad


def make_exam(subject_id, created_by, show, close_sql="NULL"):
    eid = db_exec(
        f"""INSERT INTO exams (title, subject_id, level, duration_minutes, close_at, show_correct_answers, is_published, created_by)
            VALUES (%s, %s, '', 30, {close_sql}, %s, 1, %s)""",
        (f"tmp-verify {TAG}", subject_id, show, created_by),
    )
    created["exams"].append(eid)
    return eid


def record(case, expected, got, ok):
    results.append((case, expected, got, "OK" if ok else "PALO"))


def run():
    client = app.test_client()

    subj_a = make_subject("A")
    subj_b = make_subject("B")
    teacher = make_user("TEACHER", "teacher-a", [subj_a])
    teacher_b = make_user("TEACHER", "teacher-b", [subj_b])
    admin = make_user("ADMIN", "admin")
    student = make_user("STUDENT", "s1", [subj_a])
    other_student = make_user("STUDENT", "s2", [subj_a])

    q1, q1_ok, q1_bad = make_question(subj_a, "q1")
    q2, q2_ok, _ = make_question(subj_a, "q2")

    exams = {
        "off": make_exam(subj_a, teacher["id"], 0),
        "on_bez_close_at": make_exam(subj_a, teacher["id"], 1),
        "on_posle_close_at": make_exam(subj_a, teacher["id"], 1, "NOW() - INTERVAL 1 MINUTE"),
        "on_pre_close_at": make_exam(subj_a, teacher["id"], 1, "NOW() + INTERVAL 1 DAY"),
    }
    for eid in exams.values():
        db_exec("INSERT INTO exam_test_questions (exam_id, question_id, order_no) VALUES (%s, %s, 1), (%s, %s, 2)", (eid, q1, eid, q2))

    # Pre predaje student ne dobija is_correct (ni kad je prikaz ukljucen).
    r = client.get(f"/api/exams/{exams['on_bez_close_at']}", headers=student["headers"])
    leaked = [a for q in (r.get_json() or {}).get("questions", []) for a in q.get("answers", []) if "is_correct" in a]
    record("pitanja pre predaje (prikaz ukljucen)", "200, bez is_correct", f"{r.status_code}, is_correct u {len(leaked)} odgovora",
           r.status_code == 200 and not leaked)

    attempts = {}
    for name, eid in exams.items():
        r = client.post(f"/api/exams/{eid}/submit", headers=student["headers"],
                        json={"answers": {str(q1): q1_bad, str(q2): q2_ok}})
        attempts[name] = (r.get_json() or {}).get("attempt_id")
        if r.status_code != 200:
            raise RuntimeError(f"predaja {name} nije uspela: {r.status_code} {r.get_json()}")

    def detail(user, attempt_id):
        return client.get(f"/api/my-results/{attempt_id}", headers=user["headers"])

    def summary(r):
        b = r.get_json() or {}
        qs = b.get("questions", [])
        return {
            "status": r.status_code,
            "visible": (b.get("attempt") or {}).get("correct_answers_visible"),
            "from_set": (b.get("attempt") or {}).get("correct_answers_from") is not None,
            "correct": [q.get("correct_answers") for q in qs],
            "raw_leak": any(k in (b.get("attempt") or {}) for k in ("show_correct_answers", "close_at")),
        }

    expected_correct = [["tacno q1"], ["tacno q2"]]
    cases = (
        ("polje 0", "off", dict(status=200, visible=False, from_set=False, correct=[None, None], raw_leak=False)),
        ("polje 1, test bez close_at", "on_bez_close_at", dict(status=200, visible=True, from_set=False, correct=expected_correct, raw_leak=False)),
        ("polje 1, posle close_at", "on_posle_close_at", dict(status=200, visible=True, from_set=False, correct=expected_correct, raw_leak=False)),
        ("polje 1, pre close_at", "on_pre_close_at", dict(status=200, visible=False, from_set=True, correct=[None, None], raw_leak=False)),
    )
    for label, name, expected in cases:
        got = summary(detail(student, attempts[name]))
        record(f"detalj rezultata: {label}", str(expected), str(got), got == expected)

    r = detail(other_student, attempts["on_bez_close_at"])
    record("tudji pokusaj", "403", f"{r.status_code} {r.get_json()}", r.status_code == 403)

    # --- ruta za ukljucivanje ---
    def put(user, eid, value):
        return client.put(f"/api/exams/{eid}/show-correct-answers", headers=user["headers"], json={"show_correct_answers": value})

    def flag(eid):
        return db_one("SELECT show_correct_answers AS f FROM exams WHERE id = %s", (eid,))["f"]

    r = put(teacher_b, exams["off"], True)
    record("nastavnik drugog predmeta menja polje", "403, polje 0", f"{r.status_code}, polje {flag(exams['off'])}",
           r.status_code == 403 and flag(exams["off"]) == 0)
    r = put(student, exams["off"], True)
    record("student menja polje", "403, polje 0", f"{r.status_code}, polje {flag(exams['off'])}", r.status_code == 403 and flag(exams["off"]) == 0)
    r = put(teacher, exams["off"], "abc")
    record("neispravna vrednost", "400, polje 0", f"{r.status_code}, polje {flag(exams['off'])}", r.status_code == 400 and flag(exams["off"]) == 0)
    missing = db_one("SELECT COALESCE(MAX(id), 0) AS m FROM exams")["m"] + 100000
    record("nepostojeci test", "404", str(put(admin, missing, True).status_code), put(admin, missing, True).status_code == 404)

    r = put(teacher, exams["off"], True)
    got = summary(detail(student, attempts["off"]))
    record("nastavnik svog predmeta ukljucuje (test bez close_at)", "200, polje 1, odgovori vidljivi",
           f"{r.status_code}, polje {flag(exams['off'])}, vidljivo {got['visible']}",
           r.status_code == 200 and flag(exams["off"]) == 1 and got["visible"] is True and got["correct"] == expected_correct)
    r = put(admin, exams["off"], False)
    got = summary(detail(student, attempts["off"]))
    record("ADMIN iskljucuje", "200, polje 0, odgovori skriveni", f"{r.status_code}, polje {flag(exams['off'])}, vidljivo {got['visible']}",
           r.status_code == 200 and flag(exams["off"]) == 0 and got["visible"] is False and got["correct"] == [None, None])

    # --- pravljenje testa ---
    for label, body, expected in (("POST /api/exams sa show_correct_answers", {"show_correct_answers": True}, 1),
                                  ("POST /api/exams bez polja", {}, 0)):
        r = client.post("/api/exams", headers=teacher["headers"], json={"title": f"tmp-verify {TAG}", "subject_id": subj_a, **body})
        eid = (r.get_json() or {}).get("exam_id")
        if eid:
            created["exams"].append(eid)
        record(label, f"201, polje {expected}", f"{r.status_code}, polje {flag(eid) if eid else None}",
               r.status_code == 201 and eid and flag(eid) == expected)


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
    record("broj redova pre i posle", str(before), str(after), before == after)
    sys.exit(1 if print_table() else 0)
