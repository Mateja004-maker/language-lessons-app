"""Provera prava nastavnika po predmetu i zakljucavanja objavljenog testa.

Pokretanje (iz foldera backend/):
    python tests/verify_teacher_access.py

Kroz app.test_client() nad bazom iz backend/.env:
1. izmene samo u svojim predmetima (403 za tudji predmet, ADMIN sve):
   POST /api/subjects/<id>/areas, POST /api/subjects/<id>/questions,
   POST /api/exams/<id>/questions, POST i DELETE /api/exams/<id>/questions/<qid>;
2. objavljen test: dodavanje, pravljenje i uklanjanje pitanja daju 409 (i za ADMIN-a),
   a veze test-pitanje ostaju iste;
3. citanje samo svojih predmeta: GET /api/exams/<id>, GET /api/subjects/<id>/questions,
   GET /api/questions/<id>/answers.
Privremeni podaci se brisu na kraju; broj redova se poredi pre i posle.
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask_jwt_extended import create_access_token  # noqa: E402

from app import app, get_db_connection  # noqa: E402

ROLE_IDS = {"ADMIN": 1, "TEACHER": 2, "STUDENT": 3}
COUNTED_TABLES = ("users", "subjects", "areas", "exams", "exam_questions", "exam_answers",
                  "exam_test_questions", "teacher_subjects", "student_subjects")

TAG = uuid.uuid4().hex[:6]
created = {"subjects": [], "users": []}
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
    sid = db_exec("INSERT INTO subjects (code, name) VALUES (%s, %s)", (f"T{label}{TAG}"[:10], f"tmp-verify {label} {TAG}"))
    created["subjects"].append(sid)
    return sid


def make_user(role, label, subject_ids=()):
    uid = db_exec("INSERT INTO users (email, password_hash, role_id, display_name, is_active) VALUES (%s, '!', %s, %s, 1)",
                  (f"tmp-verify-ta-{TAG}-{label}@example.invalid", ROLE_IDS[role], f"tmp {label}"))
    created["users"].append(uid)
    for sid in subject_ids:
        db_exec("INSERT INTO teacher_subjects (teacher_id, subject_id) VALUES (%s, %s)", (uid, sid))
    with app.app_context():
        token = create_access_token(identity=str(uid), additional_claims={"role": role, "email": f"tmp-{label}"})
    return {"id": uid, "headers": {"Authorization": f"Bearer {token}"}}


def make_question(subject_id, label):
    qid = db_exec("INSERT INTO exam_questions (subject_id, question_text, points) VALUES (%s, %s, 1)",
                  (subject_id, f"tmp-verify {label} {TAG}"))
    db_exec("INSERT INTO exam_answers (question_id, answer_text, is_correct) VALUES (%s, 'da', 1), (%s, 'ne', 0)", (qid, qid))
    return qid


def make_exam(subject_id, created_by, question_ids, published):
    eid = db_exec("INSERT INTO exams (title, subject_id, level, duration_minutes, is_published, created_by) "
                  "VALUES (%s, %s, '', 30, %s, %s)", (f"tmp-verify {TAG}", subject_id, published, created_by))
    for order_no, qid in enumerate(question_ids, start=1):
        db_exec("INSERT INTO exam_test_questions (exam_id, question_id, order_no) VALUES (%s, %s, %s)", (eid, qid, order_no))
    return eid


def record(case, expected, got, ok):
    results.append((case, expected, got, "OK" if ok else "PALO"))


def run():
    client = app.test_client()

    def body(r):
        data = r.get_json(silent=True)
        return data if isinstance(data, dict) else {}

    subj_a = make_subject("A")
    subj_b = make_subject("B")
    teacher_a = make_user("TEACHER", "a", [subj_a])
    teacher_b = make_user("TEACHER", "b", [subj_b])
    admin = make_user("ADMIN", "admin")

    q_bank = make_question(subj_a, "banka")
    q_bank2 = make_question(subj_a, "banka 2")
    q_pub = make_question(subj_a, "u objavljenom")
    draft = make_exam(subj_a, teacher_a["id"], [], 0)
    published = make_exam(subj_a, teacher_a["id"], [q_pub], 1)

    def check(label, user, method, url, status, json=None):
        r = getattr(client, method)(url, headers=user["headers"], json=json)
        message = body(r).get("error")
        ok = r.status_code == status
        if status in (403, 409):
            # poruka na srpskom, ne sirova greska
            ok = ok and isinstance(message, str) and ("Možete" in message or "objavljen" in message)
        record(label, str(status), f"{r.status_code} {message}", ok)
        return r

    # --- 1. izmene samo u svojim predmetima ---
    check("oblast u tudjem predmetu", teacher_b, "post", f"/api/subjects/{subj_a}/areas", 403, {"name": f"o-{TAG}"})
    check("oblast u svom predmetu", teacher_a, "post", f"/api/subjects/{subj_a}/areas", 201, {"name": f"o-{TAG}"})
    check("oblast: ADMIN u bilo kom predmetu", admin, "post", f"/api/subjects/{subj_b}/areas", 201, {"name": f"o-{TAG}"})
    check("pitanje u tudjoj banci", teacher_b, "post", f"/api/subjects/{subj_a}/questions", 403, {"question_text": f"x {TAG}"})
    check("pitanje u svojoj banci", teacher_a, "post", f"/api/subjects/{subj_a}/questions", 201, {"question_text": f"x {TAG}"})
    check("novo pitanje u tudjem testu", teacher_b, "post", f"/api/exams/{draft}/questions", 403, {"question_text": f"y {TAG}"})
    check("novo pitanje u svom testu", teacher_a, "post", f"/api/exams/{draft}/questions", 201, {"question_text": f"y {TAG}"})
    check("pitanje iz banke u tudji test", teacher_b, "post", f"/api/exams/{draft}/questions/{q_bank}", 403, {"order_no": 5})
    check("pitanje iz banke u svoj test", teacher_a, "post", f"/api/exams/{draft}/questions/{q_bank}", 201, {"order_no": 5})
    check("uklanjanje iz tudjeg testa", teacher_b, "delete", f"/api/exams/{draft}/questions/{q_bank}", 403)
    in_draft = db_one("SELECT COUNT(*) AS n FROM exam_test_questions WHERE exam_id = %s AND question_id = %s", (draft, q_bank))["n"]
    record("odbijeno uklanjanje ne menja test", "veza ostaje", str(in_draft), in_draft == 1)
    check("uklanjanje iz svog testa", teacher_a, "delete", f"/api/exams/{draft}/questions/{q_bank}", 200)
    check("ADMIN dodaje u bilo koji test", admin, "post", f"/api/exams/{draft}/questions/{q_bank}", 201, {"order_no": 6})
    missing = db_one("SELECT COALESCE(MAX(id), 0) + 100000 AS m FROM exams")["m"]
    check("nepostojeci test pri uklanjanju", admin, "delete", f"/api/exams/{missing}/questions/{q_bank}", 404)

    # --- 2. objavljen test se ne menja ---
    before_links = db_one("SELECT COUNT(*) AS n FROM exam_test_questions WHERE exam_id = %s", (published,))["n"]
    for label, user in (("nastavnik predmeta", teacher_a), ("ADMIN", admin)):
        check(f"objavljen test, novo pitanje ({label})", user, "post", f"/api/exams/{published}/questions", 409, {"question_text": f"z {TAG}"})
        check(f"objavljen test, pitanje iz banke ({label})", user, "post", f"/api/exams/{published}/questions/{q_bank2}", 409, {"order_no": 2})
        check(f"objavljen test, uklanjanje ({label})", user, "delete", f"/api/exams/{published}/questions/{q_pub}", 409)
    check("objavljen test, tudji nastavnik dobija 403 pre 409", teacher_b, "delete", f"/api/exams/{published}/questions/{q_pub}", 403)
    after_links = db_one("SELECT COUNT(*) AS n FROM exam_test_questions WHERE exam_id = %s", (published,))["n"]
    created_in_published = db_one("SELECT COUNT(*) AS n FROM exam_questions WHERE question_text = %s", (f"z {TAG}",))["n"]
    record("objavljen test ostaje isti", f"{before_links} veza, 0 novih pitanja", f"{after_links} veza, {created_in_published} novih",
           after_links == before_links and created_in_published == 0)

    # --- 3. citanje samo svojih predmeta ---
    check("detalj tudjeg testa", teacher_b, "get", f"/api/exams/{draft}", 403)
    r = check("detalj svog testa", teacher_a, "get", f"/api/exams/{draft}", 200)
    record("detalj svog testa ima pitanja", ">= 1", str(len(body(r).get("questions", []))), len(body(r).get("questions", [])) >= 1)
    check("detalj testa: ADMIN", admin, "get", f"/api/exams/{draft}", 200)
    check("banka tudjeg predmeta", teacher_b, "get", f"/api/subjects/{subj_a}/questions", 403)
    r = check("banka svog predmeta", teacher_a, "get", f"/api/subjects/{subj_a}/questions", 200)
    record("banka svog predmeta ima pitanja", ">= 3", str(len(r.get_json() or [])), len(r.get_json() or []) >= 3)
    check("banka: ADMIN", admin, "get", f"/api/subjects/{subj_a}/questions", 200)
    check("odgovori pitanja tudjeg predmeta", teacher_b, "get", f"/api/questions/{q_bank}/answers", 403)
    r = check("odgovori pitanja svog predmeta", teacher_a, "get", f"/api/questions/{q_bank}/answers", 200)
    record("odgovori sa is_correct", "2 odgovora", str(len(r.get_json() or [])), len(r.get_json() or []) == 2)
    check("odgovori: ADMIN", admin, "get", f"/api/questions/{q_bank}/answers", 200)
    missing_q = db_one("SELECT COALESCE(MAX(id), 0) + 100000 AS m FROM exam_questions")["m"]
    check("odgovori nepostojeceg pitanja", admin, "get", f"/api/questions/{missing_q}/answers", 404)


def cleanup():
    if created["subjects"]:
        ph = ",".join(["%s"] * len(created["subjects"]))
        s = created["subjects"]
        db_exec(f"DELETE etq FROM exam_test_questions etq JOIN exams e ON e.id = etq.exam_id WHERE e.subject_id IN ({ph})", s)
        db_exec(f"DELETE FROM exams WHERE subject_id IN ({ph})", s)
        db_exec(f"DELETE a FROM exam_answers a JOIN exam_questions q ON q.id = a.question_id WHERE q.subject_id IN ({ph})", s)
        db_exec(f"DELETE FROM exam_questions WHERE subject_id IN ({ph})", s)
        db_exec(f"DELETE FROM areas WHERE subject_id IN ({ph})", s)
        db_exec(f"DELETE FROM teacher_subjects WHERE subject_id IN ({ph})", s)
    if created["users"]:
        ph = ",".join(["%s"] * len(created["users"]))
        db_exec(f"DELETE FROM teacher_subjects WHERE teacher_id IN ({ph})", created["users"])
        db_exec(f"DELETE FROM users WHERE id IN ({ph})", created["users"])
    if created["subjects"]:
        ph = ",".join(["%s"] * len(created["subjects"]))
        db_exec(f"DELETE FROM subjects WHERE id IN ({ph})", created["subjects"])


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
