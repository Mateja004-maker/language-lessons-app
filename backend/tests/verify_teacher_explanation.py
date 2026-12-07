"""Provera objasnjenja nastavnika uz pitanje (exam_questions.teacher_explanation, migracija 24).

Pokretanje (iz foldera backend/):
    python tests/verify_teacher_explanation.py

Kroz app.test_client() nad bazom iz backend/.env:
- PUT /api/questions/<id>/teacher-explanation: upis i izmena za MC, otvoreno i
  programsko pitanje; null/prazno brise; tudji predmet i student 403; 404; 400;
- pitanje iz referentnog skupa SME da dobije objasnjenje (nema zakljucavanja),
  a izmena teksta istog pitanja i dalje vraca 409;
- student ne dobija polje pre predaje (GET /api/exams/<id>, /start), a posle predaje
  ga vidi u GET /api/my-results/<id>; tudji pokusaj 403;
- AI objasnjenje: resolve_explanation_source daje isti izvor sa i bez objasnjenja
  nastavnika (tekst nastavnika ne ulazi u prompt).
Privremeni podaci se brisu na kraju; broj redova se poredi pre i posle.
"""
import json
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask_jwt_extended import create_access_token  # noqa: E402

from app import app, get_db_connection, resolve_explanation_source  # noqa: E402

ROLE_IDS = {"ADMIN": 1, "TEACHER": 2, "STUDENT": 3}
SUBJECT_TABLES = {"STUDENT": ("student_subjects", "student_id"), "TEACHER": ("teacher_subjects", "teacher_id")}
COUNTED_TABLES = ("users", "subjects", "exams", "exam_questions", "exam_answers", "exam_question_test_cases",
                  "exam_test_questions", "exam_attempts", "exam_attempt_answers", "reference_sets",
                  "reference_set_questions", "student_subjects", "teacher_subjects")

TAG = uuid.uuid4().hex[:6]
created = {k: [] for k in ("subjects", "users", "exams", "questions", "reference_sets")}
results = []
SECRET = f"OBJASNJENJE-{TAG}"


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
    sid = db_exec("INSERT INTO subjects (code, name) VALUES (%s, %s)", (f"E{label}{TAG}"[:10], f"tmp-verify {label} {TAG}"))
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


def make_question(subject_id, label, answers=(), reference_solution=None):
    qid = db_exec("INSERT INTO exam_questions (subject_id, question_text, reference_solution, points) VALUES (%s, %s, %s, 1)",
                  (subject_id, f"tmp-verify {label} {TAG}", reference_solution))
    created["questions"].append(qid)
    ids = [db_exec("INSERT INTO exam_answers (question_id, answer_text, is_correct) VALUES (%s, %s, %s)", (qid, t, int(ok)))
           for t, ok in answers]
    return qid, ids


def explanation_of(qid):
    return db_one("SELECT teacher_explanation AS t FROM exam_questions WHERE id = %s", (qid,))["t"]


