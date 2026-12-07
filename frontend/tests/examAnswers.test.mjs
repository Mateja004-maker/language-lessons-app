// Testovi tela predaje testa i raspodele poena (src/services/examAnswers.js).
// Pokretanje iz foldera frontend/:  npm test
import test from 'node:test'
import assert from 'node:assert/strict'

import {
  PROGRAMMING_LANGUAGES,
  buildSubmitPayload,
  distributionBars,
  languageLabel
} from '../src/services/examAnswers.js'

const questions = [
  { id: 1, question_type: 'mc' },
  { id: 2, question_type: 'open' },
  { id: 3, question_type: 'programming' },
  { id: 4, question_type: 'programming' }
]

test('test bez programskih zadataka: telo isto kao ranije (bez answer_languages)', () => {
  const payload = buildSubmitPayload({
    questions: questions.slice(0, 2),
    answers: { 1: 10 },
    textAnswers: { 2: 'tekst' },
    tabWarnings: 1
  })
  assert.deepEqual(payload, { answers: { 1: 10 }, text_answers: { 2: 'tekst' }, tab_warnings: 1 })
})

test('programski zadatak: jezik se salje samo uz upisan kod, podrazumevano python', () => {
  const payload = buildSubmitPayload({
    questions,
    textAnswers: { 3: 'print(1)', 4: '   ' },
    answerLanguages: { 4: 'java' }
  })
  assert.deepEqual(payload.answer_languages, { 3: 'python' })
})

test('izabran jezik se cuva', () => {
  const payload = buildSubmitPayload({ questions, textAnswers: { 4: 'class A {}' }, answerLanguages: { 4: 'java' } })
  assert.deepEqual(payload.answer_languages, { 4: 'java' })
})

test('spisak jezika i oznake', () => {
  assert.equal(PROGRAMMING_LANGUAGES[0].value, 'python')
  assert.equal(languageLabel('cpp'), 'C++')
  assert.equal(languageLabel('nepoznat'), 'nepoznat')
})

test('raspodela poena: procenti od ocenjenih odgovora', () => {
  const bars = distributionBars([{ points: 0, count: 1 }, { points: 1, count: 0 }, { points: 2, count: 3 }])
  assert.deepEqual(bars.map((b) => b.pct), [25, 0, 75])
  assert.deepEqual(distributionBars([{ points: 0, count: 0 }]).map((b) => b.pct), [0])
})
