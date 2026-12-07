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
