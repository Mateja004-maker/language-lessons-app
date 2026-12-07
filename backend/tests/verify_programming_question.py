"""Provera unosa programskog zadatka / referentnog odgovora kroz ekran:
GET i PUT /api/questions/<id>/programming, i uvoz otvorenog pitanja sa
reference_solution bez test_cases (tools/import_question_set.py).

Pokretanje (iz foldera backend/):
    python tests/verify_programming_question.py

Kroz app.test_client() nad bazom iz backend/.env:
- ispravno resenje -> upis resenja i primera redom; neispravno -> 400 i nista novo;
- dry_run proverava bez upisa; ponovni upis zamenjuje primere;
- samo reference_solution za otvoreno pitanje -> referentni odgovor bez primera;
- prazan reference_solution -> brisanje; MC -> 400; tudji predmet -> 403;
  pitanje iz referentnog skupa -> 409; neispravni podaci -> 400; 404;
- uvoz: otvoreno pitanje samo sa reference_solution prolazi proveru fajla;
  upis kroz --apply samo nad probnom bazom (*_test), kao verify_import_question_set.
Privremeni podaci se brisu na kraju; broj redova se poredi pre i posle.
"""
import json
import os
import sys
import tempfile
import uuid

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tools"))

from flask_jwt_extended import create_access_token  # noqa: E402

from app import app, get_db_connection  # noqa: E402
import import_question_set  # noqa: E402

ROLE_IDS = {"ADMIN": 1, "TEACHER": 2, "STUDENT": 3}
COUNTED_TABLES = ("users", "subjects", "areas", "exam_questions", "exam_answers", "exam_question_test_cases",
                  "reference_sets", "reference_set_questions", "teacher_subjects")

TAG = uuid.uuid4().hex[:6]
created = {k: [] for k in ("subjects", "users", "questions", "reference_sets")}
results = []

SUM = "a = int(input())\nb = int(input())\nprint(a + b)\n"
CASES = [{"input_data": "2\n3", "expected_output": "5"}, {"input_data": "10\n-4", "expected_output": "6"}]
WRONG = SUM.replace("a + b", "a - b")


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
    sid = db_exec("INSERT INTO subjects (code, name) VALUES (%s, %s)", (f"P{label}{TAG}"[:10], f"tmp-verify {label} {TAG}"))
    created["subjects"].append(sid)
    return sid


def make_user(role, label, subject_ids=()):
    uid = db_exec(
        "INSERT INTO users (email, password_hash, role_id, display_name, is_active) VALUES (%s, '!', %s, %s, 1)",
        (f"tmp-verify-{TAG}-{label}@example.invalid", ROLE_IDS[role], f"tmp {label}"),
    )
    created["users"].append(uid)
    for sid in subject_ids:
        db_exec("INSERT INTO teacher_subjects (teacher_id, subject_id) VALUES (%s, %s)", (uid, sid))
    with app.app_context():
        token = create_access_token(identity=str(uid), additional_claims={"role": role, "email": f"tmp-{label}"})
    return {"id": uid, "headers": {"Authorization": f"Bearer {token}"}}


def make_question(subject_id, label, answers=()):
    qid = db_exec("INSERT INTO exam_questions (subject_id, question_text, points) VALUES (%s, %s, 1)",
                  (subject_id, f"tmp-verify {label} {TAG}"))
    created["questions"].append(qid)
    for text, ok in answers:
        db_exec("INSERT INTO exam_answers (question_id, answer_text, is_correct) VALUES (%s, %s, %s)", (qid, text, int(ok)))
    return qid


def state(qid):
    """(reference_solution, [(order_no, input_data, expected_output), ...])"""
    row = db_one("SELECT reference_solution FROM exam_questions WHERE id = %s", (qid,))
    cases = db_all("SELECT order_no, input_data, expected_output FROM exam_question_test_cases WHERE question_id = %s ORDER BY order_no",
                   (qid,))
    return (row["reference_solution"] if row else None, [(c["order_no"], c["input_data"], c["expected_output"]) for c in cases])


