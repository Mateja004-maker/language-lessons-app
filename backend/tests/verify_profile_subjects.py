"""Provera da korisnik ne moze sam sebi da menja predmete kroz PUT /api/profile.

Pokretanje (iz foldera backend/):
    python tests/verify_profile_subjects.py

Kroz app.test_client() nad bazom iz backend/.env:
- STUDENT i TEACHER salju subject_ids -> 200, predmeti ostaju isti, display_name se menja;
- korisnik bez predmeta ne moze sebi da doda predmet;
- nepostojeci subject_ids se ignorisu (nema greske);
- learning_language_id se i dalje proverava nad tabelom languages;
- ADMIN i dalje dodeljuje predmete kroz PUT /api/users/<id>/subjects.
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
COUNTED_TABLES = ("users", "subjects", "languages", "student_subjects", "teacher_subjects")

TAG = uuid.uuid4().hex[:6]
created = {"subjects": [], "users": [], "languages": []}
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
    sid = db_exec("INSERT INTO subjects (code, name) VALUES (%s, %s)", (f"P{label}{TAG}"[:10], f"tmp-verify {label} {TAG}"))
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
    return {"id": uid, "role": role, "headers": {"Authorization": f"Bearer {token}"}}


def subjects_of(user):
    table, column = SUBJECT_TABLES[user["role"]]
    return sorted(r["subject_id"] for r in db_all(f"SELECT subject_id FROM {table} WHERE {column} = %s", (user["id"],)))


def user_row(user):
    return db_one("SELECT display_name, learning_language_id FROM users WHERE id = %s", (user["id"],))


def record(case, expected, got, ok):
    results.append((case, expected, got, "OK" if ok else "PALO"))


def run():
    client = app.test_client()

    subj_a = make_subject("A")
    subj_b = make_subject("B")
    lang_id = db_exec("INSERT INTO languages (code, name) VALUES (%s, %s)", (f"t{TAG}"[:10], f"tmp-verify {TAG}"))
    created["languages"].append(lang_id)
    missing_subject = db_one("SELECT COALESCE(MAX(id), 0) AS m FROM subjects")["m"] + 100000
    missing_language = db_one("SELECT COALESCE(MAX(id), 0) AS m FROM languages")["m"] + 100000

    student = make_user("STUDENT", "student", [subj_a])
    teacher = make_user("TEACHER", "teacher", [subj_a])
    newcomer = make_user("STUDENT", "newcomer")
    admin = make_user("ADMIN", "admin")

    def put_profile(user, body):
        return client.put("/api/profile", headers=user["headers"], json=body)

    for user, label in ((student, "STUDENT"), (teacher, "TEACHER")):
        r = put_profile(user, {"display_name": f"novo ime {label}", "subject_ids": [subj_a, subj_b]})
        subs, row = subjects_of(user), user_row(user)
        ok = r.status_code == 200 and subs == [subj_a] and row["display_name"] == f"novo ime {label}"
        record(f"{label} salje subject_ids [A, B]", "200, predmeti [A], ime promenjeno",
               f"{r.status_code}, predmeti {subs}, ime {row['display_name']!r}", ok)

        r = put_profile(user, {"display_name": "x", "subject_ids": []})
        subs = subjects_of(user)
        record(f"{label} salje prazan subject_ids", "200, predmeti [A]", f"{r.status_code}, predmeti {subs}",
               r.status_code == 200 and subs == [subj_a])

    r = put_profile(newcomer, {"display_name": "novi", "subject_ids": [subj_a]})
    subs = subjects_of(newcomer)
    record("STUDENT bez predmeta bira predmet", "200, predmeti []", f"{r.status_code}, predmeti {subs}",
           r.status_code == 200 and subs == [])

    r = put_profile(student, {"display_name": "y", "subject_ids": [missing_subject]})
    record("nepostojeci subject_id se ignorise", "200, predmeti [A]", f"{r.status_code}, predmeti {subjects_of(student)}",
           r.status_code == 200 and subjects_of(student) == [subj_a])

    r = put_profile(student, {"display_name": "z", "learning_language_id": lang_id})
    lang = user_row(student)["learning_language_id"]
    record("postojeci learning_language_id", "200, upisan", f"{r.status_code}, {lang}", r.status_code == 200 and lang == lang_id)

    r = put_profile(student, {"display_name": "z", "learning_language_id": missing_language})
    lang = user_row(student)["learning_language_id"]
    record("nepostojeci learning_language_id", "400, nepromenjen", f"{r.status_code}, {lang}", r.status_code == 400 and lang == lang_id)

    r = put_profile(admin, {"display_name": "admin novo", "subject_ids": [subj_a]})
    record("ADMIN menja svoj profil", "200", f"{r.status_code}", r.status_code == 200)

    r = client.put(f"/api/users/{newcomer['id']}/subjects", headers=admin["headers"], json={"subject_ids": [subj_a, subj_b]})
    subs = subjects_of(newcomer)
    record("ADMIN dodeljuje predmete (PUT /api/users/<id>/subjects)", "200, predmeti [A, B]", f"{r.status_code}, predmeti {subs}",
           r.status_code == 200 and subs == sorted([subj_a, subj_b]))

    r = client.put(f"/api/users/{newcomer['id']}/subjects", headers=student["headers"], json={"subject_ids": [subj_b]})
    record("STUDENT zove admin rutu za predmete", "403, predmeti [A, B]", f"{r.status_code}, predmeti {subjects_of(newcomer)}",
           r.status_code == 403 and subjects_of(newcomer) == sorted([subj_a, subj_b]))


def cleanup():
    def ph(ids):
        return ",".join(["%s"] * len(ids))

    users, subjects, languages = created["users"], created["subjects"], created["languages"]
    if users:
        db_exec(f"DELETE FROM student_subjects WHERE student_id IN ({ph(users)})", users)
        db_exec(f"DELETE FROM teacher_subjects WHERE teacher_id IN ({ph(users)})", users)
        db_exec(f"DELETE FROM users WHERE id IN ({ph(users)})", users)
    if subjects:
        db_exec(f"DELETE FROM subjects WHERE id IN ({ph(subjects)})", subjects)
    if languages:
        db_exec(f"DELETE FROM languages WHERE id IN ({ph(languages)})", languages)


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