def sources(qid):
    """resolve_explanation_source za oba rezima (samo cita)."""
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT * FROM exam_questions WHERE id = %s", (qid,))
        question = cur.fetchone()
        return {mode: resolve_explanation_source(cur, question, mode) for mode in ("mode_a", "mode_b")}
    finally:
        cur.close()
        conn.close()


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

    q_mc, (a_ok, _) = make_question(subj_a, "mc", [("tacno", True), ("netacno", False)])
    q_open, _ = make_question(subj_a, "otvoreno")
    q_prog, _ = make_question(subj_a, "programsko", reference_solution="print(int(input()) * 2)\n")
    db_exec("INSERT INTO exam_question_test_cases (question_id, input_data, expected_output, order_no) VALUES (%s, '2', '4', 0)", (q_prog,))
    q_locked, _ = make_question(subj_a, "referentni skup", [("da", True), ("ne", False)])
    q_other, _ = make_question(subj_b, "tudje")
    rs = db_exec("INSERT INTO reference_sets (name, subject_id) VALUES (%s, %s)", (f"tmp-verify {TAG}", subj_a))
    created["reference_sets"].append(rs)
    db_exec("INSERT INTO reference_set_questions (reference_set_id, question_id, order_no) VALUES (%s, %s, 1)", (rs, q_locked))

    def put(user, qid, payload):
        return client.put(f"/api/questions/{qid}/teacher-explanation", headers=user["headers"], json=payload)

    # izvor za AI objasnjenje pre upisa objasnjenja nastavnika
    sources_before = {qid: sources(qid) for qid in (q_mc, q_prog)}

    # --- upis i izmena ---
    for label, user, qid in (("MC", teacher, q_mc), ("otvoreno", teacher, q_open), ("programsko", admin, q_prog)):
        r = put(user, qid, {"teacher_explanation": f"  {SECRET} {label}  "})
        record(f"upis objasnjenja: {label}", "200, sacuvano bez razmaka na krajevima", f"{r.status_code}, {explanation_of(qid)!r}",
               r.status_code == 200 and explanation_of(qid) == f"{SECRET} {label}")
    r = put(teacher, q_open, {"teacher_explanation": f"{SECRET} izmenjeno"})
    record("izmena objasnjenja", "200, novi tekst", f"{r.status_code}, {explanation_of(q_open)!r}",
           r.status_code == 200 and explanation_of(q_open) == f"{SECRET} izmenjeno")

    r = client.get(f"/api/subjects/{subj_a}/questions", headers=teacher["headers"])
    by_id = {q["id"]: q for q in r.get_json() or []}
    record("banka pitanja vraca teacher_explanation (nastavnik)", "tekst kod MC", str(by_id.get(q_mc, {}).get("teacher_explanation")),
           by_id.get(q_mc, {}).get("teacher_explanation") == f"{SECRET} MC")

    # --- pitanje iz eksperimenta: objasnjenje sme, tekst ne ---
    r = put(teacher, q_locked, {"teacher_explanation": f"{SECRET} eksperiment"})
    record("pitanje iz referentnog skupa dobija objasnjenje", "200 (bez zakljucavanja)", f"{r.status_code}, {explanation_of(q_locked)!r}",
           r.status_code == 200 and explanation_of(q_locked) == f"{SECRET} eksperiment")
    r = client.put(f"/api/questions/{q_locked}", headers=teacher["headers"], json={"question_text": "izmenjen tekst", "points": 1})
    record("isto pitanje: izmena teksta i dalje zakljucana", "409", str(r.status_code), r.status_code == 409)

    # --- odbijeno ---
    for label, user, qid, payload, status in (
        ("nastavnik drugog predmeta", teacher_b, q_open, {"teacher_explanation": "x"}, 403),
        ("nastavnik, pitanje tudjeg predmeta", teacher, q_other, {"teacher_explanation": "x"}, 403),
        ("student", student, q_open, {"teacher_explanation": "x"}, 403),
        ("vrednost nije tekst", teacher, q_open, {"teacher_explanation": 5}, 400),
        ("telo bez teacher_explanation", teacher, q_open, {}, 400),
        ("predugacak tekst", teacher, q_open, {"teacher_explanation": "x" * 20001}, 400),
    ):
        r = put(user, qid, payload)
        record(f"odbijeno: {label}", str(status), f"{r.status_code} {(r.get_json() or {}).get('error')}", r.status_code == status)
    missing = db_one("SELECT COALESCE(MAX(id), 0) AS m FROM exam_questions")["m"] + 100000
    r = put(admin, missing, {"teacher_explanation": "x"})
    record("nepostojece pitanje", "404", str(r.status_code), r.status_code == 404)
    record("odbijeni zahtevi ne menjaju objasnjenje", f"{SECRET} izmenjeno / None", f"{explanation_of(q_open)!r} / {explanation_of(q_other)!r}",
           explanation_of(q_open) == f"{SECRET} izmenjeno" and explanation_of(q_other) is None)

    # --- AI objasnjenje: isti izvor, tekst nastavnika ne ulazi u prompt ---
    sources_after = {qid: sources(qid) for qid in (q_mc, q_prog)}
    record("resolve_explanation_source nepromenjen (MC i programsko, oba rezima)", "isto, bez teksta nastavnika",
           f"isto={sources_after == sources_before}, sadrzi={SECRET in json.dumps(sources_after, ensure_ascii=False)}",
           sources_after == sources_before and SECRET not in json.dumps(sources_after, ensure_ascii=False))

    # --- student: pre predaje nema polja, posle predaje ga vidi ---
    exam = db_exec("INSERT INTO exams (title, subject_id, level, duration_minutes, is_published, created_by) VALUES (%s, %s, '', 30, 1, %s)",
                   (f"tmp-verify {TAG}", subj_a, teacher["id"]))
    created["exams"].append(exam)
    for order_no, qid in enumerate((q_mc, q_open), start=1):
        db_exec("INSERT INTO exam_test_questions (exam_id, question_id, order_no) VALUES (%s, %s, %s)", (exam, qid, order_no))

    r = client.post(f"/api/exams/{exam}/start", headers=student["headers"])
    raw_start = r.get_data(as_text=True)
    r = client.get(f"/api/exams/{exam}", headers=student["headers"])
    raw = r.get_data(as_text=True)
    record("student pre predaje (GET testa i /start)", "200, nema teacher_explanation ni teksta",
           f"{r.status_code}, polje={'teacher_explanation' in raw or 'teacher_explanation' in raw_start}, tekst={SECRET in raw or SECRET in raw_start}",
           r.status_code == 200 and "teacher_explanation" not in raw and SECRET not in raw
           and "teacher_explanation" not in raw_start and SECRET not in raw_start)

    r = client.post(f"/api/exams/{exam}/submit", headers=student["headers"], json={"answers": {str(q_mc): a_ok}})
    attempt_id = (r.get_json() or {}).get("attempt_id")
    r = client.get(f"/api/my-results/{attempt_id}", headers=student["headers"])
    got = {q["question_id"]: q.get("teacher_explanation") for q in (r.get_json() or {}).get("questions", [])}
    record("student posle predaje vidi objasnjenje kod pitanja", "MC i otvoreno",
           str(got), r.status_code == 200 and got == {q_mc: f"{SECRET} MC", q_open: f"{SECRET} izmenjeno"})
    r = client.get(f"/api/my-results/{attempt_id}", headers=other_student["headers"])
    record("tudji pokusaj", "403, bez teksta", f"{r.status_code}, tekst={SECRET in r.get_data(as_text=True)}",
           r.status_code == 403 and SECRET not in r.get_data(as_text=True))

    # --- brisanje ---
    r = put(teacher, q_open, {"teacher_explanation": None})
    r2 = put(teacher, q_mc, {"teacher_explanation": "   "})
    record("null i prazan tekst brisu objasnjenje", "200/200, NULL", f"{r.status_code}/{r2.status_code}, {explanation_of(q_open)}/{explanation_of(q_mc)}",
           r.status_code == 200 and r2.status_code == 200 and explanation_of(q_open) is None and explanation_of(q_mc) is None)


