"""Provera prava i zakljucavanja pri izmeni/brisanju pitanja.

Pokretanje (iz foldera backend/):
    python tests/verify_question_edit_lock.py

Rute: PUT /api/questions/<id>, DELETE /api/questions/<id>,
POST /api/questions/<id>/answers, PUT /api/answers/<id> i DELETE /api/answers/<id>,
kroz app.test_client() nad bazom iz backend/.env.
- TEACHER menja/brise samo pitanja svog predmeta (403 za tudji predmet);
  staro pitanje bez subject_id pripada predmetu svog testa;
- pitanje iz referentnog skupa ili ulaz run-a u evaluacionoj seriji
  (source_question_id ili input_question_ids skupa) je zakljucano: 409,
  i za ADMIN-a, a podaci ostaju nepromenjeni;
- run bez serije ne zakljucava pitanje;
- nepostojece pitanje/odgovor -> 404.
Privremeni podaci se brisu na kraju; broj redova se poredi pre i posle.
"""
import json
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask_jwt_extended import create_access_token  # noqa: E402

from app import app, get_db_connection, QUESTION_LOCKED_ERROR  # noqa: E402

ROLE_IDS = {"ADMIN": 1, "TEACHER": 2, "STUDENT": 3}
COUNTED_TABLES = ("users", "subjects", "exams", "exam_questions", "exam_answers", "reference_sets",
                  "reference_set_questions", "evaluation_batches", "ai_generation_runs", "teacher_subjects")

TAG = uuid.uuid4().hex[:6]
created = {k: [] for k in ("subjects", "users", "exams", "questions", "reference_sets", "batches", "runs")}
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
    sid = db_exec("INSERT INTO subjects (code, name) VALUES (%s, %s)", (f"Q{label}{TAG}"[:10], f"tmp-verify {label} {TAG}"))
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


def make_question(subject_id, label, exam_id=None):
    """MC pitanje sa dva odgovora. Vraca (question_id, answer_id tacnog odgovora)."""
    qid = db_exec(
        "INSERT INTO exam_questions (exam_id, subject_id, question_text, points) VALUES (%s, %s, %s, 1)",
        (exam_id, subject_id, f"tmp-verify {label} {TAG}"),
    )
    created["questions"].append(qid)
    aid = db_exec("INSERT INTO exam_answers (question_id, answer_text, is_correct) VALUES (%s, 'tacan', 1)", (qid,))
    db_exec("INSERT INTO exam_answers (question_id, answer_text, is_correct) VALUES (%s, 'netacan', 0)", (qid,))
    return qid, aid


def make_run(source_question_id, batch_id, input_question_ids=None):
    model_id = db_one("SELECT MIN(id) AS id FROM ai_models")["id"]
    prompt_id = db_one("SELECT MIN(id) AS id FROM ai_prompts")["id"]
    params = {"input_question_ids": input_question_ids} if input_question_ids else {}
    rid = db_exec(
        """INSERT INTO ai_generation_runs (model_id, prompt_id, purpose, source_question_id, params_used, evaluation_batch_id)
           VALUES (%s, %s, 'similar_question', %s, %s, %s)""",
        (model_id, prompt_id, source_question_id, json.dumps(params), batch_id),
    )
    created["runs"].append(rid)
    return rid


def question_state(qid):
    q = db_one("SELECT question_text, points FROM exam_questions WHERE id = %s", (qid,))
    answers = db_one("SELECT GROUP_CONCAT(CONCAT(answer_text, ':', is_correct) ORDER BY id) AS a FROM exam_answers WHERE question_id = %s", (qid,))
    return (q["question_text"], q["points"], answers["a"]) if q else None


def record(case, expected, got, ok):
    results.append((case, expected, got, "OK" if ok else "PALO"))


