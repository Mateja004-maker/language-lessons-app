// Testovi zajednickog stanja rezultata (src/services/resultStatus.js).
// Pokretanje iz foldera frontend/:  npm test
import test from 'node:test'
import assert from 'node:assert/strict'

import { PASS_RATIO, resultStatus } from '../src/services/resultStatus.js'

test('prag za polaganje je 50%', () => {
  assert.equal(PASS_RATIO, 0.5)
})

test('polozeno / nije polozeno kao ranije', () => {
  assert.equal(resultStatus({ score: 5, total: 10 }).key, 'passed')
  assert.equal(resultStatus({ score: 10, total: 10 }).key, 'passed')
  assert.equal(resultStatus({ score: 4, total: 10 }).key, 'failed')
  assert.equal(resultStatus({ score: 0, total: 0 }).key, 'failed')
  assert.equal(resultStatus({ score: 2, total: '4' }).key, 'passed') // total moze stici kao tekst ("4")
})

test('ceka ocenu ima prednost nad poenima', () => {
  for (const needsGrading of [true, 1, '1']) {
    const s = resultStatus({ score: 10, total: 10, needsGrading })
    assert.equal(s.key, 'pending', String(needsGrading))
    assert.equal(s.label, 'Čeka ocenu')
  }
})

test('needs_grading 0 / false / bez vrednosti ne menja rezultat', () => {
  for (const needsGrading of [false, 0, '0', null, undefined]) {
    assert.equal(resultStatus({ score: 6, total: 10, needsGrading }).key, 'passed', String(needsGrading))
  }
})

test('oznake i boje', () => {
  assert.deepEqual(
    [resultStatus({ score: 9, total: 10 }), resultStatus({ score: 1, total: 10 }), resultStatus({ needsGrading: 1 })]
      .map((s) => [s.label, s.cls]),
    [['Položeno', 'bg-success'], ['Nije položeno', 'bg-danger'], ['Čeka ocenu', 'bg-warning text-dark']]
  )
})

test('bez argumenata ne puca', () => {
  assert.equal(resultStatus().key, 'failed')
})