def cleanup():
    def ph(ids):
        return ",".join(["%s"] * len(ids))

    c = created
    if c["exams"]:
        db_exec(f"DELETE eaa FROM exam_attempt_answers eaa JOIN exam_attempts ea ON ea.id = eaa.attempt_id WHERE ea.exam_id IN ({ph(c['exams'])})", c["exams"])
        db_exec(f"DELETE FROM exam_attempts WHERE exam_id IN ({ph(c['exams'])})", c["exams"])
        db_exec(f"DELETE FROM exam_test_questions WHERE exam_id IN ({ph(c['exams'])})", c["exams"])
        db_exec(f"DELETE FROM exams WHERE id IN ({ph(c['exams'])})", c["exams"])
    if c["reference_sets"]:
        db_exec(f"DELETE FROM reference_set_questions WHERE reference_set_id IN ({ph(c['reference_sets'])})", c["reference_sets"])
        db_exec(f"DELETE FROM reference_sets WHERE id IN ({ph(c['reference_sets'])})", c["reference_sets"])
    if c["questions"]:
        db_exec(f"DELETE FROM exam_question_test_cases WHERE question_id IN ({ph(c['questions'])})", c["questions"])
        db_exec(f"DELETE FROM exam_answers WHERE question_id IN ({ph(c['questions'])})", c["questions"])
        db_exec(f"DELETE FROM exam_questions WHERE id IN ({ph(c['questions'])})", c["questions"])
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