def run():
    client = app.test_client()

    subj_a = make_subject("A")
    subj_b = make_subject("B")
    teacher = make_user("TEACHER", "teacher", [subj_a])
    admin = make_user("ADMIN", "admin")

    exam_a = db_exec(
        "INSERT INTO exams (title, subject_id, level, is_published, created_by) VALUES (%s, %s, '', 0, %s)",
        (f"tmp-verify {TAG}", subj_a, teacher["id"]),
    )
    created["exams"].append(exam_a)

    q_own, a_own = make_question(subj_a, "svoje")
    q_other, a_other = make_question(subj_b, "tudje")
    q_legacy, a_legacy = make_question(None, "bez subject_id", exam_id=exam_a)
    q_ref, a_ref = make_question(subj_a, "referentni skup")
    q_src, a_src = make_question(subj_a, "izvor run-a u seriji")
    q_set, a_set = make_question(subj_a, "ulaz skupa u seriji")
    q_free, a_free = make_question(subj_a, "run bez serije")
    q_del, _ = make_question(subj_a, "za brisanje")

    rs = db_exec("INSERT INTO reference_sets (name, subject_id) VALUES (%s, %s)", (f"tmp-verify {TAG}", subj_a))
    created["reference_sets"].append(rs)
    db_exec("INSERT INTO reference_set_questions (reference_set_id, question_id, order_no) VALUES (%s, %s, 1)", (rs, q_ref))
    batch = db_exec("INSERT INTO evaluation_batches (name) VALUES (%s)", (f"tmp-verify {TAG}",))
    created["batches"].append(batch)
    make_run(q_src, batch)
    # generisanje iz skupa: q_set je samo u params_used.input_question_ids
    make_run(q_src, batch, input_question_ids=[q_src, q_set])
    make_run(q_free, None)

    missing_q = db_one("SELECT COALESCE(MAX(id), 0) AS m FROM exam_questions")["m"] + 100000
    missing_a = db_one("SELECT COALESCE(MAX(id), 0) AS m FROM exam_answers")["m"] + 100000

    def put_q(user, qid, text="izmenjeno"):
        return client.put(f"/api/questions/{qid}", headers=user["headers"], json={"question_text": f"{text} {TAG}", "points": 2})

    def put_a(user, aid):
        return client.put(f"/api/answers/{aid}", headers=user["headers"], json={"answer_text": "izmenjen odgovor", "is_correct": 1})

    def delete_q(user, qid):
        return client.delete(f"/api/questions/{qid}", headers=user["headers"])

    def post_a(user, qid):
        return client.post(f"/api/questions/{qid}/answers", headers=user["headers"], json={"answer_text": "novi odgovor", "is_correct": 0})

    def delete_a(user, aid):
        return client.delete(f"/api/answers/{aid}", headers=user["headers"])

    def check(case, response, expected_status, qid=None, before=None, changed=None):
        """changed: True = stanje pitanja mora da se promeni, False = mora da ostane isto."""
        after = question_state(qid) if qid else None
        ok = response.status_code == expected_status
        if changed is not None:
            ok = ok and ((after != before) == changed)
        detail = f"{response.status_code} {response.get_json()}"
        record(case, f"{expected_status}{', menja se' if changed else ', bez izmene' if changed is False else ''}", detail, ok)
        return response

    # --- svoje pitanje: radi kao ranije ---
    s = question_state(q_own)
    check("TEACHER menja svoje pitanje", put_q(teacher, q_own), 200, q_own, s, True)
    s = question_state(q_own)
    check("TEACHER menja odgovor svog pitanja", put_a(teacher, a_own), 200, q_own, s, True)
    s = question_state(q_own)
    r = check("TEACHER dodaje odgovor svom pitanju", post_a(teacher, q_own), 201, q_own, s, True)
    s = question_state(q_own)
    check("TEACHER brise odgovor svog pitanja", delete_a(teacher, (r.get_json() or {}).get("answer_id") or 0), 200, q_own, s, True)

    # --- tudji predmet ---
    s = question_state(q_other)
    check("TEACHER menja pitanje tudjeg predmeta", put_q(teacher, q_other), 403, q_other, s, False)
    check("TEACHER menja odgovor tudjeg predmeta", put_a(teacher, a_other), 403, q_other, s, False)
    check("TEACHER brise pitanje tudjeg predmeta", delete_q(teacher, q_other), 403, q_other, s, False)
    check("TEACHER dodaje odgovor tudjem pitanju", post_a(teacher, q_other), 403, q_other, s, False)
    check("TEACHER brise odgovor tudjeg pitanja", delete_a(teacher, a_other), 403, q_other, s, False)
    s = question_state(q_other)
    check("ADMIN menja pitanje bilo kog predmeta", put_q(admin, q_other), 200, q_other, s, True)

    # --- staro pitanje bez subject_id: predmet testa ---
    s = question_state(q_legacy)
    check("TEACHER menja staro pitanje (predmet iz testa)", put_q(teacher, q_legacy), 200, q_legacy, s, True)

    # --- zakljucana pitanja (i za ADMIN-a) ---
    for label, qid, aid in (("referentni skup", q_ref, a_ref), ("izvor run-a u seriji", q_src, a_src),
                            ("ulaz skupa u seriji", q_set, a_set)):
        s = question_state(qid)
        r = check(f"ADMIN menja pitanje: {label}", put_q(admin, qid), 409, qid, s, False)
        check(f"TEACHER menja odgovor: {label}", put_a(teacher, aid), 409, qid, s, False)
        check(f"TEACHER brise pitanje: {label}", delete_q(teacher, qid), 409, qid, s, False)
        check(f"ADMIN dodaje odgovor: {label}", post_a(admin, qid), 409, qid, s, False)
        check(f"ADMIN brise odgovor: {label}", delete_a(admin, aid), 409, qid, s, False)
        if label == "referentni skup":
            record("poruka za zakljucano pitanje", QUESTION_LOCKED_ERROR, str((r.get_json() or {}).get("error")),
                   (r.get_json() or {}).get("error") == QUESTION_LOCKED_ERROR)

    s = question_state(q_free)
    check("run bez serije ne zakljucava", put_q(teacher, q_free), 200, q_free, s, True)

    # --- brisanje svog pitanja ---
    r = delete_q(teacher, q_del)
    gone = question_state(q_del) is None
    record("TEACHER brise svoje pitanje", "200, obrisano", f"{r.status_code}, obrisano={gone}", r.status_code == 200 and gone)

    # --- nepostojece ---
    check("izmena nepostojeceg pitanja", put_q(admin, missing_q), 404)
    check("brisanje nepostojeceg pitanja", delete_q(admin, missing_q), 404)
    check("izmena nepostojeceg odgovora", put_a(admin, missing_a), 404)
    check("brisanje nepostojeceg odgovora", delete_a(admin, missing_a), 404)
    check("dodavanje odgovora nepostojecem pitanju", post_a(admin, missing_q), 404)
    check("izmena bez teksta (validacija pre provere)", client.put(f"/api/questions/{q_own}", headers=teacher["headers"], json={"question_text": ""}), 400)


def cleanup():
    def ph(ids):
        return ",".join(["%s"] * len(ids))

    c = created
    if c["runs"]:
        db_exec(f"DELETE FROM ai_generation_runs WHERE id IN ({ph(c['runs'])})", c["runs"])
    if c["reference_sets"]:
        db_exec(f"DELETE FROM reference_set_questions WHERE reference_set_id IN ({ph(c['reference_sets'])})", c["reference_sets"])
        db_exec(f"DELETE FROM reference_sets WHERE id IN ({ph(c['reference_sets'])})", c["reference_sets"])
    if c["batches"]:
        db_exec(f"DELETE FROM evaluation_batches WHERE id IN ({ph(c['batches'])})", c["batches"])
    if c["questions"]:
        db_exec(f"DELETE FROM exam_answers WHERE question_id IN ({ph(c['questions'])})", c["questions"])
        db_exec(f"DELETE FROM exam_questions WHERE id IN ({ph(c['questions'])})", c["questions"])
    if c["exams"]:
        db_exec(f"DELETE FROM exams WHERE id IN ({ph(c['exams'])})", c["exams"])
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
