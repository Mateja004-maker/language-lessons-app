<script>
import PageHeader from '@/components/PageHeader.vue'
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { getExamResults, exportExamResults, getExamDetails, getExamQuestionStats } from '@/services/api'
import { formatDbDate } from '@/services/explanationHelpers'
import { resultStatus } from '@/services/resultStatus'
import { distributionBars } from '@/services/examAnswers'

export default {
  components: { PageHeader },
  setup() {
    const route = useRoute()
    const results = ref([])
    const loading = ref(true)
    const exporting = ref(false)
    const exam = ref(null)
    const stats = ref(null)
    const statsError = ref('')
    // greska pri ucitavanju ili izvozu (poruka na stranici, umesto alert())
    const pageError = ref('')

    // Analiza po pitanjima se ucitava odvojeno: ako ne uspe, tabela rezultata ostaje.
    const loadStats = async () => {
      try {
        const res = await getExamQuestionStats(route.params.id)
        stats.value = res.data
      } catch (err) {
        console.error(err)
        statsError.value = err.response?.data?.error || 'Učitavanje analize po pitanjima nije uspelo.'
      }
    }

    const loadResults = async () => {
      try {
        const examRes = await getExamDetails(route.params.id)
        exam.value = examRes.data

        const res = await getExamResults(route.params.id)
        results.value = res.data
      } catch (err) {
        console.error(err)
        pageError.value = 'Učitavanje rezultata nije uspelo.'
      } finally {
        loading.value = false
      }
    }

    // procenat tacnih: zelena od 70%, jantarna od 40%, inace crvena
    const pctClass = (pct) => (pct >= 70 ? 'bg-success' : pct >= 40 ? 'bg-warning text-dark' : 'bg-danger')

    // Položeno / Nije položeno / Čeka ocenu (zajednicko pravilo za sve ekrane)
    const statusOf = (r) => resultStatus({ score: r.score, total: r.total, needsGrading: r.needs_grading })

    // broj izbora uz tekst odgovora: 1 izbor, 2 izbora, 11 izbora, 21 izbor...
    const choiceLabel = (n) => `${n} ${n % 10 === 1 && n % 100 !== 11 ? 'izbor' : 'izbora'}`

    const handleExport = async () => {
      try {
        exporting.value = true
        const res = await exportExamResults(route.params.id)

        const url = window.URL.createObjectURL(new Blob([res.data]))
        const link = document.createElement('a')

        link.href = url
        link.setAttribute('download', `test_${route.params.id}_rezultati.xlsx`)
        document.body.appendChild(link)
        link.click()

        link.remove()
        window.URL.revokeObjectURL(url)
      } catch (err) {
        console.error(err)
        pageError.value = 'Izvoz rezultata nije uspeo.'
      } finally {
        exporting.value = false
      }
    }

    onMounted(() => {
      loadResults()
      loadStats()
    })

    return {
      pageError,
      results,
      loading,
      exporting,
      handleExport,
      exam,
      stats,
      statsError,
      pctClass,
      choiceLabel,
      distributionBars,
      statusOf,
      // dd.mm.yyyy. hh:mm, isto kao na stranici Testovi
      formatDbDate
    }
  }
}
</script>

