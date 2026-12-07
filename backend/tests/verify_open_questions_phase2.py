"""Provera otvorenih pitanja u testu, faza 2 (migracija 26).

Pokretanje (iz foldera backend/):
    python tests/verify_open_questions_phase2.py

Kroz app.test_client() nad bazom iz backend/.env:
1. komentar nastavnika uz ocenu (upis, zadrzavanje bez kljuca, brisanje, odbijeni oblici);
   student ga vidi u detalju rezultata tek kad je odgovor ocenjen; MC pitanja nemaju kljuc;
2. graded_by i graded_at: upisuju se pri oceni i menjaju pri izmeni ocene (drugi ocenjivac);
3. GET /api/exams/<id>/grading: referentni odgovor i objasnjenje nastavnika uz pitanje,
   komentar i ko je ocenio uz odgovor; ?anonymous=1 bez imena i email-a, sa oznakom
   "Student N" istom za sva pitanja;
4. analiza po pitanjima: avg_points i points_distribution za otvorena pitanja;
5. programski zadatak u testu: objavljivanje (sa / bez referentnog resenja), predaja koda i
   jezika, odbijeni jezici, POST /api/attempt-answers/<id>/run-tests (samo Python, prava,
   nista se ne upisuje), rucna ocena;
6. GET /api/grading/pending: broj neocenjenih odgovora po testu, po pravima;
7. referentni odgovor otvorenog pitanja u detalju rezultata: samo uz "prikazi tacne odgovore"
   i posle zatvaranja testa.
Privremeni podaci se brisu na kraju; broj redova se poredi pre i posle.
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask_jwt_extended import create_access_token  # noqa: E402

from app import app, get_db_connection, GRADER_COMMENT_MAX_CHARS  # noqa: E402

ROLE_IDS = {"ADMIN": 1, "TEACHER": 2, "STUDENT": 3}
SUBJECT_TABLES = {"STUDENT": ("student_subjects", "student_id"), "TEACHER": ("teacher_subjects", "teacher_id")}
COUNTED_TABLES = ("users", "subjects", "exams", "exam_questions", "exam_answers", "exam_question_test_cases",
                  "exam_test_questions", "exam_attempts", "exam_attempt_answers", "student_subjects", "teacher_subjects")

TAG = uuid.uuid4().hex[:6]
created = {k: [] for k in ("subjects", "users", "exams", "questions")}
results = []

GOOD_CODE = "n = int(input())\nprint(n * 2)\n"
BAD_CODE = "n = int(input())\nprint(n + 1)\n"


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
    sid = db_exec("INSERT INTO subjects (code, name) VALUES (%s, %s)", (f"P{label}{TAG}"[:10], f"tmp-verify {label} {TAG}"))
    created["subjects"].append(sid)
    return sid


def make_user(role, label, subject_ids=()):
    uid = db_exec(
        "INSERT INTO users (email, password_hash, role_id, display_name, is_active) VALUES (%s, '!', %s, %s, 1)",
        (f"tmp-verify2-{TAG}-{label}@example.invalid", ROLE_IDS[role], f"tmp {label}"),
    )
    created["users"].append(uid)
    if role in SUBJECT_TABLES:
        table, column = SUBJECT_TABLES[role]
        for sid in subject_ids:
            db_exec(f"INSERT INTO {table} ({column}, subject_id) VALUES (%s, %s)", (uid, sid))
    with app.app_context():
        token = create_access_token(identity=str(uid), additional_claims={"role": role, "email": f"tmp-{label}"})
    return {"id": uid, "name": f"tmp {label}", "headers": {"Authorization": f"Bearer {token}"}}


def make_question(subject_id, label, points, answers=(), test_cases=(), reference=None, explanation=None):
    qid = db_exec("INSERT INTO exam_questions (subject_id, question_text, points, reference_solution, teacher_explanation) "
                  "VALUES (%s, %s, %s, %s, %s)",
                  (subject_id, f"tmp-verify2 {label} {TAG}", points, reference, explanation))
    created["questions"].append(qid)
    ids = [db_exec("INSERT INTO exam_answers (question_id, answer_text, is_correct) VALUES (%s, %s, %s)", (qid, t, int(ok)))
           for t, ok in answers]
    for order_no, (given, expected) in enumerate(test_cases):
        db_exec("INSERT INTO exam_question_test_cases (question_id, input_data, expected_output, order_no) VALUES (%s, %s, %s, %s)",
                (qid, given, expected, order_no))
    return qid, ids


def make_exam(subject_id, created_by, question_ids, show_correct_answers=0):
    eid = db_exec("INSERT INTO exams (title, subject_id, level, duration_minutes, is_published, created_by, show_correct_answers) "
                  "VALUES (%s, %s, '', 30, 0, %s, %s)",
                  (f"tmp-verify2 {TAG}", subject_id, created_by, show_correct_answers))
    created["exams"].append(eid)
    for order_no, qid in enumerate(question_ids, start=1):
        db_exec("INSERT INTO exam_test_questions (exam_id, question_id, order_no) VALUES (%s, %s, %s)", (eid, qid, order_no))
    return eid


def attempt_of(exam_id, student):
    return db_one("SELECT * FROM exam_attempts WHERE exam_id = %s AND student_id = %s", (exam_id, student["id"]))


def answer_row(attempt_id, question_id):
    return db_one("SELECT * FROM exam_attempt_answers WHERE attempt_id = %s AND question_id = %s", (attempt_id, question_id))


def record(case, expected, got, ok):
    results.append((case, expected, got, "OK" if ok else "PALO"))


def run():
    client = app.test_client()

    def body(r):
        return r.get_json() or {}

    subj = make_subject("A")
    subj_b = make_subject("B")
    teacher = make_user("TEACHER", "teacher-a", [subj])
    teacher2 = make_user("TEACHER", "teacher-a2", [subj])
    teacher_b = make_user("TEACHER", "teacher-b", [subj_b])
    admin = make_user("ADMIN", "admin")
    s1, s2, s3 = (make_user("STUDENT", f"s{i}", [subj]) for i in range(1, 4))

    q_mc, (mc_ok, _mc_bad) = make_question(subj, "mc", 2, [("tacno", True), ("netacno", False)])
    q_open, _ = make_question(subj, "otvoreno", 3, reference="Referentni odgovor", explanation="Objasnjenje nastavnika")
    q_prog, _ = make_question(subj, "programsko", 4, test_cases=[("3", "6"), ("5", "10")], reference=GOOD_CODE)
    q_prog_noref, _ = make_question(subj, "programsko bez resenja", 1, test_cases=[("1", "2")])

    # --- 5. objavljivanje sa programskim zadatkom ---
    exam = make_exam(subj, teacher["id"], [q_mc, q_open, q_prog])
    exam_noref = make_exam(subj, teacher["id"], [q_mc, q_prog_noref])
    r = client.put(f"/api/exams/{exam}/publish", headers=teacher["headers"])
    record("objavljivanje: MC + otvoreno + programsko sa resenjem", "200", f"{r.status_code} {body(r).get('error')}", r.status_code == 200)
    r = client.put(f"/api/exams/{exam_noref}/publish", headers=teacher["headers"])
    record("objavljivanje: programsko bez referentnog resenja", "400", f"{r.status_code} {body(r).get('error')}", r.status_code == 400)
    r = client.get(f"/api/exams/{exam}", headers=teacher["headers"])
    flags = {q["id"]: q.get("has_reference_solution") for q in body(r).get("questions", [])}
    r_s = client.get(f"/api/exams/{exam}", headers=s1["headers"])
    student_q = {q["id"]: q for q in body(r_s).get("questions", [])}
    leaked = any(k in q for q in student_q.values() for k in ("has_reference_solution", "reference_solution", "test_cases"))
    record("detalj testa: has_reference_solution samo nastavniku", "nastavnik {prog: True}, student bez kljuca",
           f"{flags}, student vrsta={student_q.get(q_prog, {}).get('question_type')}, curenje={leaked}",
           flags == {q_mc: None, q_open: None, q_prog: True} and student_q.get(q_prog, {}).get("question_type") == "programming"
           and not leaked)

    # banka -> dodavanje u test -> objavljivanje (ExamDetailsView nudi pitanje na osnovu ovih polja)
    r = client.get(f"/api/subjects/{subj}/questions", headers=teacher["headers"])
    bank = {q["id"]: q for q in (r.get_json() or [])} if r.status_code == 200 else {}
    got = {qid: (bank.get(qid, {}).get("answer_count"), bank.get(qid, {}).get("test_case_count"),
                 bank.get(qid, {}).get("has_reference_solution")) for qid in (q_prog, q_prog_noref)}
    record("banka: polja za izbor programskog zadatka", "prog (0, 2, True), bez resenja (0, 1, False)", str(got),
           got == {q_prog: (0, 2, True), q_prog_noref: (0, 1, False)})
    exam_bank = make_exam(subj, teacher["id"], [q_mc])
    r = client.post(f"/api/exams/{exam_bank}/questions/{q_prog}", headers=teacher["headers"], json={"order_no": 2})
    r_pub = client.put(f"/api/exams/{exam_bank}/publish", headers=teacher["headers"])
    record("banka: programski zadatak dodat u test i test objavljen", "201, 200",
           f"{r.status_code} {body(r).get('error')}, {r_pub.status_code} {body(r_pub).get('error')}",
           r.status_code == 201 and r_pub.status_code == 200)

    def submit(student, answers=None, text_answers=None, languages=None):
        payload = {"answers": {str(k): v for k, v in (answers or {}).items()}}
        if text_answers is not None:
            payload["text_answers"] = {str(k): v for k, v in text_answers.items()}
        if languages is not None:
            payload["answer_languages"] = {str(k): v for k, v in languages.items()} if isinstance(languages, dict) else languages
        return client.post(f"/api/exams/{exam}/submit", headers=student["headers"], json=payload)

    for label, kwargs in (
        ("nepoznat jezik", dict(text_answers={q_prog: GOOD_CODE}, languages={q_prog: "cobol"})),
        ("jezik uz otvoreno pitanje", dict(text_answers={q_open: "x", q_prog: GOOD_CODE}, languages={q_open: "python"})),
        ("answer_languages nije objekat", dict(text_answers={q_prog: GOOD_CODE}, languages=["python"])),
    ):
        r = submit(s3, **kwargs)
        record(f"odbijeno: {label}", "400, bez pokusaja", f"{r.status_code} {body(r).get('error')}, pokusaj={attempt_of(exam, s3) is not None}",
               r.status_code == 400 and attempt_of(exam, s3) is None)

    r = submit(s1, answers={q_mc: mc_ok}, text_answers={q_open: "Odgovor s1", q_prog: GOOD_CODE})
    a1 = attempt_of(exam, s1)
    prog1 = answer_row(a1["id"], q_prog)
    record("predaja: kod bez jezika = python, ceka ocenu", "200, score 2, needs_grading, jezik python",
           f"{r.status_code} {body(r)}, jezik={prog1 and prog1['answer_language']}",
           r.status_code == 200 and body(r).get("needs_grading") is True and a1["score"] == 2 and a1["needs_grading"] == 1
           and prog1["answer_language"] == "python" and prog1["graded_at"] is None
           and answer_row(a1["id"], q_open)["answer_language"] is None)
    r = submit(s2, text_answers={q_open: "Odgovor s2", q_prog: BAD_CODE}, languages={q_prog: "java"})
    a2 = attempt_of(exam, s2)
    prog2 = answer_row(a2["id"], q_prog)
    record("predaja: kod u Javi", "200, jezik java", f"{r.status_code}, {prog2 and prog2['answer_language']}",
           r.status_code == 200 and prog2["answer_language"] == "java")
    r = submit(s3, text_answers={q_prog: BAD_CODE}, languages={q_prog: "python"})
    a3 = attempt_of(exam, s3)
    prog3 = answer_row(a3["id"], q_prog)

    # --- 6. broj neocenjenih na pocetnoj strani ---
    def pending_for(user):
        r = client.get("/api/grading/pending", headers=user["headers"])
        mine = next((x for x in body(r).get("exams", []) if x["exam_id"] == exam), None)
        return r.status_code, body(r).get("pending_answers"), mine and mine["pending_answers"]

    status, total, mine = pending_for(teacher)
    record("pocetna: nastavnik predmeta", "200, test sa 5 neocenjenih", f"{status}, ukupno {total}, test {mine}",
           status == 200 and mine == 5 and total >= 5)
    status, total, mine = pending_for(teacher_b)
    record("pocetna: nastavnik drugog predmeta", "200, test se ne vidi", f"{status}, ukupno {total}, test {mine}",
           status == 200 and mine is None)
    status, total, mine = pending_for(admin)
    record("pocetna: ADMIN", "200, test sa 5", f"{status}, test {mine}", status == 200 and mine == 5)
    r = client.get("/api/grading/pending", headers=s1["headers"])
    record("pocetna: student", "403", str(r.status_code), r.status_code == 403)

    # --- 3. ekran za ocenjivanje ---
    r = client.get(f"/api/exams/{exam}/grading", headers=teacher["headers"])
    gq = {q["question_id"]: q for q in body(r).get("questions", [])}
    prog_answers = {a["attempt_answer_id"]: a for a in gq.get(q_prog, {}).get("answers", [])}
    record("grading: referentni odgovor i objasnjenje uz pitanje", "otvoreno + programsko, sa resenjem i objasnjenjem",
           f"{r.status_code}, {sorted(gq)}, ref={gq.get(q_open, {}).get('reference_solution')!r}",
           r.status_code == 200 and set(gq) == {q_open, q_prog}
           and gq[q_open]["reference_solution"] == "Referentni odgovor"
           and gq[q_open]["teacher_explanation"] == "Objasnjenje nastavnika"
           and gq[q_prog]["reference_solution"] == GOOD_CODE and gq[q_prog]["question_type"] == "programming")
    record("grading: runnable samo za Python kod", "s1 True, s2 (java) False, s3 True",
           str({k: (v["answer_language"], v["runnable"]) for k, v in prog_answers.items()}),
           prog_answers.get(prog1["id"], {}).get("runnable") is True and prog_answers.get(prog2["id"], {}).get("runnable") is False
           and prog_answers.get(prog3["id"], {}).get("runnable") is True)
    names = {a.get("student_name") for q in gq.values() for a in q["answers"]}
    record("grading: ime studenta bez anonimnosti", "imena s1, s2, s3", str(sorted(n for n in names if n)),
           names == {s1["name"], s2["name"], s3["name"]} and body(r).get("anonymous") is False)

    r = client.get(f"/api/exams/{exam}/grading?anonymous=1", headers=teacher["headers"])
    raw = r.get_data(as_text=True)
    labels = {}
    for q in body(r).get("questions", []):
        for a in q["answers"]:
            labels.setdefault(a["attempt_id"], set()).add(a.get("student_label"))
    expected_labels = {a1["id"]: {"Student 1"}, a2["id"]: {"Student 2"}, a3["id"]: {"Student 3"}}
    hidden = all(name not in raw for name in (s1["name"], s2["name"], s3["name"])) and "example.invalid" not in raw
    record("grading anonimno: bez imena i email-a, ista oznaka za sva pitanja", str(expected_labels),
           f"{r.status_code}, {labels}, sakriveno={hidden}",
           r.status_code == 200 and labels == expected_labels and hidden and body(r).get("anonymous") is True)

    # --- 5. pokretanje test primera ---
    def run_tests(user, answer_id):
        return client.post(f"/api/attempt-answers/{answer_id}/run-tests", headers=user["headers"])

    before = answer_row(a1["id"], q_prog)
    r = run_tests(teacher, prog1["id"])
    record("run-tests: tacan Python kod", "200, 2/2, all_passed",
           f"{r.status_code} {body(r).get('passed')}/{body(r).get('total')} {body(r).get('all_passed')}",
           r.status_code == 200 and body(r).get("passed") == 2 and body(r).get("total") == 2 and body(r).get("all_passed") is True)
    record("run-tests ne upisuje nista", "red odgovora i pokusaj isti",
           f"{answer_row(a1['id'], q_prog) == before}, score {attempt_of(exam, s1)['score']}",
           answer_row(a1["id"], q_prog) == before and attempt_of(exam, s1)["score"] == 2 and attempt_of(exam, s1)["needs_grading"] == 1)
    r = run_tests(admin, prog3["id"])
    outputs = [x.get("actual_output") for x in body(r).get("results", [])]
    record("run-tests: netacan Python kod (ADMIN)", "200, 0/2, izlazi 4 i 6",
           f"{r.status_code} {body(r).get('passed')}/{body(r).get('total')} {outputs}",
           r.status_code == 200 and body(r).get("passed") == 0 and body(r).get("all_passed") is False and outputs == ["4", "6"])
    open_row = answer_row(a1["id"], q_open)
    mc_row = answer_row(a1["id"], q_mc)
    for label, user, answer_id, status in (
        ("kod u Javi", teacher, prog2["id"], 400),
        ("otvoreno pitanje", teacher, open_row["id"], 400),
        ("MC odgovor", teacher, mc_row["id"], 400),
        ("nastavnik drugog predmeta", teacher_b, prog1["id"], 403),
        ("student", s1, prog1["id"], 403),
        ("nepostojeci odgovor", admin, prog1["id"] + 100000, 404),
    ):
        r = run_tests(user, answer_id)
        record(f"run-tests odbijeno: {label}", str(status), f"{r.status_code} {body(r).get('error')}", r.status_code == status)

    # --- 1. i 2. komentar, graded_by, graded_at, izmena ocene ---
    def grade(user, answer_id, payload):
        return client.put(f"/api/attempt-answers/{answer_id}/grade", headers=user["headers"], json=payload)

    for label, payload in (
        ("komentar nije tekst", {"points": 1, "comment": 5}),
        ("predugacak komentar", {"points": 1, "comment": "x" * (GRADER_COMMENT_MAX_CHARS + 1)}),
    ):
        r = grade(teacher, open_row["id"], payload)
        row = answer_row(a1["id"], q_open)
        record(f"ocena odbijena: {label}", "400, nista upisano", f"{r.status_code} {body(r).get('error')}",
               r.status_code == 400 and row["graded_at"] is None and row["grader_comment"] is None)

    r = grade(teacher, open_row["id"], {"points": 2, "comment": "  Dobro, ali nepotpuno.  "})
    row = answer_row(a1["id"], q_open)
    record("ocena sa komentarom", "200, komentar, graded_by=nastavnik, graded_at",
           f"{r.status_code} {body(r).get('comment')!r} {body(r).get('graded_by')} {body(r).get('graded_by_name')}",
           r.status_code == 200 and row["grader_comment"] == "Dobro, ali nepotpuno." and row["graded_by"] == teacher["id"]
           and row["graded_at"] is not None and body(r).get("comment") == "Dobro, ali nepotpuno."
           and body(r).get("graded_by_name") == teacher["name"])
    first_graded_at = row["graded_at"]
    db_exec("UPDATE exam_attempt_answers SET graded_at = graded_at - INTERVAL 1 HOUR WHERE id = %s", (open_row["id"],))
    shifted = answer_row(a1["id"], q_open)["graded_at"]

    r = grade(teacher2, open_row["id"], {"points": 3})
    row = answer_row(a1["id"], q_open)
    record("izmena ocene bez kljuca comment (drugi nastavnik)", "komentar ostaje, graded_by=drugi, graded_at pomeren",
           f"{r.status_code} {row['grader_comment']!r} {row['graded_by']} {row['graded_at']} > {shifted}",
           r.status_code == 200 and row["grader_comment"] == "Dobro, ali nepotpuno." and row["graded_by"] == teacher2["id"]
           and row["graded_at"] > shifted and row["points_awarded"] == 3 and first_graded_at is not None)
    r = grade(admin, open_row["id"], {"points": 3, "comment": None})
    row = answer_row(a1["id"], q_open)
    record("izmena ocene: comment null brise komentar (ADMIN)", "komentar NULL, graded_by=admin",
           f"{r.status_code} {row['grader_comment']!r} {row['graded_by']}",
           r.status_code == 200 and row["grader_comment"] is None and row["graded_by"] == admin["id"])
    r = grade(teacher, open_row["id"], {"points": 3, "comment": "Odlicno."})
    r = grade(teacher, prog1["id"], {"points": 4, "comment": "Svi primeri prolaze."})
    a1_now = attempt_of(exam, s1)
    record("ocena programskog zadatka", "200, score 2+3+4=9, needs_grading 0",
           f"{r.status_code}, score {a1_now['score']}, needs {a1_now['needs_grading']}",
           r.status_code == 200 and a1_now["score"] == 9 and a1_now["needs_grading"] == 0)

    r = client.get(f"/api/exams/{exam}/grading", headers=teacher["headers"])
    graded_open = next(a for q in body(r)["questions"] for a in q["answers"] if a["attempt_answer_id"] == open_row["id"])
    record("grading: komentar i ko je ocenio", "Odlicno., ime nastavnika",
           f"{graded_open.get('grader_comment')!r}, {graded_open.get('graded_by_name')}",
           graded_open.get("grader_comment") == "Odlicno." and graded_open.get("graded_by_name") == teacher["name"]
           and graded_open.get("graded") is True)

    # student vidi komentar tek posle ocene
    r = client.get(f"/api/my-results/{a1['id']}", headers=s1["headers"])
    qs = {q["question_id"]: q for q in body(r).get("questions", [])}
    record("detalj rezultata: komentar nastavnika", "otvoreno Odlicno., programsko Svi primeri..., MC bez kljuca",
           f"{qs.get(q_open, {}).get('grader_comment')!r}, {qs.get(q_prog, {}).get('grader_comment')!r}, "
           f"MC ima kljuc={'grader_comment' in qs.get(q_mc, {})}",
           qs[q_open].get("grader_comment") == "Odlicno." and qs[q_prog].get("grader_comment") == "Svi primeri prolaze."
           and "grader_comment" not in qs[q_mc] and "answer_language" not in qs[q_mc]
           and qs[q_prog].get("answer_language") == "python" and "answer_language" not in qs[q_open])
    db_exec("UPDATE exam_attempt_answers SET grader_comment = 'tajno pre ocene' WHERE id = %s", (answer_row(a2["id"], q_open)["id"],))
    r = client.get(f"/api/my-results/{a2['id']}", headers=s2["headers"])
    q2 = {q["question_id"]: q for q in body(r).get("questions", [])}[q_open]
    record("detalj rezultata: komentar se ne vidi dok odgovor ceka ocenu", "pending True, komentar None",
           f"{q2.get('pending')}, {q2.get('grader_comment')!r}", q2.get("pending") is True and q2.get("grader_comment") is None)

    # --- 4. analiza: prosek i raspodela poena ---
    r = client.get(f"/api/exams/{exam}/question-stats", headers=teacher["headers"])
    st = {q["question_id"]: q for q in body(r).get("questions", [])}
    dist_open = [(x["points"], x["count"]) for x in st[q_open].get("points_distribution", [])]
    record("analiza: otvoreno, 1 ocenjen od 2", "avg 3.0, raspodela 0..3 = [0,0,0,1]",
           f"{st[q_open].get('avg_points')}, {dist_open}",
           st[q_open].get("avg_points") == 3.0 and dist_open == [(0, 0), (1, 0), (2, 0), (3, 1)])
    grade(teacher, answer_row(a2["id"], q_open)["id"], {"points": 0})
    grade(teacher, prog2["id"], {"points": 1})
    grade(teacher, prog3["id"], {"points": 1})
    r = client.get(f"/api/exams/{exam}/question-stats", headers=teacher["headers"])
    st = {q["question_id"]: q for q in body(r).get("questions", [])}
    dist_open = [(x["points"], x["count"]) for x in st[q_open]["points_distribution"]]
    dist_prog = [(x["points"], x["count"]) for x in st[q_prog]["points_distribution"]]
    record("analiza posle ocena", "otvoreno avg 1.5 [1,0,0,1]; programsko avg 2.0 [0,2,0,0,1]; MC bez kljuceva",
           f"{st[q_open]['avg_points']} {dist_open}; {st[q_prog]['avg_points']} {dist_prog}",
           st[q_open]["avg_points"] == 1.5 and dist_open == [(0, 1), (1, 0), (2, 0), (3, 1)]
           and st[q_prog]["avg_points"] == 2.0 and dist_prog == [(0, 0), (1, 2), (2, 0), (3, 0), (4, 1)]
           and "avg_points" not in st[q_mc] and "points_distribution" not in st[q_mc])
    status, total, mine = pending_for(teacher)
    record("pocetna posle ocenjivanja", "test se vise ne vidi", f"{status}, test {mine}", status == 200 and mine is None)

    exam_empty = make_exam(subj, teacher["id"], [q_open])
    r = client.get(f"/api/exams/{exam_empty}/question-stats", headers=teacher["headers"])
    q_empty = (body(r).get("questions") or [{}])[0]
    record("analiza: bez ocenjenih odgovora", "avg None, raspodela sve 0",
           f"{q_empty.get('avg_points')}, {q_empty.get('points_distribution')}",
           q_empty.get("avg_points") is None and [x["count"] for x in q_empty.get("points_distribution", [])] == [0, 0, 0, 0])

    # --- 7. referentni odgovor otvorenog pitanja studentu ---
    def detail(student, attempt_id):
        r = client.get(f"/api/my-results/{attempt_id}", headers=student["headers"])
        return r.status_code, body(r).get("attempt", {}), {q["question_id"]: q for q in body(r).get("questions", [])}

    status, att, qs = detail(s1, a1["id"])
    record("referentni odgovor: iskljuceno prikazivanje", "nema reference_answer",
           f"{status}, {[k for k in ('reference_answer',) if any(k in q for q in qs.values())]}",
           status == 200 and not any("reference_answer" in q for q in qs.values()))
    db_exec("UPDATE exams SET show_correct_answers = 1, close_at = NOW() + INTERVAL 1 DAY WHERE id = %s", (exam,))
    status, att, qs = detail(s1, a1["id"])
    record("referentni odgovor: ukljuceno, test jos otvoren", "nema reference_answer",
           f"{status}, vidljivo={att.get('correct_answers_visible')}",
           status == 200 and not any("reference_answer" in q for q in qs.values()) and att.get("correct_answers_visible") is False)
    db_exec("UPDATE exams SET close_at = NOW() - INTERVAL 1 MINUTE WHERE id = %s", (exam,))
    status, att, qs = detail(s1, a1["id"])
    record("referentni odgovor: ukljuceno, test zatvoren", "otvoreno ima referentni odgovor; MC i programsko ne",
           f"{status}, {qs.get(q_open, {}).get('reference_answer')!r}, prog={'reference_answer' in qs.get(q_prog, {})}, "
           f"mc={'reference_answer' in qs.get(q_mc, {})}",
           status == 200 and qs[q_open].get("reference_answer") == "Referentni odgovor"
           and "reference_answer" not in qs[q_prog] and "reference_answer" not in qs[q_mc]
           and qs[q_mc].get("correct_answers") == ["tacno"])
    status, att, qs = detail(s3, a3["id"])
    record("referentni odgovor i kad student nije odgovorio", "otvoreno ima referentni odgovor",
           f"{status}, answered={qs.get(q_open, {}).get('answered')}, {qs.get(q_open, {}).get('reference_answer')!r}",
           status == 200 and qs[q_open].get("answered") is False and qs[q_open].get("reference_answer") == "Referentni odgovor")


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
