"""Provera otvorenih pitanja u testu i rucnog ocenjivanja (migracija 25).

Pokretanje (iz foldera backend/):
    python tests/verify_open_questions.py

Kroz app.test_client() nad bazom iz backend/.env:
- objavljivanje: MC + otvoreno pitanje prolazi; programsko i MC sa jednim odgovorom ne;
- predaja: text_answers uz answers; needs_grading, score samo MC; prazan tekst = bez odgovora;
- odbijeni zahtevi (text_answers za MC / pitanje van testa / predugacak / los oblik / oba kljuca);
- "ceka ocenu" u rezultatima nastavnika, my-results, spisku testova studenta, Excel izvozu,
  detalju rezultata i analizi po pitanjima (neocenjen odgovor se ne broji kao netacan);
- GET /api/exams/<id>/grading i PUT /api/attempt-answers/<id>/grade: prava, opseg poena,
  izmena ocene, ponovni zbir score i needs_grading, istovremeno ocenjivanje istog pokusaja;
- AI objasnjenje: student posle predaje i dalje prolazi proveru student_completed_question.
Privremeni podaci se brisu na kraju; broj redova se poredi pre i posle.
"""
import io
import os
import sys
import threading
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask_jwt_extended import create_access_token  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

from app import app, get_db_connection, TEXT_ANSWER_MAX_CHARS  # noqa: E402

ROLE_IDS = {"ADMIN": 1, "TEACHER": 2, "STUDENT": 3}
SUBJECT_TABLES = {"STUDENT": ("student_subjects", "student_id"), "TEACHER": ("teacher_subjects", "teacher_id")}
COUNTED_TABLES = ("users", "subjects", "exams", "exam_questions", "exam_answers", "exam_question_test_cases",
                  "exam_test_questions", "exam_attempts", "exam_attempt_answers", "student_subjects", "teacher_subjects")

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


def db_all(sql, params=()):
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(sql, params)
        return cur.fetchall()
    finally:
        cur.close()
        conn.close()


