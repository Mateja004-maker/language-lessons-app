"""Provera tajmera koji racuna server (POST /api/exams/<id>/start) i predaje.

Pokretanje (iz foldera backend/):
    python tests/verify_exam_timer.py

Kroz app.test_client() nad bazom iz backend/.env. Protek vremena se simulira
pomeranjem exam_attempts.started_at unazad (SQL), bez cekanja.
- dva /start vracaju isti pokusaj i isti started_at; rok = min(start + trajanje, close_at);
- predaja u roku (i u 2 min posle roka) prolazi i nastavlja isti pokusaj;
- posle roka + 2 min: /start i predaja dobijaju 403, pokusaj se zatvara (COMPLETED, 0 poena);
- napusten pokusaj se zatvara i pri listanju rezultata (nastavnik, my-results, analiza);
- IN_PROGRESS se ne vidi u rezultatima nastavnika, my-results ni analizi po pitanjima;
- stari tok bez /start radi kao ranije; istovremene predaje -> tacno jedna;
- ucitavanje pitanja posle close_at je dozvoljeno samo studentu u roku za predaju;
- prava pristupa i provere termina za /start.
Privremeni podaci se brisu na kraju; broj redova se poredi pre i posle.
"""
import os
import sys
import threading
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask_jwt_extended import create_access_token  # noqa: E402

from app import app, get_db_connection, ATTEMPT_EXPIRED_ERROR  # noqa: E402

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
    sid = db_exec("INSERT INTO subjects (code, name) VALUES (%s, %s)", (f"M{label}{TAG}"[:10], f"tmp-verify {label} {TAG}"))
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


def make_exam(subject_id, created_by, published=True, duration=30, open_sql="NULL", close_sql="NULL"):
    eid = db_exec(
        f"""INSERT INTO exams (title, subject_id, level, duration_minutes, open_at, close_at, is_published, created_by)
            VALUES (%s, %s, '', %s, {open_sql}, {close_sql}, %s, %s)""",
        (f"tmp-verify {TAG}", subject_id, duration, 1 if published else 0, created_by),
    )
    created["exams"].append(eid)
    return eid


def make_question(subject_id, points, answers):
    qid = db_exec(
        "INSERT INTO exam_questions (subject_id, question_text, points) VALUES (%s, %s, %s)",
        (subject_id, f"tmp-verify pitanje {TAG}", points),
    )
    created["questions"].append(qid)
    ids = [db_exec("INSERT INTO exam_answers (question_id, answer_text, is_correct) VALUES (%s, %s, %s)", (qid, t, int(ok)))
           for t, ok in answers]
    return qid, ids


def attach(exam_id, question_id, order_no):
    db_exec("INSERT INTO exam_test_questions (exam_id, question_id, order_no) VALUES (%s, %s, %s)", (exam_id, question_id, order_no))


def attempt_of(exam_id, student):
    return db_one("SELECT * FROM exam_attempts WHERE exam_id = %s AND student_id = %s", (exam_id, student["id"]))


def attempts_count(exam_id, student):
    return db_one("SELECT COUNT(*) AS n FROM exam_attempts WHERE exam_id = %s AND student_id = %s", (exam_id, student["id"]))["n"]


def backdate(exam_id, student, minutes):
    """Simulira protek vremena: started_at pomeren `minutes` minuta unazad."""
    db_exec("UPDATE exam_attempts SET started_at = NOW() - INTERVAL %s MINUTE WHERE exam_id = %s AND student_id = %s",
            (minutes, exam_id, student["id"]))


def record(case, expected, got, ok):
    results.append((case, expected, got, "OK" if ok else "PALO"))


