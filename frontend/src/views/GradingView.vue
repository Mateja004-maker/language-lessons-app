<script setup>
// Rucno ocenjivanje upisanih odgovora na otvorena pitanja i programske zadatke jednog testa.
// Odgovor studenta stoji pored referentnog odgovora i objasnjenja nastavnika (pomoc pri
// ocenjivanju). Uz poene ide neobavezan komentar koji student vidi u detalju rezultata.
// Ocena se moze promeniti ponovnim cuvanjem; backend belezi ko je i kada ocenio i ponovo
// racuna zbir poena pokusaja (PUT /api/attempt-answers/<id>/grade).
// Programski zadatak u Python-u nastavnik moze da pokrene nad test primerima; rezultat je
// samo pomoc, poene i dalje upisuje nastavnik.
import PageHeader from '@/components/PageHeader.vue'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getExamGrading, gradeAttemptAnswer, runAttemptAnswerTests } from '@/services/api'
import { formatDbDate } from '@/services/explanationHelpers'
import { languageLabel } from '@/services/examAnswers'

const ANONYMOUS_KEY = 'grading_hide_student_names'

const route = useRoute()
const examId = route.params.id

const data = ref(null)
const loading = ref(true)
const error = ref('')
const onlyPending = ref(true)
const anonymous = ref(localStorage.getItem(ANONYMOUS_KEY) === '1')

// stanje po odgovoru: { points, comment, saving, error, saved, running, run, runError }
const rows = reactive({})

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await getExamGrading(examId, { anonymous: anonymous.value })
    data.value = res.data
    for (const q of res.data.questions) {
      for (const a of q.answers) {
        const previous = rows[a.attempt_answer_id]
        rows[a.attempt_answer_id] = {
          points: a.graded ? a.points_awarded : '',
          comment: a.grader_comment || '',
          saving: false,
          error: '',
          saved: previous?.saved || false,
          running: false,
          run: previous?.run || null,
          runError: ''
        }
      }
    }
  } catch (e) {
    error.value = e?.response?.data?.error || 'Učitavanje odgovora nije uspelo.'
  } finally {
    loading.value = false
  }
}

watch(anonymous, (value) => {
  localStorage.setItem(ANONYMOUS_KEY, value ? '1' : '0')
  load()
})

const pendingCount = computed(() =>
  (data.value?.questions || []).reduce((n, q) => n + q.answers.filter((a) => !a.graded).length, 0)
)

// upravo ocenjen odgovor ostaje vidljiv (sa oznakom Ocenjeno) do ponovnog ucitavanja
function visibleAnswers(q) {
  return onlyPending.value
    ? q.answers.filter((a) => !a.graded || rows[a.attempt_answer_id]?.saved)
    : q.answers
}

function studentTitle(a) {
  return anonymous.value ? a.student_label : a.student_name
}

async function save(q, a) {
  const state = rows[a.attempt_answer_id]
  state.error = ''
  state.saved = false
  const points = Number(state.points)
  if (state.points === '' || !Number.isInteger(points) || points < 0 || points > q.points) {
    state.error = `Unesi ceo broj od 0 do ${q.points}.`
    return
  }
  state.saving = true
  try {
    const res = await gradeAttemptAnswer(a.attempt_answer_id, points, state.comment.trim() || null)
    a.graded = true
    a.points_awarded = points
    a.grader_comment = res.data.comment
    a.graded_at = res.data.graded_at
    a.graded_by_name = res.data.graded_by_name
    state.comment = res.data.comment || ''
    state.saved = true
  } catch (e) {
    state.error = e?.response?.data?.error || 'Čuvanje ocene nije uspelo.'
  } finally {
    state.saving = false
  }
}

async function runTests(a) {
  const state = rows[a.attempt_answer_id]
  state.runError = ''
  state.running = true
  try {
    const res = await runAttemptAnswerTests(a.attempt_answer_id)
    state.run = res.data
  } catch (e) {
    state.runError = e?.response?.data?.error || 'Pokretanje test primera nije uspelo.'
  } finally {
    state.running = false
  }
}

onMounted(load)
</script>

