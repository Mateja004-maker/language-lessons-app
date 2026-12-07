"""Staticka provera app.py (bez baze i mreze): odgovor sa tekstom izuzetka
({"error": str(e)}) sme da postoji samo u AI i eksperimentalnim rutama, koje se
po dogovoru ne diraju. Ostale rute vracaju server_error(e) (opsta poruka, detalj u log)."""
import os
import re
import sys
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")

ALLOWED = {
    "generate_similar_question", "list_ai_artifacts", "get_ai_artifact", "review_ai_artifact",
    "generate_explanation", "review_explanation_artifact_route", "rate_explanation_artifact_route",
    "create_evaluation_batch", "create_reference_set", "list_reference_sets", "get_reference_set",
    "list_second_rating", "get_second_rating", "submit_second_rating", "close_evaluation_batch",
    "generate_similar_from_exam", "export_evaluation_batch",
}


def raw_error_functions():
    found = {}
    fn = None
    with open(APP, encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            m = re.match(r"def (\w+)\(", line)
            if m:
                fn = m.group(1)
            if re.search(r"jsonify\(\{[^}]*str\((e|exc|err)\)", line):
                found.setdefault(fn, []).append(lineno)
    return found


class NoRawErrorsTest(unittest.TestCase):
    def test_raw_errors_only_in_excluded_routes(self):
        outside = {fn: lines for fn, lines in raw_error_functions().items() if fn not in ALLOWED}
        self.assertEqual(outside, {}, f"str(e) u odgovoru van AI/eksperimentalnih ruta: {outside}")

    def test_db_health_has_no_details(self):
        with open(APP, encoding="utf-8") as fh:
            src = fh.read()
        body = src[src.index("def db_health"):]
        body = body[:body.index("\n@app.")]
        self.assertNotIn("str(e)", body)

    def test_role_required_message_is_serbian(self):
        # samo role_required; "Forbidden" u AI rutama se po dogovoru ne dira
        with open(APP, encoding="utf-8") as fh:
            src = fh.read()
        body = src[src.index("def role_required"):]
        body = body[:body.index("\ndef ", 1)]
        self.assertNotIn("Forbidden", body)
        self.assertIn("ROLE_FORBIDDEN_MESSAGE", body)


if __name__ == "__main__":
    sys.exit(unittest.main())
