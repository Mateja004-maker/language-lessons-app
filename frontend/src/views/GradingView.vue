<script setup>
// Rucno ocenjivanje upisanih odgovora na otvorena pitanja jednog testa.
// Ocena se moze promeniti ponovnim cuvanjem; backend ponovo racuna zbir
// poena pokusaja i da li jos ceka ocenu (PUT /api/attempt-answers/<id>/grade).
import PageHeader from '@/components/PageHeader.vue'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { getExamGrading, gradeAttemptAnswer } from '@/services/api'
import { formatDbDate } from '@/services/explanationHelpers'

const route = useRoute()
const examId = route.params.id

const data = ref(null)
const loading = ref(true)
const error = ref('')
const onlyPending = ref(true)

// stanje po odgovoru: { points, saving, error, saved }
const rows = reactive({})

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await getExamGrading(examId)
    data.value = res.data
    for (const q of res.data.questions) {
      for (const a of q.answers) {
        rows[a.attempt_answer_id] = {
          points: a.graded ? a.points_awarded : '',
          saving: false,
          error: '',
          saved: false
        }
      }
    }
  } catch (e) {
    error.value = e?.response?.data?.error || 'Učitavanje odgovora nije uspelo.'
  } finally {
    loading.value = false
  }
}

const pendingCount = computed(() =>
  (data.value?.questions || []).reduce((n, q) => n + q.answers.filter((a) => !a.graded).length, 0)
)

// upravo ocenjen odgovor ostaje vidljiv (sa oznakom Ocenjeno) do ponovnog ucitavanja
function visibleAnswers(q) {
  return onlyPending.value
    ? q.answers.filter((a) => !a.graded || rows[a.attempt_answer_id]?.saved)
    : q.answers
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
    await gradeAttemptAnswer(a.attempt_answer_id, points)
    a.graded = true
    a.points_awarded = points
    state.saved = true
  } catch (e) {
    state.error = e?.response?.data?.error || 'Čuvanje ocene nije uspelo.'
  } finally {
    state.saving = false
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

    <div v-if="loading" class="card border-0 shadow-sm">
      <div class="card-body">
        <i class="fa-solid fa-spinner fa-spin me-2"></i>
        Učitavanje...
      </div>
    </div>

    <div v-else-if="error" class="alert alert-danger">{{ error }}</div>

    <template v-else>
      <div class="table-toolbar">
        <h5 class="m-0">
          Čeka ocenu: <span class="badge bg-warning text-dark">{{ pendingCount }}</span>
        </h5>
        <div class="form-check form-switch m-0">
          <input id="only-pending" v-model="onlyPending" class="form-check-input" type="checkbox" role="switch" />
          <label class="form-check-label" for="only-pending">Samo neocenjeni odgovori</label>
        </div>
      </div>

      <div v-if="!data.questions.length" class="table-container">
        <div class="empty-state">
          <i class="fa-solid fa-pen-to-square fa-2x mb-3 d-block"></i>
          <h5>Test nema otvorena pitanja</h5>
          <p class="mb-0">Ručno se ocenjuju samo upisani odgovori na pitanja bez ponuđenih odgovora.</p>
        </div>
      </div>

      <div v-for="q in data.questions" :key="q.question_id" class="card shadow-sm mb-4">
        <div class="card-body">
          <div class="d-flex justify-content-between align-items-start gap-2 mb-3">
            <h2 class="section-title mb-0 pre-wrap">{{ q.question_text }}</h2>
            <span class="badge bg-dark flex-shrink-0">najviše {{ q.points }} poena</span>
          </div>

          <div v-if="!visibleAnswers(q).length" class="text-muted small">
            {{ q.answers.length ? 'Svi odgovori na ovo pitanje su ocenjeni.' : 'Još nema upisanih odgovora.' }}
          </div>

          <div v-else class="table-container">
            <div class="table-responsive">
              <table class="table align-middle mb-0">
                <thead>
                  <tr>
                    <th>Student</th>
                    <th>Odgovor</th>
                    <th>Poeni</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="a in visibleAnswers(q)" :key="a.attempt_answer_id">
                    <td class="student-cell">
                      <div class="fw-semibold">{{ a.student_name }}</div>
                      <div class="text-muted small">{{ a.student_email }}</div>
                      <div class="text-muted small">{{ formatDbDate(a.submitted_at) }}</div>
                    </td>
                    <td class="answer-cell pre-wrap">{{ a.answer_text }}</td>
                    <td class="points-cell">
                      <input
                        v-model="rows[a.attempt_answer_id].points"
                        type="number"
                        min="0"
                        :max="q.points"
                        step="1"
                        class="form-control form-control-sm"
                        :aria-label="`Poeni za odgovor studenta ${a.student_name}`"
                        @keyup.enter="save(q, a)"
                      />
                      <div v-if="rows[a.attempt_answer_id].error" class="small text-danger mt-1">
                        {{ rows[a.attempt_answer_id].error }}
                      </div>
                    </td>
                    <td class="text-end">
                      <button
                        class="btn btn-primary btn-sm"
                        :disabled="rows[a.attempt_answer_id].saving"
                        @click="save(q, a)"
                      >
                        <span v-if="rows[a.attempt_answer_id].saving" class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>
                        Sačuvaj
                      </button>
                      <div class="mt-1">
                        <span v-if="a.graded" class="badge bg-success">
                          <i class="fa-solid fa-check me-1"></i>
                          Ocenjeno: {{ a.points_awarded }}
                        </span>
                        <span v-else class="badge bg-warning text-dark">Čeka ocenu</span>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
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

.student-cell {
  min-width: 160px;
}

.answer-cell {
  min-width: 260px;
  max-width: 520px;
}

.points-cell {
  width: 110px;
}
</style>