def counts():
    return {t: db_one(f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in COUNTED_TABLES}


def make_subject(label):
    sid = db_exec("INSERT INTO subjects (code, name) VALUES (%s, %s)", (f"O{label}{TAG}"[:10], f"tmp-verify {label} {TAG}"))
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


def make_question(subject_id, label, points, answers=(), test_case=False):
    qid = db_exec("INSERT INTO exam_questions (subject_id, question_text, points) VALUES (%s, %s, %s)",
                  (subject_id, f"tmp-verify {label} {TAG}", points))
    created["questions"].append(qid)
    ids = [db_exec("INSERT INTO exam_answers (question_id, answer_text, is_correct) VALUES (%s, %s, %s)", (qid, t, int(ok)))
           for t, ok in answers]
    if test_case:
        db_exec("INSERT INTO exam_question_test_cases (question_id, input_data, expected_output, order_no) VALUES (%s, '1', '2', 0)", (qid,))
    return qid, ids


def make_exam(subject_id, created_by, question_ids):
    eid = db_exec("INSERT INTO exams (title, subject_id, level, duration_minutes, is_published, created_by) VALUES (%s, %s, '', 30, 0, %s)",
                  (f"tmp-verify {TAG}", subject_id, created_by))
    created["exams"].append(eid)
    for order_no, qid in enumerate(question_ids, start=1):
        db_exec("INSERT INTO exam_test_questions (exam_id, question_id, order_no) VALUES (%s, %s, %s)", (eid, qid, order_no))
    return eid


def attempt_of(exam_id, student):
    return db_one("SELECT * FROM exam_attempts WHERE exam_id = %s AND student_id = %s", (exam_id, student["id"]))


def record(case, expected, got, ok):
    results.append((case, expected, got, "OK" if ok else "PALO"))


def run():
    client = app.test_client()

    def body(r):
        return r.get_json() or {}

    subj = make_subject("A")
    subj_b = make_subject("B")
    teacher = make_user("TEACHER", "teacher-a", [subj])
    teacher_b = make_user("TEACHER", "teacher-b", [subj_b])
    admin = make_user("ADMIN", "admin")
    s1, s2, s3, s4, s5 = (make_user("STUDENT", f"s{i}", [subj]) for i in range(1, 6))

    q_mc, (mc_ok, mc_bad) = make_question(subj, "mc", 2, [("tacno", True), ("netacno", False)])
    q_open, _ = make_question(subj, "otvoreno", 3)
    q_open2, _ = make_question(subj, "otvoreno 2", 2)
    q_prog, _ = make_question(subj, "programsko", 1, test_case=True)
    q_one, _ = make_question(subj, "mc sa jednim odgovorom", 1, [("jedini", True)])
    q_outside, _ = make_question(subj, "van testa", 1)

    # --- objavljivanje ---
    exam = make_exam(subj, teacher["id"], [q_mc, q_open, q_open2])
    exam_prog = make_exam(subj, teacher["id"], [q_mc, q_prog])
    exam_one = make_exam(subj, teacher["id"], [q_mc, q_one])
    r = client.put(f"/api/exams/{exam}/publish", headers=teacher["headers"])
    record("objavljivanje: MC + otvorena pitanja", "200", f"{r.status_code} {body(r).get('error')}", r.status_code == 200)
    r = client.put(f"/api/exams/{exam_prog}/publish", headers=teacher["headers"])
    record("objavljivanje: programski zadatak (faza 1)", "400", f"{r.status_code} {body(r).get('error')}", r.status_code == 400)
    r = client.put(f"/api/exams/{exam_one}/publish", headers=teacher["headers"])
    record("objavljivanje: MC sa jednim odgovorom i dalje odbijeno", "400", f"{r.status_code} {body(r).get('error')}", r.status_code == 400)

    r = client.get(f"/api/exams/{exam}", headers=s1["headers"])
    types = {q["id"]: q.get("question_type") for q in body(r).get("questions", [])}
    leaked = any("is_correct" in a for q in body(r).get("questions", []) for a in q.get("answers", []))
    record("student vidi vrstu pitanja, bez is_correct", "mc/open/open", f"{r.status_code}, {types}, is_correct={leaked}",
           r.status_code == 200 and types == {q_mc: "mc", q_open: "open", q_open2: "open"} and not leaked)

    def submit(student, answers=None, text_answers=None, extra=None):
        payload = {"answers": {str(k): v for k, v in (answers or {}).items()}}
        if text_answers is not None:
            payload["text_answers"] = {str(k): v for k, v in text_answers.items()} if isinstance(text_answers, dict) else text_answers
        payload.update(extra or {})
        return client.post(f"/api/exams/{exam}/submit", headers=student["headers"], json=payload)

    # --- odbijene predaje (nista se ne upisuje) ---
    for label, kwargs in (
        ("text_answers za MC pitanje", dict(text_answers={q_mc: "tekst"})),
        ("text_answers za pitanje van testa", dict(text_answers={q_outside: "tekst"})),
        ("predugacak odgovor", dict(text_answers={q_open: "x" * (TEXT_ANSWER_MAX_CHARS + 1)})),
        ("text_answers nije objekat", dict(text_answers=["tekst"])),
        ("vrednost nije tekst", dict(text_answers={q_open: 5})),
        ("isto pitanje i u answers i u text_answers", dict(answers={q_open: mc_ok}, text_answers={q_open: "x"})),
    ):
        r = submit(s3, **kwargs)
        record(f"odbijeno: {label}", "400, bez pokusaja", f"{r.status_code} {body(r).get('error')}, pokusaj={attempt_of(exam, s3) is not None}",
               r.status_code == 400 and attempt_of(exam, s3) is None)

    # --- predaja sa otvorenim odgovorom ---
    r = submit(s1, answers={q_mc: mc_ok}, text_answers={q_open: "  Moj odgovor  ", q_open2: "   "})
    a1 = attempt_of(exam, s1)
    rows = db_all("SELECT question_id, answer_id, answer_text, points_awarded, graded_at FROM exam_attempt_answers WHERE attempt_id = %s ORDER BY question_id", (a1["id"],))
    by_q = {x["question_id"]: x for x in rows}
    ok = (r.status_code == 200 and body(r).get("score") == 2 and str(body(r).get("total")) == "7" and body(r).get("needs_grading") is True
          and a1["needs_grading"] == 1 and a1["score"] == 2 and a1["status"] == "COMPLETED"
          and set(by_q) == {q_mc, q_open} and by_q[q_open]["answer_id"] is None and by_q[q_open]["answer_text"] == "Moj odgovor"
          and by_q[q_open]["graded_at"] is None and by_q[q_open]["points_awarded"] == 0)
    record("predaja: MC + upisan odgovor + prazan tekst", "200, score 2/7, needs_grading, 2 reda (prazan = bez reda)",
           f"{r.status_code} {body(r)}, redova {len(rows)}", ok)

    r = submit(s2, answers={q_mc: mc_bad})
    a2 = attempt_of(exam, s2)
    record("predaja bez upisanog odgovora", "200, bez kljuca needs_grading, needs_grading=0",
           f"{r.status_code} {sorted(body(r))}, needs_grading={a2 and a2['needs_grading']}",
           r.status_code == 200 and set(body(r)) == {"attempt_id", "score", "total"} and a2["needs_grading"] == 0)

    # --- "ceka ocenu" u listama ---
    r = client.get(f"/api/exams/{exam}/results", headers=teacher["headers"])
    by_student = {x["student_id"]: x for x in r.get_json() or []}
    record("rezultati nastavnika: needs_grading", "s1=1, s2=0", f"{by_student.get(s1['id'], {}).get('needs_grading')}, {by_student.get(s2['id'], {}).get('needs_grading')}",
           by_student.get(s1["id"], {}).get("needs_grading") == 1 and by_student.get(s2["id"], {}).get("needs_grading") == 0)
    r = client.get("/api/my-results", headers=s1["headers"])
    mine = next((x for x in r.get_json() or [] if x["exam_id"] == exam), {})
    record("my-results: needs_grading", "1", str(mine.get("needs_grading")), mine.get("needs_grading") == 1)
    r = client.get("/api/exams", headers=s1["headers"])
    listed = next((x for x in r.get_json() or [] if x["id"] == exam), {})
    record("spisak testova studenta: attempt_needs_grading", "1", str(listed.get("attempt_needs_grading")), listed.get("attempt_needs_grading") == 1)

    r = client.get(f"/api/exams/{exam}/results/export", headers=teacher["headers"])
    ws = load_workbook(io.BytesIO(r.data)).active
    status_by_email = {row[1]: row[5] for row in ws.iter_rows(min_row=2, values_only=True)}
    e1, e2 = f"tmp-verify-{TAG}-s1@example.invalid", f"tmp-verify-{TAG}-s2@example.invalid"
    record("Excel izvoz: status", "s1 Čeka ocenu, s2 Nije položeno", f"{status_by_email.get(e1)}, {status_by_email.get(e2)}",
           status_by_email.get(e1) == "Čeka ocenu" and status_by_email.get(e2) == "Nije položeno")

    r = client.get(f"/api/my-results/{a1['id']}", headers=s1["headers"])
    qs = {q["question_id"]: q for q in body(r).get("questions", [])}
    got = {qid: (q.get("question_type"), q.get("answered"), q.get("pending"), q.get("is_correct"), q.get("student_answer_text"))
           for qid, q in qs.items()}
    expected = {q_mc: ("mc", True, False, True, "tacno"), q_open: ("open", True, True, None, "Moj odgovor"),
                q_open2: ("open", False, False, None, None)}
    record("detalj rezultata pre ocene", str(expected), str(got),
           r.status_code == 200 and got == expected and body(r)["attempt"].get("needs_grading") is True)

    r = client.get(f"/api/exams/{exam}/question-stats", headers=teacher["headers"])
    st = {q["question_id"]: q for q in body(r).get("questions", [])}
    record("analiza: otvoreno pitanje odgovorilo/ocenjeno", "q_open 1/0 (1 ceka), q_open2 0/0, ukupno 1 ceka",
           f"{st[q_open].get('answered')}/{st[q_open].get('graded')} ({st[q_open].get('pending')}), {st[q_open2].get('answered')}/{st[q_open2].get('graded')}, {body(r).get('pending_answers')}",
           st[q_open]["question_type"] == "open" and st[q_open]["answered"] == 1 and st[q_open]["graded"] == 0
           and st[q_open]["pending"] == 1 and st[q_open2]["answered"] == 0 and body(r).get("pending_answers") == 1
           and st[q_mc]["question_type"] == "mc" and "graded" not in st[q_mc])

    # --- AI objasnjenje: student posle predaje prolazi proveru, a student bez predaje ne ---
    r_done = client.get(f"/api/questions/{q_open}/explanation?mode=mode_a", headers=s1["headers"])
    r_not = client.get(f"/api/questions/{q_open}/explanation?mode=mode_a", headers=s5["headers"])
    record("AI objasnjenje: provera predaje (student_completed_question)", "posle predaje != 403, bez predaje 403",
           f"{r_done.status_code}, {r_not.status_code}", r_done.status_code != 403 and r_not.status_code == 403)

    # --- ekran za ocenjivanje ---
    r = client.get(f"/api/exams/{exam}/grading", headers=teacher["headers"])
    gq = {q["question_id"]: q for q in body(r).get("questions", [])}
    open_answer = (gq.get(q_open, {}).get("answers") or [{}])[0]
    record("GET grading: samo otvorena pitanja i upisani odgovori", "q_open (1 odgovor), q_open2 (0), 1 ceka",
           f"{r.status_code}, {sorted(gq)}, {len(gq.get(q_open, {}).get('answers', []))}, {body(r).get('pending_answers')}",
           r.status_code == 200 and set(gq) == {q_open, q_open2} and len(gq[q_open]["answers"]) == 1
           and open_answer.get("answer_text") == "Moj odgovor" and open_answer.get("graded") is False and body(r).get("pending_answers") == 1)
    for label, user, status in (("nastavnik drugog predmeta", teacher_b, 403), ("student", s1, 403)):
        r = client.get(f"/api/exams/{exam}/grading", headers=user["headers"])
        record(f"GET grading: {label}", str(status), str(r.status_code), r.status_code == status)
    missing_exam = db_one("SELECT COALESCE(MAX(id), 0) AS m FROM exams")["m"] + 100000
    r = client.get(f"/api/exams/{missing_exam}/grading", headers=admin["headers"])
    record("GET grading: nepostojeci test", "404", str(r.status_code), r.status_code == 404)

    aa_id = open_answer["attempt_answer_id"]
    mc_row = db_one("SELECT id FROM exam_attempt_answers WHERE attempt_id = %s AND question_id = %s", (a1["id"], q_mc))["id"]

    def grade(user, answer_id, points):
        return client.put(f"/api/attempt-answers/{answer_id}/grade", headers=user["headers"], json={"points": points})

    for label, user, answer_id, points, status in (
        ("poeni preko maksimuma", teacher, aa_id, 4, 400),
        ("negativni poeni", teacher, aa_id, -1, 400),
        ("poeni kao tekst", teacher, aa_id, "2", 400),
        ("poeni kao bool", teacher, aa_id, True, 400),
        ("nastavnik drugog predmeta", teacher_b, aa_id, 2, 403),
        ("student", s1, aa_id, 2, 403),
        ("MC odgovor se ne ocenjuje rucno", teacher, mc_row, 2, 400),
        ("nepostojeci odgovor", admin, aa_id + 100000, 1, 404),
    ):
        r = grade(user, answer_id, points)
        record(f"ocena odbijena: {label}", str(status), f"{r.status_code} {body(r).get('error')}", r.status_code == status)
    record("odbijene ocene ne menjaju pokusaj", "score 2, needs_grading 1",
           f"{attempt_of(exam, s1)['score']}, {attempt_of(exam, s1)['needs_grading']}",
           attempt_of(exam, s1)["score"] == 2 and attempt_of(exam, s1)["needs_grading"] == 1)

    r = grade(teacher, aa_id, 2)
    row = db_one("SELECT points_awarded, is_correct, graded_at FROM exam_attempt_answers WHERE id = %s", (aa_id,))
    record("ocena 2/3", "200, score 4, needs_grading False, is_correct 0",
           f"{r.status_code} score={body(r).get('score')} needs={body(r).get('needs_grading')}, {row['points_awarded']}/{row['is_correct']}",
           r.status_code == 200 and body(r).get("score") == 4 and body(r).get("needs_grading") is False
           and row["points_awarded"] == 2 and row["is_correct"] == 0 and row["graded_at"] is not None
           and attempt_of(exam, s1)["score"] == 4 and attempt_of(exam, s1)["needs_grading"] == 0)
    r = grade(admin, aa_id, 3)
    record("izmena ocene na 3/3 (ADMIN)", "200, score 5, is_correct 1",
           f"{r.status_code} score={body(r).get('score')}, is_correct={db_one('SELECT is_correct FROM exam_attempt_answers WHERE id=%s', (aa_id,))['is_correct']}",
           r.status_code == 200 and body(r).get("score") == 5
           and db_one("SELECT is_correct FROM exam_attempt_answers WHERE id = %s", (aa_id,))["is_correct"] == 1)

    r = client.get(f"/api/my-results/{a1['id']}", headers=s1["headers"])
    q = {x["question_id"]: x for x in body(r).get("questions", [])}[q_open]
    record("detalj rezultata posle ocene", "pending False, is_correct True, 3 poena, needs_grading False",
           f"{q.get('pending')}, {q.get('is_correct')}, {q.get('points_awarded')}, {body(r)['attempt'].get('needs_grading')}",
           q.get("pending") is False and q.get("is_correct") is True and q.get("points_awarded") == 3
           and body(r)["attempt"].get("needs_grading") is False and body(r)["attempt"].get("score") == 5)
    r = client.get(f"/api/exams/{exam}/question-stats", headers=teacher["headers"])
    st = {x["question_id"]: x for x in body(r).get("questions", [])}
    record("analiza posle ocene", "q_open 1/1, 0 ceka", f"{st[q_open]['answered']}/{st[q_open]['graded']}, {body(r).get('pending_answers')}",
           st[q_open]["graded"] == 1 and st[q_open]["pending"] == 0 and body(r).get("pending_answers") == 0)

    # --- istovremeno ocenjivanje dva odgovora istog pokusaja ---
    r = submit(s4, answers={q_mc: mc_ok}, text_answers={q_open: "prvi", q_open2: "drugi"})
    a4 = attempt_of(exam, s4)
    ids = {x["question_id"]: x["id"] for x in db_all("SELECT id, question_id FROM exam_attempt_answers WHERE attempt_id = %s AND answer_id IS NULL", (a4["id"],))}
    barrier = threading.Barrier(2)
    statuses = []

    def concurrent(answer_id, points):
        local = app.test_client()
        barrier.wait()
        statuses.append(local.put(f"/api/attempt-answers/{answer_id}/grade", headers=teacher["headers"], json={"points": points}).status_code)

    threads = [threading.Thread(target=concurrent, args=(ids[q_open], 3)), threading.Thread(target=concurrent, args=(ids[q_open2], 1))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    a4 = attempt_of(exam, s4)
    record("istovremeno ocenjivanje dva odgovora istog pokusaja", "200/200, score 2+3+1=6, needs_grading 0",
           f"{sorted(statuses)}, score {a4['score']}, needs {a4['needs_grading']}",
           sorted(statuses) == [200, 200] and a4["score"] == 6 and a4["needs_grading"] == 0)


def cleanup():
    def ph(ids):
        return ",".join(["%s"] * len(ids))

    c = created
    if c["exams"]:
        db_exec(f"DELETE eaa FROM exam_attempt_answers eaa JOIN exam_attempts ea ON ea.id = eaa.attempt_id WHERE ea.exam_id IN ({ph(c['exams'])})", c["exams"])
        db_exec(f"DELETE FROM exam_attempts WHERE exam_id IN ({ph(c['exams'])})", c["exams"])
        db_exec(f"DELETE FROM exam_test_questions WHERE exam_id IN ({ph(c['exams'])})", c["exams"])
        db_exec(f"DELETE FROM exams WHERE id IN ({ph(c['exams'])})", c["exams"])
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
