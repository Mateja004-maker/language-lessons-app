"""Unit testovi za question_programming (zajednicka provera uvoza i rute
PUT /api/questions/<id>/programming). Bez baze i mreze; run_solution pokrece
pravi code_executor nad malim programom.

    python tests/test_question_programming.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import question_programming as qp  # noqa: E402

SUM = "a = int(input())\nb = int(input())\nprint(a + b)\n"
CASES = [{"input_data": "2\n3", "expected_output": "5"}, {"input_data": "10\n-4", "expected_output": "6"}]


class QuestionKindTest(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(qp.question_kind({"answers": []}), "mc")
        self.assertEqual(qp.question_kind({"reference_solution": "x", "test_cases": CASES}), "programsko")
        self.assertEqual(qp.question_kind({"test_cases": []}), "programsko")
        self.assertEqual(qp.question_kind({"reference_solution": "x"}), "otvoreno")
        self.assertEqual(qp.question_kind({}), "otvoreno")


class ProgrammingErrorsTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(qp.programming_errors(SUM, CASES), [])
        self.assertEqual(qp.programming_errors("Referentni odgovor", None), [])
        self.assertEqual(qp.programming_errors(SUM, [{"expected_output": "5"}]), [])  # input_data neobavezan

    def test_reference_answer_must_be_text(self):
        for value in (None, "", "   ", 5):
            self.assertEqual(qp.programming_errors(value, None), ["reference_solution mora biti neprazan tekst"])

    def test_same_messages_as_import(self):
        # iste poruke kao ranije u tools/import_question_set.py
        self.assertEqual(qp.programming_errors(None, CASES), ["reference_solution je obavezan uz test_cases"])
        msg = "test_cases mora biti neprazan niz sa input_data i expected_output (stringovi)"
        for cases in ([], "x", [{"input_data": "1"}], [{"expected_output": 5}], [{"expected_output": "1", "input_data": 2}], ["x"]):
            self.assertEqual(qp.programming_errors(SUM, cases), [msg], cases)
        self.assertEqual(qp.programming_errors("", []), ["reference_solution je obavezan uz test_cases", msg])

    def test_normalize_cases(self):
        self.assertEqual(qp.normalize_cases([{"expected_output": "1"}, {"input_data": "a", "expected_output": "2"}]),
                         [{"order_no": 0, "input_data": "", "expected_output": "1"},
                          {"order_no": 1, "input_data": "a", "expected_output": "2"}])


class RunSolutionTest(unittest.TestCase):
    def test_passing_solution(self):
        check = qp.run_solution(SUM, CASES)
        self.assertTrue(check["all_passed"])
        self.assertEqual([r["passed"] for r in check["results"]], [True, True])
        self.assertEqual(qp.failed_case_messages(check), [])

    def test_failing_solution_reports_each_case(self):
        check = qp.run_solution(SUM.replace("a + b", "a - b"), CASES)
        self.assertFalse(check["all_passed"])
        messages = qp.failed_case_messages(check)
        self.assertEqual(len(messages), 2)
        self.assertTrue(messages[0].startswith("test primer 0: očekivano '5', dobijeno '-1'"), messages[0])
        self.assertTrue(messages[1].startswith("test primer 1: očekivano '6', dobijeno '14'"), messages[1])

    def test_error_is_reported(self):
        check = qp.run_solution("raise SystemExit(3)\n", CASES[:1])
        self.assertFalse(check["all_passed"])
        [message] = qp.failed_case_messages(check)
        self.assertTrue(message.startswith("test primer 0: očekivano '5', dobijeno None ("), message)


if __name__ == "__main__":
    unittest.main(verbosity=1)
