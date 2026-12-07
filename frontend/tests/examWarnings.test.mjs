// Testovi logike upozorenja dok student radi test (src/services/examWarnings.js).
// Pokretanje iz foldera frontend/:  npm test   (isto sto i: node --test "tests/*.test.mjs")
// Bez pregledaca i bez novih zavisnosti: vreme i tajmeri su lazni.
import test from 'node:test'
import assert from 'node:assert/strict'

import {
  MAX_WARNINGS,
  createWarningTracker,
  shouldCountLeaveOnLoad,
  warningMessage
} from '../src/services/examWarnings.js'

function setup() {
  let clock = 0
  let nextId = 1
  const timers = new Map()
  const warnings = []
  const tracker = createWarningTracker({
    onWarning: (reason) => warnings.push(reason),
    now: () => clock,
    setTimer: (fn, ms) => {
      const id = nextId++
      timers.set(id, { fn, at: clock + ms })
      return id
    },
    clearTimer: (id) => timers.delete(id)
  })
  const advance = (ms) => {
    clock += ms
    for (const [id, t] of [...timers]) {
      if (t.at <= clock) {
        timers.delete(id)
        t.fn()
      }
    }
  }
  return { tracker, warnings, advance }
}

test('pravilo: 3 upozorenja', () => {
  assert.equal(MAX_WARNINGS, 3)
})

test('prelazak na drugi tab (blur + hidden) je jedno upozorenje', () => {
  const { tracker, warnings, advance } = setup()
  tracker.blur()
  tracker.hidden()
  advance(2000)
  assert.deepEqual(warnings, ['tab'])
})

test('posle povratka novi odlazak je novo upozorenje', () => {
  const { tracker, warnings, advance } = setup()
  tracker.blur(); tracker.hidden(); advance(2000)
  tracker.returned()
  advance(2000)
  tracker.blur(); tracker.hidden(); advance(2000)
  assert.deepEqual(warnings, ['tab', 'tab'])
})

test('vise hidden/blur dok student nije vratio fokus racuna se jednom', () => {
  const { tracker, warnings, advance } = setup()
  tracker.hidden()
  advance(3000)
  tracker.hidden()
  tracker.blur()
  advance(3000)
  assert.deepEqual(warnings, ['tab'])
})

test('gubitak fokusa bez promene taba (drugi program) je upozorenje posle kasnjenja', () => {
  const { tracker, warnings, advance } = setup()
  tracker.blur()
  advance(399)
  assert.deepEqual(warnings, [])
  advance(1)
  assert.deepEqual(warnings, ['blur'])
})

test('kratak gubitak fokusa koji se odmah vrati se ne racuna', () => {
  const { tracker, warnings, advance } = setup()
  tracker.blur()
  advance(100)
  tracker.returned()
  advance(2000)
  assert.deepEqual(warnings, [])
})

test('osvezavanje (F5): beforeunload pa hidden se ne racuna', () => {
  const { tracker, warnings, advance } = setup()
  tracker.unloading()
  tracker.hidden()
  advance(2000)
  assert.deepEqual(warnings, [])
})

test('klik na dugme za osvezavanje: blur pa beforeunload pa hidden se ne racuna', () => {
  const { tracker, warnings, advance } = setup()
  tracker.blur()
  advance(50)
  tracker.unloading()
  tracker.hidden()
  advance(2000)
  assert.deepEqual(warnings, [])
})

test('izlazak iz celog ekrana uz alt+tab (fullscreen + blur + hidden) je jedno upozorenje', () => {
  const { tracker, warnings, advance } = setup()
  tracker.fullscreenExit()
  tracker.blur()
  tracker.hidden()
  advance(2000)
  assert.deepEqual(warnings, ['fullscreen'])
})

test('izlazak iz celog ekrana (Esc) bez napustanja stranice je upozorenje', () => {
  const { tracker, warnings, advance } = setup()
  tracker.fullscreenExit()
  advance(5000)
  tracker.fullscreenExit()
  assert.deepEqual(warnings, ['fullscreen', 'fullscreen'])
})

test('povratak dugmetom Nazad iz bfcache je upozorenje, a posle toga se opet broji', () => {
  const { tracker, warnings, advance } = setup()
  tracker.unloading()
  tracker.hidden()
  advance(5000)
  tracker.restoredFromCache()
  advance(5000)
  tracker.hidden()
  assert.deepEqual(warnings, ['left_page', 'tab'])
})

test('tri napustanja stranice daju tri upozorenja (komponenta tada predaje test)', () => {
  const { tracker, warnings, advance } = setup()
  for (let i = 0; i < 3; i++) {
    tracker.hidden()
    advance(2000)
    tracker.returned()
    advance(2000)
  }
  assert.equal(warnings.length, MAX_WARNINGS)
})

test('ucitavanje posle napustanja: osvezavanje se ne racuna, povratak se racuna', () => {
  assert.equal(shouldCountLeaveOnLoad(true, 'reload'), false)
  assert.equal(shouldCountLeaveOnLoad(true, 'navigate'), true)
  assert.equal(shouldCountLeaveOnLoad(true, 'back_forward'), true)
  assert.equal(shouldCountLeaveOnLoad(true, undefined), true)
  assert.equal(shouldCountLeaveOnLoad(false, 'navigate'), false)
  assert.equal(shouldCountLeaveOnLoad(undefined, 'navigate'), false)
})

test('poruka studentu navodi redni broj i ukupan broj upozorenja', () => {
  assert.equal(
    warningMessage('tab', 1),
    'Napustili ste stranicu testa (prelazak na drugi tab ili prozor). Upozorenje 1 od 3.'
  )
  assert.match(warningMessage('blur', 2), /Upozorenje 2 od 3\.$/)
  assert.match(warningMessage('fullscreen', 2), /^Izašli ste iz prikaza preko celog ekrana\./)
  assert.match(warningMessage('nepoznato', 1), /^Napustili ste stranicu testa\. Upozorenje 1 od 3\.$/)
})
