"""Provera poruka o greskama i brisanja korisnika i lekcija.

Pokretanje (iz foldera backend/):
    python tests/verify_errors_and_deletes.py

Kroz app.test_client() nad bazom iz backend/.env:
4. greska u ruti: odgovor 500 sa opstom porukom na srpskom, bez teksta izuzetka;
   tekst izuzetka ide u log servera; /api/db-health bez prijave ne otkriva detalje;
5. brisanje korisnika koji ima AI ocene ili pregledane AI predloge: 409 sa porukom na
   srpskom, korisnik ostaje;
6. brisanje lekcije i korisnika brise i redove u favorite_lessons i lesson_progress;
7. tekst na srpskom: odgovor role_required (403) i Excel izvoz rezultata (naslovi, list).
Privremeni podaci se brisu na kraju; broj redova se poredi pre i posle.
"""
import io
import json
import logging
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask_jwt_extended import create_access_token  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

import app as app_module  # noqa: E402
from app import app, get_db_connection  # noqa: E402

ROLE_IDS = {"ADMIN": 1, "TEACHER": 2, "STUDENT": 3}
COUNTED_TABLES = ("users", "subjects", "lessons", "favorite_lessons", "lesson_progress", "teacher_subjects",
                  "ai_generation_runs", "ai_generated_artifacts", "ai_evaluations", "exams")
SECRET = "TAJNI-DETALJ-IZUZETKA"

TAG = uuid.uuid4().hex[:6]
created = {"users": [], "subjects": [], "lessons": [], "runs": [], "artifacts": [], "evaluations": [], "exams": []}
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


def record(case, expected, got, ok):
    results.append((case, expected, got, "OK" if ok else "PALO"))


def make_user(role, label):
    uid = db_exec("INSERT INTO users (email, password_hash, role_id, display_name, is_active) VALUES (%s, '!', %s, %s, 1)",
                  (f"tmp-verify-ed-{TAG}-{label}@example.invalid", ROLE_IDS[role], f"tmp {label}"))
    created["users"].append(uid)
    with app.app_context():
        token = create_access_token(identity=str(uid), additional_claims={"role": role, "email": f"tmp-{label}"})
    return {"id": uid, "headers": {"Authorization": f"Bearer {token}"}}


def make_lesson(subject_id, label):
    lid = db_exec("INSERT INTO lessons (subject_id, level, title) VALUES (%s, '', %s)",
                  (subject_id, f"tmp-verify {label} {TAG}"))
    created["lessons"].append(lid)
    return lid


def link_lesson(user_id, lesson_id):
    db_exec("INSERT INTO favorite_lessons (user_id, lesson_id) VALUES (%s, %s)", (user_id, lesson_id))
    db_exec("INSERT INTO lesson_progress (user_id, lesson_id) VALUES (%s, %s)", (user_id, lesson_id))


def lesson_links(column, value):
    fav = db_one(f"SELECT COUNT(*) AS n FROM favorite_lessons WHERE {column} = %s", (value,))["n"]
    prog = db_one(f"SELECT COUNT(*) AS n FROM lesson_progress WHERE {column} = %s", (value,))["n"]
    return fav, prog


def make_artifact(reviewed_by=None):
    model_id = db_one("SELECT id FROM ai_models ORDER BY id LIMIT 1")["id"]
    prompt_id = db_one("SELECT id FROM ai_prompts ORDER BY id LIMIT 1")["id"]
    rid = db_exec("INSERT INTO ai_generation_runs (model_id, prompt_id, purpose, params_used) VALUES (%s, %s, 'question', %s)",
                  (model_id, prompt_id, json.dumps({"tmp": TAG})))
    created["runs"].append(rid)
    aid = db_exec("INSERT INTO ai_generated_artifacts (generation_run_id, artifact_type, status, original_text, reviewed_by) "
                  "VALUES (%s, 'question', 'predlog', %s, %s)", (rid, f"tmp {TAG}", reviewed_by))
    created["artifacts"].append(aid)
    return aid


class ListHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.messages = []

    def emit(self, rec):
        self.messages.append(rec.getMessage() + (str(rec.exc_info[1]) if rec.exc_info else ""))


def check_server_errors(client, admin):
    handler = ListHandler()
    app.logger.addHandler(handler)
    original = app_module.get_db_connection

    def broken_connection():
        raise RuntimeError(f"{SECRET} (Access denied for user 'x'@'localhost')")

    app_module.get_db_connection = broken_connection
    try:
        for url, headers in (("/api/subjects", admin["headers"]), ("/api/users", admin["headers"]),
                             (f"/api/exams/1", admin["headers"])):
            r = client.get(url, headers=headers)
            text = r.get_data(as_text=True)
            message = (r.get_json(silent=True) or {}).get("error")
            ok = r.status_code == 500 and message == app_module.SERVER_ERROR_MESSAGE and SECRET not in text
            record(f"greska u ruti GET {url}", "500 + opsta poruka", f"{r.status_code} {message}", ok)
        r = client.get("/api/db-health")
        body = r.get_json(silent=True) or {}
        ok = r.status_code == 500 and SECRET not in r.get_data(as_text=True) and "message" not in body
        record("db-health bez prijave, baza nedostupna", "500 bez detalja", f"{r.status_code} {body}", ok)
    finally:
        app_module.get_db_connection = original
        app.logger.removeHandler(handler)
    logged = sum(1 for m in handler.messages if SECRET in m)
    record("tekst izuzetka je u logu servera", ">= 4 zapisa", str(logged), logged >= 4)

    r = client.get("/api/db-health")
    record("db-health radi kad je baza dostupna", "200", str(r.status_code), r.status_code == 200)


