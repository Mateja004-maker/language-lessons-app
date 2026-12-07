<script setup>
import PageHeader from '@/components/PageHeader.vue'
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { getExplanationArtifacts, getSubjects } from '@/services/api'
import { formatDbDate } from '@/services/explanationHelpers'

const router = useRouter()

const STATUSES = [
  { value: 'predlog', label: 'Na čekanju' },
  { value: 'prihvaceno', label: 'Prihvaćeno' },
  { value: 'prihvaceno_izmena', label: 'Prihvaćeno uz izmenu' },
  { value: 'odbaceno', label: 'Odbačeno' }
]

const status = ref('predlog')
const artifacts = ref([])
const loading = ref(false)
const error = ref('')

// Filter po predmetu samo na frontendu: lista vec vraca subject_id, a nazivi su iz
// /api/subjects (ADMIN svi, nastavnik samo svoji). Ruta liste (slepi pregled) se ne menja.
const subjects = ref([])
const selectedSubject = ref('')

async function loadSubjects() {
  try {
    const { data } = await getSubjects()
    subjects.value = data
  } catch (e) {
    subjects.value = []
  }
}

const filteredArtifacts = computed(() =>
  selectedSubject.value
    ? artifacts.value.filter((a) => Number(a.subject_id) === Number(selectedSubject.value))
    : artifacts.value
)

function modeLabel(artifact) {
  return artifact.mode === 'mode_b' ? 'Režim B' : 'Režim A'
}

function accuracyBadge(artifact) {
  if (artifact.accuracy_check_passed === 1) return { cls: 'bg-success', text: 'Provera tačnosti: prošla' }
  if (artifact.accuracy_check_passed === 0) return { cls: 'bg-danger', text: 'Provera tačnosti: nije prošla' }
  return { cls: 'bg-warning text-dark', text: 'Provera tačnosti: nije izvršena' }
}

function openArtifact(artifact) {
  router.push(`/ai/objasnjenja/${artifact.id}`)
}

async function loadArtifacts() {
  error.value = ''
  loading.value = true
  try {
    const { data } = await getExplanationArtifacts(status.value)
    artifacts.value = data
  } catch (e) {
    error.value = e?.response?.data?.error || 'Ne mogu da učitam AI objašnjenja.'
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  loadArtifacts()
  loadSubjects()
})
</script>

<template>
  <div class="container py-4">
    <PageHeader title="AI objašnjenja" />

    <div class="btn-group flex-wrap mb-4" role="group">
      <template v-for="s in STATUSES" :key="s.value">
        <input
          type="radio"
          class="btn-check"
          :id="`exp-status-${s.value}`"
          :value="s.value"
          v-model="status"
          @change="loadArtifacts"
        />
        <label class="btn btn-outline-secondary" :for="`exp-status-${s.value}`">{{ s.label }}</label>
      </template>
    </div>

    <div v-if="error" class="alert alert-danger">{{ error }}</div>

    <div v-if="loading" class="d-flex align-items-center gap-2 text-muted">
      <span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span>
      Učitavanje...
    </div>

    <div v-else-if="!artifacts.length" class="empty-state text-muted text-center py-5">
      <i class="fa-solid fa-inbox fa-2x mb-3 d-block"></i>
      Nema objašnjenja u ovom statusu.
    </div>

    <div v-else>
      <!-- filter neposredno iznad liste -->
      <div class="table-toolbar">
        <h5 class="m-0">{{ STATUSES.find((s) => s.value === status)?.label }}</h5>
        <div class="d-flex flex-wrap align-items-center gap-2">
          <select v-model="selectedSubject" class="form-select" aria-label="Predmet">
            <option value="">Svi predmeti</option>
            <option v-for="s in subjects" :key="s.id" :value="s.id">{{ s.name }}</option>
          </select>
        </div>
      </div>

      <div v-if="!filteredArtifacts.length" class="text-muted">Nema objašnjenja za izabrani predmet.</div>

      <div
        v-for="artifact in filteredArtifacts"
        :key="artifact.id"
        class="card shadow-sm mb-3 artifact-card"
        @click="openArtifact(artifact)"
      >
        <div class="card-body">
          <div class="d-flex justify-content-between align-items-start">
            <div>
              <i class="fa-solid fa-lightbulb me-2 text-muted"></i>
              {{ artifact.question_text || `Pitanje #${artifact.source_question_id}` }}
            </div>
          </div>

          <div class="d-flex flex-wrap align-items-center gap-2 mt-2">
            <span class="badge bg-info text-dark">{{ modeLabel(artifact) }}</span>
            <span
              v-if="artifact.mode === 'mode_b'"
              class="badge"
              :class="accuracyBadge(artifact).cls"
            >
              {{ accuracyBadge(artifact).text }}
            </span>
            <!-- Slepo ocenjivanje: vreme generisanja se ne prikazuje dok je predlog u statusu 'predlog' -->
            <span v-if="artifact.status !== 'predlog' && artifact.created_at" class="text-muted small">{{ formatDbDate(artifact.created_at) }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.artifact-card {
  cursor: pointer;
  transition: box-shadow 0.15s ease, transform 0.15s ease;
}

.artifact-card:hover {
  box-shadow: 0 0.5rem 1rem rgba(0, 0, 0, 0.1) !important;
  transform: translateY(-1px);
}
</style>
