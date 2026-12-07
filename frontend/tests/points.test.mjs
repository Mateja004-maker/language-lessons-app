import test from 'node:test'
import assert from 'node:assert/strict'
import { pointsLabel, pointsWord } from '../src/services/points.js'

test('oblik reci bod', () => {
  for (const n of [1, 21, 31, 101]) assert.equal(pointsWord(n), 'bod', String(n))
  for (const n of [2, 3, 4, 22, 24, 102]) assert.equal(pointsWord(n), 'boda', String(n))
  for (const n of [0, 5, 10, 11, 12, 13, 14, 15, 20, 25, 111, 112]) assert.equal(pointsWord(n), 'bodova', String(n))
})

test('decimalni i tekstualni broj', () => {
  assert.equal(pointsLabel(1.5), '1,5 boda')
  assert.equal(pointsLabel('2'), '2 boda')
  assert.equal(pointsLabel('2.00'), '2 boda')
  assert.equal(pointsLabel(1), '1 bod')
  assert.equal(pointsLabel(5), '5 bodova')
})
