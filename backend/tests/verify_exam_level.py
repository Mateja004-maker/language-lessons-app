"""Provera da je nivo testa (A1-C2, nasledje skole jezika) neobavezan.

Pokretanje (iz foldera backend/):
    python tests/verify_exam_level.py

POST /api/exams kroz app.test_client() nad bazom iz backend/.env:
- bez level -> 201, exams.level = '' (kolona je NOT NULL);
- sa level -> 201, vrednost se upisuje kao i ranije;
- bez naziva ili predmeta -> 400 kao i ranije.
Privremeni podaci se brisu na kraju; broj redova u exams/users/subjects
se poredi pre i posle.
"""
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask_jwt_extended import create_access_token  # noqa: E402

from app import app, get_db_connection  # noqa: E402

TAG = uuid.uuid4().hex[:6]
created = {"subjects": [], "users": [], "exams": []}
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
    return {t: db_one(f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in ("exams", "users", "subjects", "teacher_subjects")}


def record(case, expected, got, ok):
    results.append((case, expected, got, "OK" if ok else "PALO"))


def run():
    client = app.test_client()

    sid = db_exec("INSERT INTO subjects (code, name) VALUES (%s, %s)", (f"TL{TAG}"[:10], f"tmp-verify level {TAG}"))
    created["subjects"].append(sid)
    uid = db_exec(
        "INSERT INTO users (email, password_hash, role_id, display_name, is_active) VALUES (%s, '!', 2, 'tmp', 1)",
        (f"tmp-verify-{TAG}-teacher@example.invalid",),
    )
    created["users"].append(uid)
    db_exec("INSERT INTO teacher_subjects (teacher_id, subject_id) VALUES (%s, %s)", (uid, sid))
    with app.app_context():
        token = create_access_token(identity=str(uid), additional_claims={"role": "TEACHER", "email": "tmp"})
    headers = {"Authorization": f"Bearer {token}"}

    def create(body):
        r = client.post("/api/exams", headers=headers, json=body)
        exam_id = (r.get_json() or {}).get("exam_id")
        if exam_id:
            created["exams"].append(exam_id)
        return r, exam_id

    r, eid = create({"title": f"tmp-verify {TAG}", "subject_id": sid, "duration_minutes": 20})
    level = db_one("SELECT level FROM exams WHERE id = %s", (eid,))["level"] if eid else None
    record("test bez nivoa", "201, level = ''", f"{r.status_code}, level={level!r}", r.status_code == 201 and level == "")

    r, eid = create({"title": f"tmp-verify {TAG}", "subject_id": sid, "level": " B1 "})
    level = db_one("SELECT level FROM exams WHERE id = %s", (eid,))["level"] if eid else None
    record("test sa nivoom (staro ponasanje)", "201, level = 'B1'", f"{r.status_code}, level={level!r}", r.status_code == 201 and level == "B1")

    r, eid = create({"title": f"tmp-verify {TAG}", "subject_id": sid, "level": None})
    level = db_one("SELECT level FROM exams WHERE id = %s", (eid,))["level"] if eid else None
    record("level = null", "201, level = ''", f"{r.status_code}, level={level!r}", r.status_code == 201 and level == "")

    r, _ = create({"subject_id": sid, "level": "A1"})
    record("bez naziva", "400", f"{r.status_code} {r.get_json()}", r.status_code == 400)

    r, _ = create({"title": f"tmp-verify {TAG}"})
    record("bez predmeta", "400", f"{r.status_code} {r.get_json()}", r.status_code == 400)


def cleanup():
    def ph(ids):
        return ",".join(["%s"] * len(ids))

    if created["exams"]:
        db_exec(f"DELETE FROM exams WHERE id IN ({ph(created['exams'])})", created["exams"])
    if created["users"]:
        db_exec(f"DELETE FROM teacher_subjects WHERE teacher_id IN ({ph(created['users'])})", created["users"])
        db_exec(f"DELETE FROM users WHERE id IN ({ph(created['users'])})", created["users"])
    if created["subjects"]:
        db_exec(f"DELETE FROM subjects WHERE id IN ({ph(created['subjects'])})", created["subjects"])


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