<template>
  <div class="container py-4">
    <PageHeader :title="`Rezultati: ${exam?.title || 'Test'}`">
      <router-link
        v-if="stats && stats.questions.some((q) => q.question_type !== 'mc')"
        :to="`/exams/${$route.params.id}/ocenjivanje`"
        class="btn btn-outline-secondary"
      >
        <i class="fa-solid fa-pen-to-square me-2"></i>
        Oceni otvorena pitanja
        <span v-if="stats.pending_answers" class="badge bg-warning text-dark ms-1">{{ stats.pending_answers }}</span>
      </router-link>
      <button
        class="btn btn-primary"
        :disabled="exporting || loading"
        @click="handleExport"
      >
        <i class="fa-solid fa-file-excel me-2"></i>
        {{ exporting ? 'Izvoz u toku...' : 'Izvezi u Excel' }}
      </button>
    </PageHeader>

    <div v-if="pageError" class="alert alert-danger">{{ pageError }}</div>

    <div v-if="loading" class="card border-0 shadow-sm">
      <div class="card-body">
        <i class="fa-solid fa-spinner fa-spin me-2"></i>
        Učitavanje...
      </div>
    </div>

    <div v-else>
      <div v-if="results.length === 0" class="alert alert-info">
        <i class="fa-solid fa-circle-info me-2"></i>
        Još nema rezultata.
      </div>

      <div v-else class="table-container">
        <table class="table table-hover align-middle mb-0">
          <thead>
            <tr>
              <th><i class="fa-solid fa-user me-1"></i> Student</th>
              <th><i class="fa-solid fa-envelope me-1"></i> Email</th>
              <th><i class="fa-solid fa-star me-1"></i> Poeni</th>
              <th>Ukupno</th>
              <th><i class="fa-solid fa-triangle-exclamation me-1"></i> Upozorenja</th>
              <th><i class="fa-solid fa-calendar-days me-1"></i> Datum</th>
              <th>Status</th>
            </tr>
          </thead>

          <tbody>
            <tr v-for="r in results" :key="r.id">
              <td class="fw-semibold">{{ r.display_name }}</td>
              <td>{{ r.email }}</td>
              <td class="fw-semibold">{{ r.score }}</td>
              <td class="text-muted">{{ r.total }}</td>

              <td>
                <span
                  class="badge warning-badge"
                  :class="r.tab_warnings >= 3 ? 'bg-danger' : r.tab_warnings > 0 ? 'bg-warning text-dark' : 'bg-success'"
                >
                  {{ r.tab_warnings || 0 }}
                </span>
              </td>

              <td>{{ formatDbDate(r.submitted_at) }}</td>

              <td>
                <span class="badge status-badge" :class="statusOf(r).cls">
                  <i class="fa-solid me-1" :class="statusOf(r).icon"></i>
                  {{ statusOf(r).label }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Analiza po pitanjima: samo predati (COMPLETED) pokusaji -->
      <div class="table-toolbar mt-5">
        <h2 class="section-title mb-0">
          <i class="fa-solid fa-chart-column me-2"></i>
          Analiza po pitanjima
        </h2>
        <span v-if="stats && stats.attempts" class="text-muted small">
          Predatih pokušaja: {{ stats.attempts }}
        </span>
      </div>

      <div v-if="statsError" class="alert alert-danger">
        {{ statsError }}
      </div>

      <div v-else-if="!stats" class="card border-0 shadow-sm">
        <div class="card-body">
          <i class="fa-solid fa-spinner fa-spin me-2"></i>
          Učitavanje...
        </div>
      </div>

      <div v-else-if="!stats.attempts || !stats.questions.length" class="table-container">
        <div class="empty-state">
          <i class="fa-solid fa-chart-column fa-2x mb-3 d-block"></i>
          <h5>Još nema podataka za analizu</h5>
          <p class="mb-0">
            {{ stats.questions.length ? 'Analiza se prikazuje kada bar jedan student preda test.' : 'Test nema pitanja.' }}
          </p>
        </div>
      </div>

      <div v-else class="table-container">
        <div class="table-responsive">
          <table class="table align-middle mb-0">
            <thead>
              <tr>
                <th>#</th>
                <th>Pitanje</th>
                <th class="text-end">Odgovorilo</th>
                <th class="text-end">Tačno</th>
                <th>% tačnih</th>
                <th>Raspodela odgovora</th>
              </tr>
            </thead>

            <tbody>
              <tr v-for="(q, index) in stats.questions" :key="q.question_id">
                <td class="text-muted">{{ index + 1 }}</td>
                <td class="question-cell">{{ q.question_text }}</td>
                <td class="text-end">{{ q.answered }} / {{ q.attempts }}</td>
                <td class="text-end fw-semibold">{{ q.correct }}</td>
                <td>
                  <!-- otvoreno pitanje: procenat tek kad je sve ocenjeno -->
                  <span v-if="q.question_type !== 'mc' && q.pending" class="text-muted">—</span>
                  <span v-else class="badge" :class="pctClass(q.correct_pct)">
                    {{ q.correct_pct }}%
                  </span>
                </td>
                <td class="distribution-cell">
                  <div v-if="q.question_type !== 'mc'" class="small">
                    <span class="badge bg-light text-dark border me-1">
                      {{ q.question_type === 'programming' ? 'Programski zadatak' : 'Otvoreno pitanje' }}
                    </span>
                    Odgovorilo {{ q.answered }}, ocenjeno {{ q.graded }}
                    <span v-if="q.pending" class="badge bg-warning text-dark ms-1">čeka ocenu: {{ q.pending }}</span>
                    <!-- prosek i raspodela poena: samo ocenjeni odgovori -->
                    <template v-if="q.graded">
                      <div class="mt-2">
                        Prosek: <strong>{{ q.avg_points }}</strong> / {{ q.points }} poena
                        <span class="text-muted">(ocenjenih odgovora: {{ q.graded }})</span>
                      </div>
                      <div class="points-distribution mt-1" :aria-label="`Raspodela poena za pitanje ${index + 1}`">
                        <div v-for="b in distributionBars(q.points_distribution)" :key="b.points" class="points-row">
                          <span class="points-label">{{ b.points }} p.</span>
                          <div class="points-bar-track">
                            <div class="points-bar" :style="{ width: b.pct + '%' }"></div>
                          </div>
                          <span class="points-count">{{ b.count }}</span>
                        </div>
                      </div>
                    </template>
                  </div>
                  <div v-else-if="!q.answers.length" class="text-muted small">Pitanje nema ponuđene odgovore.</div>
                  <div
                    v-for="a in q.answers"
                    :key="a.answer_id"
                    class="distribution-row small"
                    :class="{ 'fw-semibold': a.is_correct }"
                  >
                    <i
                      class="fa-solid me-1"
                      :class="a.is_correct ? 'fa-check text-success' : q.most_common_wrong?.answer_id === a.answer_id ? 'fa-triangle-exclamation text-danger' : 'fa-minus text-muted'"
                      :title="a.is_correct ? 'Tačan odgovor' : q.most_common_wrong?.answer_id === a.answer_id ? 'Najčešći pogrešan odgovor' : ''"
                    ></i>
                    <span class="distribution-text">
                      {{ a.answer_text }}
                      <span class="badge bg-light text-dark border ms-1 distribution-count">{{ choiceLabel(a.chosen) }}</span>
                    </span>
                  </div>
                  <div v-if="q.most_common_wrong" class="small text-danger mt-1">
                    Najčešći pogrešan: {{ q.most_common_wrong.answer_text }} ({{ q.most_common_wrong.chosen }})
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

<style scoped>
.points-row {
  display: grid;
  grid-template-columns: 3rem 1fr 2rem;
  align-items: center;
  gap: 0.5rem;
  margin-bottom: 2px;
}

.points-label,
.points-count {
  font-variant-numeric: tabular-nums;
}

.points-count {
  text-align: right;
}

.points-bar-track {
  background: var(--bs-light);
  border: 1px solid var(--bs-border-color);
  border-radius: 3px;
  height: 0.75rem;
  overflow: hidden;
}

.points-bar {
  background: var(--bs-primary);
  height: 100%;
}

.question-cell {
  min-width: 220px;
  max-width: 380px;
  white-space: pre-line;
}

.distribution-cell {
  min-width: 240px;
}

.distribution-row {
  display: flex;
  align-items: baseline;
}

.distribution-text {
  overflow-wrap: anywhere;
}

.distribution-count {
  white-space: nowrap;
  font-weight: 600;
}
</style>