def record(case, expected, got, ok):
    results.append((case, expected, got, "OK" if ok else "PALO"))


def run():
    client = app.test_client()

    subj_a = make_subject("A")
    subj_b = make_subject("B")
    teacher = make_user("TEACHER", "teacher-a", [subj_a])
    teacher_b = make_user("TEACHER", "teacher-b", [subj_b])
    admin = make_user("ADMIN", "admin")

    q_prog = make_question(subj_a, "programsko")
    q_open = make_question(subj_a, "otvoreno")
    q_mc = make_question(subj_a, "mc", [("tacno", True), ("netacno", False)])
    q_other = make_question(subj_b, "tudje")
    q_locked = make_question(subj_a, "referentni skup")
    rs = db_exec("INSERT INTO reference_sets (name, subject_id) VALUES (%s, %s)", (f"tmp-verify {TAG}", subj_a))
    created["reference_sets"].append(rs)
    db_exec("INSERT INTO reference_set_questions (reference_set_id, question_id, order_no) VALUES (%s, %s, 1)", (rs, q_locked))

    def put(user, qid, body):
        return client.put(f"/api/questions/{qid}/programming", headers=user["headers"], json=body)

    def body(r):
        return r.get_json() or {}

    # --- dry_run: provera bez upisa ---
    before = state(q_prog)
    r = put(teacher, q_prog, {"reference_solution": SUM, "test_cases": CASES, "dry_run": True})
    record("dry_run ispravnog resenja", "200, all_passed, 2 rezultata, nista upisano",
           f"{r.status_code}, {body(r).get('all_passed')}, {len(body(r).get('results', []))}, isto={state(q_prog) == before}",
           r.status_code == 200 and body(r).get("all_passed") is True and len(body(r)["results"]) == 2 and state(q_prog) == before)
    r = put(teacher, q_prog, {"reference_solution": WRONG, "test_cases": CASES, "dry_run": True})
    record("dry_run neispravnog resenja", "200, all_passed=False, rezultati po primerima, nista upisano",
           f"{r.status_code}, {body(r).get('all_passed')}, {[x['passed'] for x in body(r).get('results', [])]}",
           r.status_code == 200 and body(r).get("all_passed") is False
           and [x["passed"] for x in body(r)["results"]] == [False, False] and state(q_prog) == before)

    # --- ispravno resenje: upis ---
    r = put(teacher, q_prog, {"reference_solution": SUM, "test_cases": CASES})
    expected = (SUM, [(0, "2\n3", "5"), (1, "10\n-4", "6")])
    record("ispravno resenje: upis", "200, resenje i 2 primera redom", f"{r.status_code} {body(r).get('kind')}, {state(q_prog)}",
           r.status_code == 200 and body(r).get("kind") == "programsko" and state(q_prog) == expected)

    # --- neispravno resenje: 400 i nista novo ---
    snapshot = counts()
    r = put(teacher, q_prog, {"reference_solution": WRONG, "test_cases": CASES + [{"input_data": "1\n1", "expected_output": "2"}]})
    record("neispravno resenje", "400, rezultati, 0 novih redova, staro resenje ostaje",
           f"{r.status_code} {body(r).get('error')}, isti brojevi={counts() == snapshot}, isto={state(q_prog) == expected}",
           r.status_code == 400 and len(body(r).get("results", [])) == 3 and counts() == snapshot and state(q_prog) == expected)

    # --- ponovni upis zamenjuje primere ---
    r = put(admin, q_prog, {"reference_solution": SUM, "test_cases": [{"input_data": "0\n0", "expected_output": "0"}]})
    record("ponovni upis (ADMIN) zamenjuje primere", "200, 1 primer", f"{r.status_code}, {state(q_prog)[1]}",
           r.status_code == 200 and state(q_prog) == (SUM, [(0, "0\n0", "0")]))

    # --- referentni odgovor za otvoreno pitanje ---
    answer = "HTTP je protokol bez stanja; stanje se cuva kolacicima ili sesijom."
    r = put(teacher, q_open, {"reference_solution": answer})
    record("otvoreno pitanje samo sa reference_solution", "200, referentni_odgovor, 0 primera",
           f"{r.status_code} {body(r).get('kind')}, {state(q_open)}",
           r.status_code == 200 and body(r).get("kind") == "referentni_odgovor" and state(q_open) == (answer, []))
    r = client.get(f"/api/questions/{q_open}/programming", headers=teacher["headers"])
    record("GET vraca sacuvan referentni odgovor", "200, isti tekst, bez primera, nije MC",
           f"{r.status_code}, {body(r).get('reference_solution') == answer}, {body(r).get('test_cases')}, mc={body(r).get('is_mc')}",
           r.status_code == 200 and body(r).get("reference_solution") == answer and body(r).get("test_cases") == []
           and body(r).get("is_mc") is False and body(r).get("locked") is False)
    r = put(teacher, q_prog, {"reference_solution": "  "})
    record("prazan reference_solution brise resenje i primere", "200, (None, [])", f"{r.status_code}, {state(q_prog)}",
           r.status_code == 200 and state(q_prog) == (None, []))

    # --- odbijeni zahtevi (nista se ne menja) ---
    snapshot, open_state = counts(), state(q_open)
    for label, user, qid, payload, status in (
        ("MC pitanje dobija programska polja", teacher, q_mc, {"reference_solution": SUM, "test_cases": CASES}, 400),
        ("MC pitanje dobija referentni odgovor", teacher, q_mc, {"reference_solution": "x"}, 400),
        ("nastavnik drugog predmeta", teacher_b, q_open, {"reference_solution": SUM, "test_cases": CASES}, 403),
        ("nastavnik pitanje tudjeg predmeta", teacher, q_other, {"reference_solution": "x"}, 403),
        ("pitanje iz referentnog skupa (ADMIN)", admin, q_locked, {"reference_solution": SUM, "test_cases": CASES}, 409),
        ("pitanje iz referentnog skupa, dry_run", teacher, q_locked, {"reference_solution": SUM, "test_cases": CASES, "dry_run": True}, 409),
        ("test_cases bez reference_solution", teacher, q_open, {"reference_solution": None, "test_cases": CASES}, 400),
        ("prazna lista test_cases", teacher, q_open, {"reference_solution": SUM, "test_cases": []}, 400),
        ("primer bez expected_output", teacher, q_open, {"reference_solution": SUM, "test_cases": [{"input_data": "1"}]}, 400),
        ("vise od 20 primera", teacher, q_open, {"reference_solution": SUM, "test_cases": [CASES[0]] * 21}, 400),
        ("telo bez reference_solution", teacher, q_open, {"test_cases": CASES}, 400),
    ):
        r = put(user, qid, payload)
        record(label, str(status), f"{r.status_code} {body(r).get('error')}", r.status_code == status)
    missing = db_one("SELECT COALESCE(MAX(id), 0) AS m FROM exam_questions")["m"] + 100000
    r = put(admin, missing, {"reference_solution": "x"})
    record("nepostojece pitanje", "404", str(r.status_code), r.status_code == 404)
    r = client.get(f"/api/questions/{q_open}/programming", headers=teacher_b["headers"])
    record("GET kao nastavnik drugog predmeta", "403", str(r.status_code), r.status_code == 403)
    r = client.get(f"/api/questions/{q_locked}/programming", headers=teacher["headers"])
    record("GET zakljucanog pitanja", "200, locked=True", f"{r.status_code}, locked={body(r).get('locked')}",
           r.status_code == 200 and body(r).get("locked") is True)
    record("odbijeni zahtevi ne menjaju bazu", "isti brojevi i stanje", f"{counts() == snapshot}, {state(q_open) == open_state}",
           counts() == snapshot and state(q_open) == open_state and state(q_mc) == (None, []) and state(q_locked) == (None, []))

    # --- banka pitanja prikazuje broj primera ---
    put(teacher, q_prog, {"reference_solution": SUM, "test_cases": CASES})
    r = client.get(f"/api/subjects/{subj_a}/questions", headers=teacher["headers"])
    row = next((q for q in r.get_json() or [] if q["id"] == q_prog), {})
    record("banka pitanja: test_case_count", "2, has_reference_solution", f"{row.get('test_case_count')}, {row.get('has_reference_solution')}",
           row.get("test_case_count") == 2 and row.get("has_reference_solution") is True)

    # --- uvoz: otvoreno pitanje samo sa reference_solution ---
    data = {
        "subject": {"name": f"tmp-imp-ref {TAG}", "code": f"r{TAG}"[:10]},
        "areas": ["Oblast"],
        "questions": [{"key": "ref", "area": "Oblast", "question_text": f"[{TAG}] Objasnite HTTP sesiju.",
                       "difficulty": "srednje", "reference_solution": answer}],
    }
    record("uvoz: provera fajla prihvata samo reference_solution", "[]", str(import_question_set.validate(data)),
           import_question_set.validate(data) == [])
    record("uvoz: vrsta pitanja", "otvoreno", import_question_set.question_kind(data["questions"][0]),
           import_question_set.question_kind(data["questions"][0]) == "otvoreno")
    path = os.path.join(tempfile.mkdtemp(prefix="uvoz-ref-"), "skup.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    lines = []
    snapshot = counts()
    rc = import_question_set.main([path], out=lines.append)
    record("uvoz: probni rad", "0, [otvoreno], nista upisano", f"{rc}, {'[otvoreno' in ' '.join(lines)}, isti={counts() == snapshot}",
           rc == 0 and "[otvoreno" in " ".join(lines) and counts() == snapshot)

    if db_one("SELECT DATABASE() AS db")["db"].endswith("_test"):
        rc = import_question_set.main([path, "--apply"], out=lines.append)
        subject = db_one("SELECT id FROM subjects WHERE code = %s", (data["subject"]["code"],))
        if subject:
            created["subjects"].append(subject["id"])
        qrow = db_one("SELECT id, reference_solution FROM exam_questions WHERE question_text = %s", (data["questions"][0]["question_text"],))
        if qrow:
            created["questions"].append(qrow["id"])
        record("uvoz --apply (probna baza): referentni odgovor bez primera", "0, isti tekst, 0 primera",
               f"{rc}, {qrow and qrow['reference_solution'] == answer}, {qrow and state(qrow['id'])[1]}",
               rc == 0 and qrow and qrow["reference_solution"] == answer and state(qrow["id"])[1] == [])


def cleanup():
    def ph(ids):
        return ",".join(["%s"] * len(ids))

    c = created
    if c["reference_sets"]:
        db_exec(f"DELETE FROM reference_set_questions WHERE reference_set_id IN ({ph(c['reference_sets'])})", c["reference_sets"])
        db_exec(f"DELETE FROM reference_sets WHERE id IN ({ph(c['reference_sets'])})", c["reference_sets"])
    if c["questions"]:
        db_exec(f"DELETE FROM exam_question_test_cases WHERE question_id IN ({ph(c['questions'])})", c["questions"])
        db_exec(f"DELETE FROM exam_answers WHERE question_id IN ({ph(c['questions'])})", c["questions"])
        db_exec(f"DELETE FROM exam_questions WHERE id IN ({ph(c['questions'])})", c["questions"])
    if c["subjects"]:
        db_exec(f"DELETE FROM areas WHERE subject_id IN ({ph(c['subjects'])})", c["subjects"])
    if c["users"]:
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
