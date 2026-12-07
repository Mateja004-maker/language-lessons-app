// Stanje rezultata testa, isto na svim ekranima (Testovi, Rezultati testa,
// Moji rezultati, detalj rezultata, kraj rada na testu) i u Excel izvozu
// (backend, export_exam_results).
//
// - "Čeka ocenu": pokusaj ima upisane odgovore na otvorena pitanja koje nastavnik
//   jos nije ocenio (needs_grading), pa rezultat jos nije konacan;
// - "Položeno": bar PASS_RATIO (50%) poena;
// - "Nije položeno": ostalo (i test bez poena).
// Cista funkcija bez Vue-a, da bi mogla da se testira (tests/resultStatus.test.mjs).

export const PASS_RATIO = 0.5

export function resultStatus({ score, total, needsGrading } = {}) {
  if (needsGrading === true || Number(needsGrading) === 1) {
    return { key: 'pending', label: 'Čeka ocenu', cls: 'bg-warning text-dark', icon: 'fa-hourglass-half' }
  }
  const s = Number(score) || 0
  const t = Number(total) || 0
  if (t > 0 && s >= t * PASS_RATIO) {
    return { key: 'passed', label: 'Položeno', cls: 'bg-success', icon: 'fa-check' }
  }
  return { key: 'failed', label: 'Nije položeno', cls: 'bg-danger', icon: 'fa-xmark' }
}
