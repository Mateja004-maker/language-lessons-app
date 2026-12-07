// Predaja testa (ExamTakeView): telo zahteva za POST /api/exams/<id>/submit.
//
// - answers: izabrani ponudjeni odgovori {question_id: answer_id} (kao ranije);
// - text_answers: upisan tekst za otvorena pitanja i kod za programske zadatke;
// - answer_languages: samo za programske zadatke sa upisanim kodom (podrazumevano
//   python). Kljuc se ne salje kad takvih nema, pa je predaja testa bez programskih
//   zadataka ista kao ranije.
// Cista funkcija bez Vue-a, da bi mogla da se testira (tests/examAnswers.test.mjs).

// Isti spisak kao PROGRAMMING_LANGUAGES u backend/app.py. Test primeri se kao pomoc
// nastavniku pokrecu samo za Python.
export const PROGRAMMING_LANGUAGES = [
  { value: 'python', label: 'Python' },
  { value: 'c', label: 'C' },
  { value: 'cpp', label: 'C++' },
  { value: 'java', label: 'Java' },
  { value: 'csharp', label: 'C#' },
  { value: 'javascript', label: 'JavaScript' },
  { value: 'drugo', label: 'Drugi jezik' }
]
export const DEFAULT_PROGRAMMING_LANGUAGE = 'python'
export const RUNNABLE_LANGUAGE = 'python'

export function languageLabel(value) {
  return PROGRAMMING_LANGUAGES.find((l) => l.value === value)?.label || value || ''
}

export function buildSubmitPayload({ questions = [], answers = {}, textAnswers = {}, answerLanguages = {}, tabWarnings = 0 } = {}) {
  const payload = { answers, text_answers: textAnswers, tab_warnings: tabWarnings }
  const languages = {}
  for (const q of questions) {
    if (q.question_type !== 'programming') continue
    if (!(textAnswers[q.id] || '').trim()) continue
    languages[q.id] = answerLanguages[q.id] || DEFAULT_PROGRAMMING_LANGUAGE
  }
  if (Object.keys(languages).length) payload.answer_languages = languages
  return payload
}

// Raspodela poena otvorenog pitanja (analiza po pitanjima): procenat za sirinu trake.
export function distributionBars(distribution = []) {
  const total = distribution.reduce((n, d) => n + (Number(d.count) || 0), 0)
  return distribution.map((d) => ({
    points: d.points,
    count: Number(d.count) || 0,
    pct: total ? Math.round(((Number(d.count) || 0) / total) * 100) : 0
  }))
}

// Da li pitanje iz banke moze u test (ExamDetailsView, dodavanje iz banke).
// Ista pravila kao objavljivanje testa (backend PUT /api/exams/<id>/publish):
// - MC: bar 2 ponudjena odgovora (jedan ponudjen odgovor ne moze);
// - programski zadatak (test primeri, bez ponudjenih odgovora): samo sa referentnim resenjem;
// - otvoreno pitanje (bez ponudjenih odgovora i test primera): uvek.
// Vraca { ok, kind, reason }; reason je tekst za poruku ispod liste kad ok = false.
export function bankQuestionEligibility(q = {}) {
  const answers = Number(q.answer_count) || 0
  const testCases = Number(q.test_case_count) || 0
  if (answers >= 2) return { ok: true, kind: 'mc', reason: '' }
  if (answers === 1) return { ok: false, kind: 'mc', reason: 'ima samo jedan ponuđeni odgovor (potrebna su bar dva)' }
  if (testCases > 0) {
    return q.has_reference_solution
      ? { ok: true, kind: 'programming', reason: '' }
      : { ok: false, kind: 'programming', reason: 'programski zadatak bez referentnog rešenja' }
  }
  return { ok: true, kind: 'open', reason: '' }
}