def run():
    client = app.test_client()

    subj = make_subject("A")
    subj_other = make_subject("B")
    teacher = make_user("TEACHER", "teacher", [subj])
    st = {name: make_user("STUDENT", name, [subj]) for name in
          ("main", "late_start", "late_submit", "grace", "list_t", "list_s", "list_q", "old", "conc", "closed_in", "closed_out", "lim")}

    q1, (a1_ok, a1_bad) = make_question(subj, 2, [("tacan", True), ("netacan", False)])
    q2, (a2_ok, a2_bad) = make_question(subj, 3, [("tacan", True), ("netacan", False)])

    def exam_with_questions(**kw):
        eid = make_exam(subj, teacher["id"], **kw)
        attach(eid, q1, 1)
        attach(eid, q2, 2)
        return eid

    exam = exam_with_questions()
    good = {str(q1): a1_ok, str(q2): a2_bad}  # 2 od 5 poena

    def start(user, exam_id=exam):
        return client.post(f"/api/exams/{exam_id}/start", headers=user["headers"])

    def submit(user, exam_id=exam, answers=None):
        return client.post(f"/api/exams/{exam_id}/submit", headers=user["headers"], json={"answers": answers if answers is not None else good})

    def body(r):
        return r.get_json() or {}

    # --- dva /start: isti pokusaj, isti started_at ---
    s = st["main"]
    r1, r2 = start(s), start(s)
    b1, b2 = body(r1), body(r2)
    record("prvi /start", "200, resumed=False, 0 < remaining <= 1800",
           f"{r1.status_code}, resumed={b1.get('resumed')}, remaining={b1.get('remaining_seconds')}",
           r1.status_code == 200 and b1.get("resumed") is False and 0 < (b1.get("remaining_seconds") or 0) <= 1800)
    record("drugi /start (osvezavanje)", "200, isti attempt_id i started_at, resumed=True",
           f"{r2.status_code}, {b1.get('attempt_id')}={b2.get('attempt_id')}, {b1.get('started_at')}={b2.get('started_at')}, resumed={b2.get('resumed')}",
           r2.status_code == 200 and b1.get("attempt_id") == b2.get("attempt_id")
           and b1.get("started_at") == b2.get("started_at") and b2.get("resumed") is True
           and b2.get("remaining_seconds") <= b1.get("remaining_seconds"))
    record("jedan IN_PROGRESS red posle dva /start", "1, IN_PROGRESS", f"{attempts_count(exam, s)}, {attempt_of(exam, s)['status']}",
           attempts_count(exam, s) == 1 and attempt_of(exam, s)["status"] == "IN_PROGRESS")

    # --- IN_PROGRESS se ne vidi ---
    r = client.get(f"/api/exams/{exam}/results", headers=teacher["headers"])
    record("IN_PROGRESS u rezultatima nastavnika", "nema", str([x["student_id"] for x in body(r) or []]),
           r.status_code == 200 and all(x["student_id"] != s["id"] for x in r.get_json()))
    r = client.get("/api/my-results", headers=s["headers"])
    record("IN_PROGRESS u my-results", "[]", str(r.get_json()), r.status_code == 200 and r.get_json() == [])
    r = client.get(f"/api/my-results/{b1.get('attempt_id')}", headers=s["headers"])
    record("detalj IN_PROGRESS pokusaja", "403", str(r.status_code), r.status_code == 403)
    r = client.get(f"/api/exams/{exam}/question-stats", headers=teacher["headers"])
    record("IN_PROGRESS u analizi po pitanjima", "attempts=0", f"attempts={body(r).get('attempts')}", r.status_code == 200 and body(r).get("attempts") == 0)
    r = client.get("/api/exams", headers=s["headers"])
    row = next((x for x in r.get_json() or [] if x["id"] == exam), {})
    record("IN_PROGRESS na spisku testova studenta", "attempt_status=None", f"attempt_status={row.get('attempt_status')}",
           r.status_code == 200 and row.get("attempt_status") is None)

    # --- predaja u roku: nastavlja isti pokusaj ---
    r = submit(s)
    attempt = attempt_of(exam, s)
    rows = db_one("SELECT COUNT(*) AS n FROM exam_attempt_answers WHERE attempt_id = %s", (attempt["id"],))["n"]
    record("predaja u roku", "200, isti attempt_id, COMPLETED, score 2/5, 2 odgovora, 1 pokusaj",
           f"{r.status_code}, id {body(r).get('attempt_id')}, {attempt['status']}, {attempt['score']}/{attempt['total_points']}, odgovora {rows}, pokusaja {attempts_count(exam, s)}",
           r.status_code == 200 and body(r).get("attempt_id") == b1.get("attempt_id") and attempt["status"] == "COMPLETED"
           and attempt["score"] == 2 and attempt["total_points"] == 5 and rows == 2 and attempts_count(exam, s) == 1
           and attempt["submitted_at"] is not None)
    record("/start posle predaje", "400", f"{start(s).status_code}", start(s).status_code == 400)
    record("ponovna predaja", "400", f"{submit(s).status_code}", submit(s).status_code == 400)

    # --- posle roka + 2 min ---
    s = st["late_start"]
    start(s)
    backdate(exam, s, 33)
    r = start(s)
    a = attempt_of(exam, s)
    record("/start posle roka + 2 min", "403, COMPLETED 0/5", f"{r.status_code} {body(r).get('error')}, {a['status']} {a['score']}/{a['total_points']}",
           r.status_code == 403 and body(r).get("error") == ATTEMPT_EXPIRED_ERROR and a["status"] == "COMPLETED"
           and a["score"] == 0 and a["total_points"] == 5)
    record("/start posle zatvaranja", "400", str(start(s).status_code), start(s).status_code == 400)

    s = st["late_submit"]
    start(s)
    backdate(exam, s, 33)
    r = submit(s)
    a = attempt_of(exam, s)
    rows = db_one("SELECT COUNT(*) AS n FROM exam_attempt_answers WHERE attempt_id = %s", (a["id"],))["n"]
    record("predaja posle roka + 2 min", "403, COMPLETED 0, bez odgovora, 1 pokusaj",
           f"{r.status_code}, {a['status']} {a['score']}, odgovora {rows}, pokusaja {attempts_count(exam, s)}",
           r.status_code == 403 and a["status"] == "COMPLETED" and a["score"] == 0 and rows == 0 and attempts_count(exam, s) == 1)

    s = st["grace"]
    start(s)
    backdate(exam, s, 31)  # rok prosao pre 1 min, jos u 2 min za predaju
    r_start = start(s)
    r = submit(s)
    a = attempt_of(exam, s)
    record("u 2 min posle roka: /start", "200, remaining 0", f"{r_start.status_code}, remaining={body(r_start).get('remaining_seconds')}",
           r_start.status_code == 200 and body(r_start).get("remaining_seconds") == 0)
    record("u 2 min posle roka: predaja", "200, score 2", f"{r.status_code}, {a['status']} {a['score']}",
           r.status_code == 200 and a["status"] == "COMPLETED" and a["score"] == 2)

    # --- napusten pokusaj se zatvara pri listanju ---
    for name in ("list_t", "list_s", "list_q"):
        start(st[name])
        backdate(exam, st[name], 40)
    r = client.get(f"/api/exams/{exam}/results", headers=teacher["headers"])
    listed = {x["student_id"]: x for x in r.get_json() or []}
    x = listed.get(st["list_t"]["id"], {})
    record("rezultati nastavnika zatvaraju napusten pokusaj", "vidi se, 0/5", f"{r.status_code}, {x.get('status')} {x.get('score')}/{x.get('total')}",
           r.status_code == 200 and x.get("status") == "COMPLETED" and x.get("score") == 0 and x.get("total") == 5)
    for name in ("list_s", "list_q"):  # ista lista je zatvorila sve napustene pokusaje ovog testa
        db_exec("UPDATE exam_attempts SET status = 'IN_PROGRESS', score = 0, submitted_at = NULL WHERE exam_id = %s AND student_id = %s",
                (exam, st[name]["id"]))
    r = client.get("/api/my-results", headers=st["list_s"]["headers"])
    record("my-results zatvara napusten pokusaj", "1 rezultat, 0 poena", str([(x["exam_id"], x["score"]) for x in r.get_json() or []]),
           r.status_code == 200 and [(x["exam_id"], x["score"]) for x in r.get_json()] == [(exam, 0)])
    record("posle my-results drugi student i dalje IN_PROGRESS", "IN_PROGRESS", attempt_of(exam, st["list_q"])["status"],
           attempt_of(exam, st["list_q"])["status"] == "IN_PROGRESS")
    before = db_one("SELECT COUNT(*) AS n FROM exam_attempts WHERE exam_id = %s AND status = 'COMPLETED'", (exam,))["n"]
    r = client.get(f"/api/exams/{exam}/question-stats", headers=teacher["headers"])
    record("analiza zatvara napusten pokusaj i broji ga", f"attempts={before + 1}", f"attempts={body(r).get('attempts')}",
           r.status_code == 200 and body(r).get("attempts") == before + 1)

    # --- stari tok bez /start ---
    s = st["old"]
    r = submit(s)
    a = attempt_of(exam, s)
    record("predaja bez /start (stari tok)", "200, COMPLETED, score 2, 1 pokusaj",
           f"{r.status_code}, {a and a['status']} {a and a['score']}, pokusaja {attempts_count(exam, s)}",
           r.status_code == 200 and a["status"] == "COMPLETED" and a["score"] == 2 and attempts_count(exam, s) == 1)

    # --- istovremene predaje posle /start ---
    s = st["conc"]
    start(s)
    barrier = threading.Barrier(2)
    statuses = []

    def concurrent_submit():
        local_client = app.test_client()
        barrier.wait()
        resp = local_client.post(f"/api/exams/{exam}/submit", headers=s["headers"], json={"answers": good})
        statuses.append(resp.status_code)

    threads = [threading.Thread(target=concurrent_submit) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    a = attempt_of(exam, s)
    rows = db_one("SELECT COUNT(*) AS n FROM exam_attempt_answers WHERE attempt_id = %s", (a["id"],))["n"]
    record("dve istovremene predaje posle /start", "statusi [200, 400/409], 1 pokusaj, 2 odgovora",
           f"statusi {sorted(statuses)}, pokusaja {attempts_count(exam, s)}, odgovora {rows}",
           sorted(statuses)[0] == 200 and sorted(statuses)[1] in (400, 409) and attempts_count(exam, s) == 1 and rows == 2)

    # --- rok ogranicen sa close_at ---
    exam_lim = exam_with_questions(close_sql="NOW() + INTERVAL 5 MINUTE")
    r = start(st["lim"], exam_lim)
    record("rok = close_at kad je ranije od trajanja", "remaining <= 300", f"{r.status_code}, remaining={body(r).get('remaining_seconds')}",
           r.status_code == 200 and 0 < body(r).get("remaining_seconds", 0) <= 300)

    # --- ucitavanje pitanja posle close_at ---
    exam_closed = exam_with_questions(close_sql="NOW() - INTERVAL 1 MINUTE")
    db_exec("INSERT INTO exam_attempts (exam_id, student_id, status, started_at) VALUES (%s, %s, 'IN_PROGRESS', NOW() - INTERVAL 2 MINUTE)",
            (exam_closed, st["closed_in"]["id"]))
    r = client.get(f"/api/exams/{exam_closed}", headers=st["closed_in"]["headers"])
    record("pitanja posle close_at, pokusaj u roku za predaju", "200", str(r.status_code), r.status_code == 200 and len(body(r).get("questions", [])) == 2)
    r = start(st["closed_in"], exam_closed)
    record("/start posle close_at, pokusaj u roku za predaju", "200, remaining 0", f"{r.status_code}, remaining={body(r).get('remaining_seconds')}",
           r.status_code == 200 and body(r).get("remaining_seconds") == 0)
    r = submit(st["closed_in"], exam_closed)
    record("predaja posle close_at, pokusaj u roku za predaju", "200", str(r.status_code), r.status_code == 200)
    r = client.get(f"/api/exams/{exam_closed}", headers=st["closed_out"]["headers"])
    record("pitanja posle close_at bez pokusaja", "403", str(r.status_code), r.status_code == 403)
    r = start(st["closed_out"], exam_closed)
    record("/start posle close_at bez pokusaja", "403, bez novog pokusaja", f"{r.status_code}, pokusaja {attempts_count(exam_closed, st['closed_out'])}",
           r.status_code == 403 and attempts_count(exam_closed, st["closed_out"]) == 0)

    # --- prava i termini za /start ---
    exam_draft = exam_with_questions(published=False)
    exam_future = exam_with_questions(open_sql="NOW() + INTERVAL 1 DAY")
    exam_foreign = make_exam(subj_other, teacher["id"])
    missing = db_one("SELECT COALESCE(MAX(id), 0) AS m FROM exams")["m"] + 100000
    probe = st["closed_out"]
    for case, user, eid, expected in (("/start kao TEACHER", teacher, exam, 403), ("/start neobjavljenog testa", probe, exam_draft, 403),
                                      ("/start pre open_at", probe, exam_future, 403), ("/start testa tudjeg predmeta", probe, exam_foreign, 403),
                                      ("/start nepostojeceg testa", probe, missing, 404)):
        r = start(user, eid)
        record(case, str(expected), f"{r.status_code} {body(r).get('error')}", r.status_code == expected)
    record("odbijeni /start ne prave pokusaje", "0",
           str(db_one("SELECT COUNT(*) AS n FROM exam_attempts WHERE exam_id IN (%s, %s, %s)", (exam_draft, exam_future, exam_foreign))["n"]),
           db_one("SELECT COUNT(*) AS n FROM exam_attempts WHERE exam_id IN (%s, %s, %s)", (exam_draft, exam_future, exam_foreign))["n"] == 0)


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
