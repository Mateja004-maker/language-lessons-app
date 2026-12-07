// Staticka provera izvornih fajlova (bez pregledaca): brisanje lekcije i uklanjanje
// pitanja iz testa traze potvrdu PRE poziva API-ja, a ekrani ne koriste alert()
// (poruke su na stranici, kao u ostatku aplikacije).
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

const views = new URL('../src/views/', import.meta.url)
const read = (name) => readFileSync(new URL(name, views), 'utf8')

function functionBody(src, signature) {
  const start = src.indexOf(signature)
  assert.notEqual(start, -1, `nema ${signature}`)
  return src.slice(start, start + 800)
}

test('ManageLessonsView: potvrda pre brisanja lekcije', () => {
  const body = functionBody(read('ManageLessonsView.vue'), 'async function removeLesson(')
  const confirmAt = body.indexOf('confirm(')
  const deleteAt = body.indexOf("api.delete(")
  assert.ok(confirmAt !== -1 && deleteAt !== -1 && confirmAt < deleteAt)
  assert.match(body, /if \(!confirmed\) return/)
})

test('ExamDetailsView: potvrda pre uklanjanja pitanja iz testa', () => {
  const body = functionBody(read('ExamDetailsView.vue'), 'const removeQuestion = async (')
  const confirmAt = body.indexOf('confirm(')
  const removeAt = body.indexOf('removeQuestionFromExam(')
  assert.ok(confirmAt !== -1 && removeAt !== -1 && confirmAt < removeAt)
  assert.match(body, /if \(!confirmed\) return/)
})

test('ekrani ne koriste alert() ni oznaku "pts"', () => {
  const dir = views.pathname.replace(/^\/([A-Za-z]:)/, '$1')
  for (const file of readdirSync(decodeURIComponent(dir)).filter((f) => f.endsWith('.vue'))) {
    const code = read(file).split('\n').filter((line) => !line.trim().startsWith('//')).join('\n')
    assert.doesNotMatch(code, /\balert\(/, `${file} koristi alert()`)
    assert.doesNotMatch(code, /\bpts\b/, `${file} sadrzi "pts"`)
  }
})
