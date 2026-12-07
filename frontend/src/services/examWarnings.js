// Upozorenja dok student radi test (ExamTakeView). Cista logika bez Vue-a i
// bez DOM-a, da bi mogla da se testira (frontend/tests/examWarnings.test.mjs).
//
// Pravilo (nepromenjeno): posle MAX_WARNINGS upozorenja test se automatski
// predaje sa odgovorima koje je student do tada dao.
//
// Sta se racuna kao jedno napustanje stranice:
// - tab je sakriven (visibilitychange -> hidden): odmah;
// - prozor je izgubio fokus (blur), npr. prelazak u drugi program: posle
//   blurDelayMs, ako se fokus u medjuvremenu ne vrati i stranica se ne zatvara;
// - izlazak iz prikaza preko celog ekrana (ispitni rezim).
// Jedno napustanje se racuna jednom: dok student nije vratio fokus/tab, nova
// blur/hidden dogadjanja se ne broje, a dogadjaji u razmaku manjem od
// dedupeMs (npr. alt+tab koji istovremeno izbacuje iz celog ekrana) su jedno
// upozorenje.
//
// Osvezavanje stranice se ne racuna: beforeunload/pagehide stize pre
// visibilitychange koji pregledac salje pri zatvaranju stranice, a blur koji
// neposredno prethodi (klik na dugme za osvezavanje) jos ceka blurDelayMs i
// ponistava se. Pri sledecem ucitavanju shouldCountLeaveOnLoad razlikuje
// osvezavanje ('reload') od odlaska sa stranice i povratka ('navigate',
// 'back_forward'), koji se racuna kao napustanje.

export const MAX_WARNINGS = 3

export function createWarningTracker({
  onWarning,
  now = () => Date.now(),
  setTimer = (fn, ms) => setTimeout(fn, ms),
  clearTimer = (id) => clearTimeout(id),
  blurDelayMs = 400,
  dedupeMs = 1000
}) {
  let away = false
  let unloading = false
  let pendingBlur = null
  let lastWarningAt = -Infinity

  const cancelPendingBlur = () => {
    if (pendingBlur !== null) {
      clearTimer(pendingBlur)
      pendingBlur = null
    }
  }

  const register = (reason, { setsAway }) => {
    if (unloading) return false
    if (setsAway && away) return false
    if (setsAway) away = true
    if (now() - lastWarningAt < dedupeMs) return false
    lastWarningAt = now()
    onWarning(reason)
    return true
  }

  return {
    // document.visibilityState === 'hidden'
    hidden() {
      cancelPendingBlur()
      return register('tab', { setsAway: true })
    },
    // window blur: racuna se tek ako se fokus ne vrati za blurDelayMs
    blur() {
      if (unloading || away || pendingBlur !== null) return
      pendingBlur = setTimer(() => {
        pendingBlur = null
        register('blur', { setsAway: true })
      }, blurDelayMs)
    },
    // povratak: tab ponovo vidljiv ili prozor ponovo u fokusu
    returned() {
      cancelPendingBlur()
      away = false
    },
    // izlazak iz prikaza preko celog ekrana (samo u ispitnom rezimu)
    fullscreenExit() {
      return register('fullscreen', { setsAway: false })
    },
    // beforeunload / pagehide: stranica se zatvara ili osvezava
    unloading() {
      unloading = true
      cancelPendingBlur()
    },
    // pageshow iz bfcache (povratak dugmetom Nazad bez ponovnog ucitavanja):
    // stranica je bila napustena, pa se to racuna kao jedno upozorenje
    restoredFromCache() {
      unloading = false
      away = false
      return register('left_page', { setsAway: false })
    },
    isUnloading: () => unloading
  }
}

// Pri ucitavanju stranice: da li se prethodno napustanje stranice (zapamceno u
// localStorage pri beforeunload) racuna. Osvezavanje ('reload') se ne racuna;
// odlazak i povratak ('navigate', 'back_forward', nepoznato) se racuna.
export function shouldCountLeaveOnLoad(leftPage, navigationType) {
  return Boolean(leftPage) && navigationType !== 'reload'
}

// Tekst poruke studentu za dato upozorenje (count = redni broj upozorenja).
export function warningMessage(reason, count, max = MAX_WARNINGS) {
  const what = {
    tab: 'Napustili ste stranicu testa (prelazak na drugi tab ili prozor).',
    blur: 'Napustili ste stranicu testa (prozor testa nije bio u fokusu).',
    fullscreen: 'Izašli ste iz prikaza preko celog ekrana.',
    left_page: 'Napustili ste stranicu testa i vratili se na nju.'
  }[reason] || 'Napustili ste stranicu testa.'
  return `${what} Upozorenje ${count} od ${max}.`
}
