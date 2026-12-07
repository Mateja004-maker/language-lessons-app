<script>
import PageHeader from '@/components/PageHeader.vue'
import { ref, onMounted } from 'vue'
import { getMyResults } from '@/services/api'
import { resultStatus } from '@/services/resultStatus'
import AppIllustration from '@/components/AppIllustration.vue'

export default {
  components: { PageHeader, AppIllustration },
  setup() {
    const results = ref([])
    const loading = ref(true)
    const pageError = ref('')

    const loadResults = async () => {
      try {
        const res = await getMyResults()
        results.value = res.data
      } catch (err) {
        console.error(err)
        pageError.value = 'Učitavanje rezultata nije uspelo.'
      } finally {
        loading.value = false
      }
    }

    onMounted(loadResults)

    // Položeno / Nije položeno / Čeka ocenu (zajednicko pravilo za sve ekrane)
    const statusOf = (r) => resultStatus({ score: r.score, total: r.total, needsGrading: r.needs_grading })

    return { results, loading, statusOf, pageError }
  }
}
</script>

<template>
  <div class="container py-4">
    <PageHeader title="Moji rezultati" />

    <div v-if="pageError" class="alert alert-danger">{{ pageError }}</div>

    <div v-if="loading">Učitavanje...</div>

    <div v-else>
      <div v-if="results.length === 0" class="section-card empty-state">
        <AppIllustration kind="chart" class="mb-2" />
        <div>Još nemaš rezultata.</div>
      </div>

      <div v-else class="table-container">
      <table class="table table-hover align-middle mb-0">
        <thead>
          <tr>
            <th>Test</th>
            <th>Poeni</th>
            <th>Ukupno</th>
            <th>Status</th>
            <th>Datum</th>
            <th></th>
          </tr>
        </thead>

        <tbody>
          <tr v-for="r in results" :key="r.id">
            <td>{{ r.title }}</td>
            <td class="fw-semibold">{{ r.score }}</td>
            <td class="text-muted">{{ r.total }}</td>

            <td>
              <span class="badge status-badge" :class="statusOf(r).cls">
                <i class="fa-solid me-1" :class="statusOf(r).icon"></i>
                {{ statusOf(r).label }}
              </span>
            </td>

            <td>{{ new Date(r.submitted_at).toLocaleString() }}</td>

            <td class="text-end">
              <router-link :to="`/my-results/${r.id}`" class="btn btn-outline-secondary btn-sm">
                Detalji
              </router-link>
            </td>
          </tr>
        </tbody>
      </table>
      </div>
    </div>
  </div>
</template>

<style scoped>
</style>