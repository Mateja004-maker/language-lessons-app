"""Programska pitanja i referentni odgovor: zajednicka provera za uvoz
(tools/import_question_set.py) i za rutu PUT /api/questions/<id>/programming.

Vrste pitanja (bez baze, samo iz podataka):
  - "mc": ima ponudjene odgovore (answers);
  - "programsko": ima test primere (test_cases) i reference_solution, koje
    mora da prodje sve primere (code_executor.run_against_test_cases, isto
    kao mehanicka provera objasnjenja u rezimu B);
  - "otvoreno": bez ponudjenih odgovora i bez test primera; moze da ima
    reference_solution kao referentni odgovor (tekst ili kod), koji se ne
    izvrsava.
code_executor se ovde samo koristi, ne menja.
"""
import code_executor


def _text(value):
    return value.strip() if isinstance(value, str) else None


def question_kind(question):
    """Vrsta pitanja iz recnika sa kljucevima answers / reference_solution / test_cases."""
    if question.get("answers") is not None:
        return "mc"
    if question.get("test_cases") is not None:
        return "programsko"
    return "otvoreno"


def programming_errors(reference_solution, test_cases):
    """Greske u reference_solution / test_cases (prazna lista = u redu). Bez baze.
    test_cases None = referentni odgovor bez primera (reference_solution obavezan)."""
    errors = []
    if test_cases is None:
        if not _text(reference_solution):
            errors.append("reference_solution mora biti neprazan tekst")
        return errors
    if not _text(reference_solution):
        errors.append("reference_solution je obavezan uz test_cases")
    if (not isinstance(test_cases, list) or not test_cases
            or any(not isinstance(c, dict) or not isinstance(c.get("expected_output"), str)
                   or not isinstance(c.get("input_data", ""), str) for c in test_cases)):
        errors.append("test_cases mora biti neprazan niz sa input_data i expected_output (stringovi)")
    return errors


def normalize_cases(test_cases):
    """Oblik koji ocekuje code_executor (i redovi exam_question_test_cases): order_no od 0."""
    return [{"order_no": n, "input_data": c.get("input_data", ""), "expected_output": c["expected_output"]}
            for n, c in enumerate(test_cases)]


def run_solution(reference_solution, test_cases):
    """Pokrece reference_solution nad test primerima. Vraca rezultat
    code_executor.run_against_test_cases ({"all_passed", "results"})."""
    return code_executor.run_against_test_cases(reference_solution, normalize_cases(test_cases))


def failed_case_messages(check):
    """Poruke za primere koji nisu prosli, npr.
    "test primer 1: očekivano '3', dobijeno '4' (greska)"."""
    return [
        f"test primer {r['order_no']}: očekivano {r['expected_output']!r}, "
        f"dobijeno {r['actual_output']!r}" + (f" ({r['error']})" if r.get("error") else "")
        for r in check["results"] if not r["passed"]
    ]