<template>
  <div class="container py-4">
    <PageHeader :title="`Ocenjivanje: ${data?.title || 'Test'}`">
      <router-link :to="`/exams/${examId}/results`" class="btn btn-outline-secondary">
        <i class="fa-solid fa-arrow-left me-2"></i>
        Rezultati testa
      </router-link>
    </PageHeader>

    <div v-if="loading && !data" class="card border-0 shadow-sm">
      <div class="card-body">
        <i class="fa-solid fa-spinner fa-spin me-2"></i>
        Učitavanje...
      </div>
    </div>

    <div v-else-if="error" class="alert alert-danger">{{ error }}</div>

    <template v-else-if="data">
      <div class="table-toolbar flex-wrap gap-3">
        <h5 class="m-0">
          Čeka ocenu: <span class="badge bg-warning text-dark">{{ pendingCount }}</span>
        </h5>
        <div class="d-flex flex-wrap gap-4">
          <div class="form-check form-switch m-0">
            <input id="only-pending" v-model="onlyPending" class="form-check-input" type="checkbox" role="switch" />
            <label class="form-check-label" for="only-pending">Samo neocenjeni odgovori</label>
          </div>
          <div class="form-check form-switch m-0">
            <input
              id="hide-names"
              v-model="anonymous"
              class="form-check-input"
              type="checkbox"
              role="switch"
              :disabled="loading"
            />
            <label class="form-check-label" for="hide-names">Sakrij imena studenata</label>
          </div>
        </div>
      </div>

      <div v-if="!data.questions.length" class="table-container">
        <div class="empty-state">
          <i class="fa-solid fa-pen-to-square fa-2x mb-3 d-block"></i>
          <h5>Test nema pitanja za ručno ocenjivanje</h5>
          <p class="mb-0">Ručno se ocenjuju upisani odgovori na otvorena pitanja i programske zadatke.</p>
        </div>
      </div>

      <div v-for="q in data.questions" :key="q.question_id" class="card shadow-sm mb-4">
        <div class="card-body">
          <div class="d-flex justify-content-between align-items-start gap-2 mb-3">
            <h2 class="section-title mb-0 pre-wrap">{{ q.question_text }}</h2>
            <div class="d-flex flex-column align-items-end gap-1 flex-shrink-0">
              <span class="badge bg-dark">najviše {{ q.points }} poena</span>
              <span class="badge bg-light text-dark border">
                {{ q.question_type === 'programming' ? 'Programski zadatak' : 'Otvoreno pitanje' }}
              </span>
            </div>
          </div>

          <div class="row g-4">
            <!-- odgovori studenata -->
            <div class="col-12 col-lg-7">
              <div v-if="!visibleAnswers(q).length" class="text-muted small">
                {{ q.answers.length ? 'Svi odgovori na ovo pitanje su ocenjeni.' : 'Još nema upisanih odgovora.' }}
              </div>

              <div
                v-for="a in visibleAnswers(q)"
                :key="a.attempt_answer_id"
                class="answer-card border rounded p-3 mb-3"
              >
                <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
                  <div>
                    <div class="fw-semibold">{{ studentTitle(a) }}</div>
                    <div v-if="!anonymous" class="text-muted small">{{ a.student_email }}</div>
                    <div class="text-muted small">Predato: {{ formatDbDate(a.submitted_at) }}</div>
                  </div>
                  <span v-if="a.graded" class="badge bg-success">
                    <i class="fa-solid fa-check me-1"></i>
                    Ocenjeno: {{ a.points_awarded }}
                  </span>
                  <span v-else class="badge bg-warning text-dark">Čeka ocenu</span>
                </div>

                <div v-if="q.question_type === 'programming'" class="small text-muted mb-1">
                  Jezik: {{ languageLabel(a.answer_language) || 'nije naveden' }}
                </div>
                <pre v-if="q.question_type === 'programming'" class="code-block mb-2">{{ a.answer_text }}</pre>
                <div v-else class="answer-text pre-wrap mb-2">{{ a.answer_text }}</div>

                <!-- programski zadatak: pokretanje test primera kao pomoc -->
                <div v-if="q.question_type === 'programming'" class="mb-3">
                  <button
                    v-if="a.runnable"
                    class="btn btn-outline-primary btn-sm"
                    :disabled="rows[a.attempt_answer_id].running"
                    @click="runTests(a)"
                  >
                    <span v-if="rows[a.attempt_answer_id].running" class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>
                    <i v-else class="fa-solid fa-play me-1"></i>
                    Pokreni test primere
                  </button>
                  <div v-else class="small text-muted">
                    <i class="fa-solid fa-circle-info me-1"></i>
                    Test primeri se automatski pokreću samo za kod u Python-u.
                  </div>
                  <div v-if="rows[a.attempt_answer_id].runError" class="small text-danger mt-1">
                    {{ rows[a.attempt_answer_id].runError }}
                  </div>
                  <div v-if="rows[a.attempt_answer_id].run" class="mt-2">
                    <div class="small mb-1">
                      Prošlo
                      <span
                        class="badge"
                        :class="rows[a.attempt_answer_id].run.all_passed ? 'bg-success' : 'bg-danger'"
                      >
                        {{ rows[a.attempt_answer_id].run.passed }} / {{ rows[a.attempt_answer_id].run.total }}
                      </span>
                      test primera (samo pomoć, poene upisuješ ti)
                    </div>
                    <div class="table-responsive">
                      <table class="table table-sm small mb-0 run-table">
                        <thead>
                          <tr>
                            <th>#</th>
                            <th>Ulaz</th>
                            <th>Očekivano</th>
                            <th>Dobijeno</th>
                            <th></th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr v-for="(t, i) in rows[a.attempt_answer_id].run.results" :key="i">
                            <td>{{ i + 1 }}</td>
                            <td><pre class="mb-0">{{ t.input_data }}</pre></td>
                            <td><pre class="mb-0">{{ t.expected_output }}</pre></td>
                            <td>
                              <pre class="mb-0">{{ t.actual_output ?? '' }}</pre>
                              <div v-if="t.error && !t.passed" class="text-danger">{{ t.error }}</div>
                            </td>
                            <td>
                              <i v-if="t.passed" class="fa-solid fa-check text-success" aria-label="prošao"></i>
                              <i v-else class="fa-solid fa-xmark text-danger" aria-label="nije prošao"></i>
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>

                <div class="row g-2 align-items-start">
                  <div class="col-12 col-sm-3">
                    <label class="form-label small mb-1" :for="`points-${a.attempt_answer_id}`">Poeni (0–{{ q.points }})</label>
                    <input
                      :id="`points-${a.attempt_answer_id}`"
                      v-model="rows[a.attempt_answer_id].points"
                      type="number"
                      min="0"
                      :max="q.points"
                      step="1"
                      class="form-control form-control-sm"
                      @keyup.enter="save(q, a)"
                    />
                  </div>
                  <div class="col-12 col-sm-9">
                    <label class="form-label small mb-1" :for="`comment-${a.attempt_answer_id}`">
                      Komentar za studenta (neobavezno)
                    </label>
                    <textarea
                      :id="`comment-${a.attempt_answer_id}`"
                      v-model="rows[a.attempt_answer_id].comment"
                      class="form-control form-control-sm"
                      rows="2"
                      maxlength="2000"
                    ></textarea>
                  </div>
                </div>
                <div v-if="rows[a.attempt_answer_id].error" class="small text-danger mt-1">
                  {{ rows[a.attempt_answer_id].error }}
                </div>
                <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mt-2">
                  <div class="small text-muted">
                    <template v-if="a.graded && a.graded_at">
                      Ocenio: {{ a.graded_by_name || 'nepoznato' }}, {{ formatDbDate(a.graded_at) }}
                    </template>
                  </div>
                  <button
                    class="btn btn-primary btn-sm"
                    :disabled="rows[a.attempt_answer_id].saving"
                    @click="save(q, a)"
                  >
                    <span v-if="rows[a.attempt_answer_id].saving" class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>
                    {{ a.graded ? 'Sačuvaj izmenu' : 'Sačuvaj ocenu' }}
                  </button>
                </div>
              </div>
            </div>

            <!-- pomoc pri ocenjivanju: referentni odgovor i objasnjenje nastavnika -->
            <div class="col-12 col-lg-5">
              <div class="reference-panel border rounded p-3">
                <h3 class="h6">
                  {{ q.question_type === 'programming' ? 'Referentno rešenje' : 'Referentni odgovor' }}
                </h3>
                <pre v-if="q.reference_solution && q.question_type === 'programming'" class="code-block mb-3">{{ q.reference_solution }}</pre>
                <div v-else-if="q.reference_solution" class="pre-wrap mb-3">{{ q.reference_solution }}</div>
                <p v-else class="text-muted small mb-3">Pitanje nema referentni odgovor.</p>

                <h3 class="h6">Objašnjenje nastavnika</h3>
                <div v-if="q.teacher_explanation" class="pre-wrap">{{ q.teacher_explanation }}</div>
                <p v-else class="text-muted small mb-0">Pitanje nema objašnjenje nastavnika.</p>
              </div>
            </div>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.pre-wrap {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.code-block {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.85rem;
  background: var(--bs-light);
  border: 1px solid var(--bs-border-color);
  border-radius: 0.375rem;
  padding: 0.75rem;
  max-height: 420px;
  overflow: auto;
  white-space: pre;
}

.run-table pre {
  font-size: 0.8rem;
  white-space: pre-wrap;
  max-width: 220px;
}

@media (min-width: 992px) {
  .reference-panel {
    position: sticky;
    top: 1rem;
  }
}
</style>