def run():
    client = app.test_client()
    admin = make_user("ADMIN", "admin")

    # --- 4. greske ---
    check_server_errors(client, admin)

    subject = db_exec("INSERT INTO subjects (code, name) VALUES (%s, %s)", (f"E{TAG}"[:10], f"tmp-verify ed {TAG}"))
    created["subjects"].append(subject)

    # --- 5. brisanje korisnika sa AI podacima ---
    rater = make_user("TEACHER", "ocenjivac")
    artifact = make_artifact()
    rubric = db_one("SELECT id FROM ai_rubric_definitions ORDER BY id LIMIT 1")["id"]
    created["evaluations"].append(db_exec(
        "INSERT INTO ai_evaluations (artifact_id, rubric_definition_id, evaluator_id, evaluator_role, score) "
        "VALUES (%s, %s, %s, 'TEACHER', 3)", (artifact, rubric, rater["id"])))
    reviewer = make_user("TEACHER", "pregledao")
    make_artifact(reviewed_by=reviewer["id"])

    for label, user in (("ima AI ocenu", rater), ("pregledao AI predlog", reviewer)):
        r = client.delete(f"/api/users/{user['id']}", headers=admin["headers"])
        message = (r.get_json(silent=True) or {}).get("error") or ""
        still = db_one("SELECT COUNT(*) AS n FROM users WHERE id = %s", (user["id"],))["n"]
        ok = r.status_code == 409 and "ne može da se obriše" in message and "eksperimenta" in message and still == 1
        record(f"brisanje korisnika koji {label}", "409 + poruka, korisnik ostaje", f"{r.status_code} {message[:60]} / ostao={still}", ok)

    # --- 6. brisanje lekcije i korisnika brise omiljene i pregledane lekcije ---
    student = make_user("STUDENT", "student")
    other = make_user("STUDENT", "drugi")
    lesson_a = make_lesson(subject, "A")
    lesson_b = make_lesson(subject, "B")
    link_lesson(student["id"], lesson_a)
    link_lesson(other["id"], lesson_a)
    link_lesson(other["id"], lesson_b)

    r = client.delete(f"/api/lessons/{lesson_a}", headers=admin["headers"])
    left = lesson_links("lesson_id", lesson_a)
    record("brisanje lekcije: status", "200", str(r.status_code), r.status_code == 200)
    record("brisanje lekcije brise omiljene i napredak", "(0, 0)", str(left), left == (0, 0))
    kept = lesson_links("lesson_id", lesson_b)
    record("druga lekcija ostaje netaknuta", "(1, 1)", str(kept), kept == (1, 1))

    r = client.delete(f"/api/users/{other['id']}", headers=admin["headers"])
    left = lesson_links("user_id", other["id"])
    record("brisanje korisnika: status", "200", str(r.status_code), r.status_code == 200)
    record("brisanje korisnika brise omiljene i napredak", "(0, 0)", str(left), left == (0, 0))
    gone = db_one("SELECT COUNT(*) AS n FROM users WHERE id = %s", (other["id"],))["n"]
    record("korisnik je obrisan", "0", str(gone), gone == 0)

    # --- 7. tekst na srpskom ---
    r = client.get("/api/users", headers=student["headers"])
    message = (r.get_json(silent=True) or {}).get("error")
    record("pogresna uloga (role_required)", "403 + srpska poruka", f"{r.status_code} {message}",
           r.status_code == 403 and message == app_module.ROLE_FORBIDDEN_MESSAGE and "Forbidden" not in r.get_data(as_text=True))
    exam = db_exec("INSERT INTO exams (title, subject_id, level, duration_minutes, is_published, created_by) "
                   "VALUES (%s, %s, '', 30, 1, %s)", (f"tmp-verify ed {TAG}", subject, admin["id"]))
    created["exams"].append(exam)
    r = client.get(f"/api/exams/{exam}/results/export", headers=admin["headers"])
    ws = load_workbook(io.BytesIO(r.data)).active
    header = [c.value for c in ws[1]]
    expected = ["Student", "E-pošta", "Poeni", "Ukupno poena", "Procenat", "Status",
                "Upozorenja (napuštanje stranice)", "Predato"]
    record("Excel izvoz: naslovi kolona", str(expected), str(header), header == expected)
    record("Excel izvoz: naziv lista", "Rezultati testa", ws.title, ws.title == "Rezultati testa")
    disposition = r.headers.get("Content-Disposition", "")
    record("Excel izvoz: ime fajla", f"test_{exam}_rezultati.xlsx", disposition, f"test_{exam}_rezultati.xlsx" in disposition)


def cleanup():
    def ph(ids):
        return ",".join(["%s"] * len(ids))
    if created["exams"]:
        db_exec(f"DELETE FROM exams WHERE id IN ({ph(created['exams'])})", created["exams"])
    if created["evaluations"]:
        db_exec(f"DELETE FROM ai_evaluations WHERE id IN ({ph(created['evaluations'])})", created["evaluations"])
    if created["artifacts"]:
        db_exec(f"DELETE FROM ai_generated_artifacts WHERE id IN ({ph(created['artifacts'])})", created["artifacts"])
    if created["runs"]:
        db_exec(f"DELETE FROM ai_generation_runs WHERE id IN ({ph(created['runs'])})", created["runs"])
    if created["lessons"]:
        for table in ("favorite_lessons", "lesson_progress"):
            db_exec(f"DELETE FROM {table} WHERE lesson_id IN ({ph(created['lessons'])})", created["lessons"])
        db_exec(f"DELETE FROM lessons WHERE id IN ({ph(created['lessons'])})", created["lessons"])
    if created["users"]:
        for table in ("favorite_lessons", "lesson_progress"):
            db_exec(f"DELETE FROM {table} WHERE user_id IN ({ph(created['users'])})", created["users"])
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
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    before = counts()
    try:
        run()
    finally:
        cleanup()
    after = counts()
    record("broj redova pre i posle", str(before), str(after), before == after)
    sys.exit(1 if print_table() else 0)
