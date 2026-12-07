// Broj bodova sa pravilnim oblikom reci na srpskom (oznaka pitanja u testu):
// 1, 21, 31 bod; 2-4, 22-24 boda; 0, 5-20, 25-30 bodova; decimalan broj: boda (1,5 boda).
// Cista funkcija bez Vue-a (tests/points.test.mjs).

export function pointsWord(points) {
  const n = Number(points)
  if (!Number.isFinite(n)) return 'bodova'
  if (!Number.isInteger(n)) return 'boda'
  const abs = Math.abs(n)
  const lastTwo = abs % 100
  const last = abs % 10
  if (lastTwo >= 11 && lastTwo <= 14) return 'bodova'
  if (last === 1) return 'bod'
  if (last >= 2 && last <= 4) return 'boda'
  return 'bodova'
}

export function pointsLabel(points) {
  const n = Number(points)
  const shown = Number.isFinite(n) ? String(n).replace('.', ',') : String(points ?? '')
  return `${shown} ${pointsWord(points)}`
}
