<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  getSubjects,
  getAreas,
  addArea,
  getBankQuestions,
  addBankQuestion,
  addQuestionAnswer,
  getQuestionAnswers,
  updateQuestion,
  deleteQuestion,
  setTeacherExplanation,
  getQuestionProgramming,
  saveQuestionProgramming,
  generateSimilarQuestion,
  generateExplanation,
  getEvaluationBatches,
  MISTRAL_ENABLED
} from '@/services/api'

const route = useRoute()
const router = useRouter()
const subjectId = computed(() => Number(route.params.subjectId))

const subjectName = ref('')
const areas = ref([])
const loading = ref(false)
const error = ref('')

const showAddArea = ref(false)
const newAreaName = ref('')
const addAreaError = ref('')
const addingArea = ref(false)

const expandedAreaId = ref(null)
const questionsByArea = reactive({})
const questionsLoading = reactive({})
const questionsError = reactive({})

const showQuestionModal = ref(false)
const modalAreaId = ref(null)
const newQuestionText = ref('')
const newQuestionPoints = ref(1)
const newTeacherExplanation = ref('')
const questionModalError = ref('')
const savingQuestion = ref(false)

const questionType = ref('open')
const mcAnswers = ref([{ text: '' }, { text: '' }])
const correctIndex = ref(0)

const showEditModal = ref(false)
const editQuestionId = ref(null)
const editAreaId = ref(null)
const editQuestionText = ref('')
const editQuestionPoints = ref(1)
const editTeacherExplanation = ref('')
// vrednosti pri otvaranju: cuva se samo ono sto je promenjeno (objasnjenje nastavnika
// sme i kod pitanja iz eksperimenta, a tekst/poeni tada vracaju 409)
const editOriginal = reactive({ text: '', points: 1, explanation: '' })
const editModalError = ref('')
const savingEdit = ref(false)
const editExistingAnswers = ref([])
const editAnswersLoading = ref(false)

const showGenerateModal = ref(false)
const generateQuestion = ref(null)
const generateProvider = ref('groq')
const generateError = ref('')
const generating = ref(false)
const generateBatchId = ref(null)

const showExplainModal = ref(false)
const explainQuestion = ref(null)
const explainMode = ref('mode_a')
const explainProvider = ref('groq')
const explainError = ref('')
const explaining = ref(false)
const explainResult = ref(null)
const explainBatchId = ref(null)

// Evaluacione serije (oznaka eksperimenta). Ruta ih vraca od najnovije, pa je
// podrazumevano izabrana poslednje napravljena; null = bez serije (razvojna proba).
const evaluationBatches = ref([])
const batchesLoading = ref(false)

async function loadEvaluationBatches() {
  batchesLoading.value = true
  try {
    const { data } = await getEvaluationBatches()
    evaluationBatches.value = data || []
  } catch {
    evaluationBatches.value = []
  } finally {
    batchesLoading.value = false
  }
  return evaluationBatches.value.length ? evaluationBatches.value[0].id : null
}

async function loadSubjectName() {
  try {
    const { data } = await getSubjects()
    const found = data.find((s) => s.id === subjectId.value)
    subjectName.value = found ? found.name : ''
  } catch (e) {
    subjectName.value = ''
  }
}

async function loadAreas() {
  error.value = ''
  loading.value = true
  try {
    const { data } = await getAreas(subjectId.value)
    areas.value = data
  } catch (e) {
    error.value = e?.response?.data?.error || 'Ne mogu da učitam oblasti.'
  } finally {
    loading.value = false
  }
}

function toggleAddArea() {
  showAddArea.value = !showAddArea.value
  addAreaError.value = ''
  newAreaName.value = ''
}

async function submitNewArea() {
  addAreaError.value = ''
  if (!newAreaName.value.trim()) {
    addAreaError.value = 'Naziv oblasti je obavezan.'
    return
  }

  addingArea.value = true
  try {
    await addArea(subjectId.value, { name: newAreaName.value.trim() })
    newAreaName.value = ''
    showAddArea.value = false
    await loadAreas()
  } catch (e) {
    addAreaError.value = e?.response?.data?.error || 'Ne mogu da dodam oblast.'
  } finally {
    addingArea.value = false
  }
}

async function loadQuestionsForArea(areaId) {
  questionsError[areaId] = ''
  questionsLoading[areaId] = true
  try {
    const { data } = await getBankQuestions(subjectId.value, areaId)
    questionsByArea[areaId] = data
  } catch (e) {
    questionsError[areaId] = e?.response?.data?.error || 'Ne mogu da učitam pitanja.'
  } finally {
    questionsLoading[areaId] = false
  }
}

async function toggleArea(area) {
  if (expandedAreaId.value === area.id) {
    expandedAreaId.value = null
    return
  }

  expandedAreaId.value = area.id
  if (!questionsByArea[area.id]) {
    await loadQuestionsForArea(area.id)
  }
}

function questionTypeLabel(question) {
  if (question.answer_count > 0) return `MC (${question.answer_count} odgovora)`
  if (question.test_case_count > 0) return `Programski zadatak (${question.test_case_count} primera)`
  if (question.has_reference_solution) return 'Otvoreno + referentni odgovor'
  return 'Otvoreno pitanje'
}

// ---- Programski zadatak / referentni odgovor (samo pitanja bez ponudjenih odgovora) ----
// Sa primerima: referentno resenje je Python program koji mora da prodje sve primere.
// Bez primera: referentni odgovor (tekst ili kod) koji se ne izvrsava.
const prog = reactive({
  enabled: false,
  loading: false,
  locked: false,
  reference: '',
  cases: [],
  original: '',
  checking: false,
  check: null,
  error: ''
})

function programmingPayload() {
  const cases = prog.cases
    .filter((c) => c.input.trim() || c.expected.trim())
    .map((c) => ({ input_data: c.input, expected_output: c.expected }))
  return { reference_solution: prog.reference, test_cases: cases.length ? cases : null }
}

const programmingDirty = computed(() => prog.enabled && JSON.stringify(programmingPayload()) !== prog.original)

function resetProgramming() {
  Object.assign(prog, {
    enabled: false, loading: false, locked: false, reference: '', cases: [],
    original: '', checking: false, check: null, error: ''
  })
}

async function loadProgramming(questionId) {
  prog.enabled = true
  prog.loading = true
  try {
    const { data } = await getQuestionProgramming(questionId)
    prog.locked = data.locked
    prog.reference = data.reference_solution || ''
    prog.cases = data.test_cases.map((c) => ({ input: c.input_data, expected: c.expected_output }))
    prog.original = JSON.stringify(programmingPayload())
  } catch (e) {
    prog.enabled = false
    prog.error = e?.response?.data?.error || 'Ne mogu da učitam programski deo pitanja.'
  } finally {
    prog.loading = false
  }
}

function addCaseRow() {
  prog.cases.push({ input: '', expected: '' })
  prog.check = null
}

function removeCaseRow(index) {
  prog.cases.splice(index, 1)
  prog.check = null
}

function caseResultText(r) {
  if (r.passed) return `Primer ${r.order_no + 1}: prošao`
  const got = r.actual_output === null || r.actual_output === undefined ? 'nema izlaza' : `"${r.actual_output}"`
  return `Primer ${r.order_no + 1}: očekivano "${r.expected_output}", dobijeno ${got}` + (r.error ? ` (${r.error})` : '')
}

async function checkSolution() {
  prog.error = ''
  prog.check = null
  const payload = programmingPayload()
  if (!payload.test_cases) {
    prog.error = 'Dodaj bar jedan primer (ulaz i očekivani izlaz) da bi rešenje moglo da se proveri.'
    return
  }
  prog.checking = true
  try {
    const { data } = await saveQuestionProgramming(editQuestionId.value, { ...payload, dry_run: true })
    prog.check = data
  } catch (e) {
    prog.error = e?.response?.data?.error || 'Provera rešenja nije uspela.'
  } finally {
    prog.checking = false
  }
}

function openQuestionModal(area) {
  modalAreaId.value = area.id
  newQuestionText.value = ''
  newQuestionPoints.value = 1
  newTeacherExplanation.value = ''
  questionModalError.value = ''
  questionType.value = 'open'
  mcAnswers.value = [{ text: '' }, { text: '' }]
  correctIndex.value = 0
  showQuestionModal.value = true
}

function closeQuestionModal() {
  showQuestionModal.value = false
}

function addAnswerRow() {
  mcAnswers.value.push({ text: '' })
}

function removeAnswerRow(index) {
  if (mcAnswers.value.length <= 2) return
  mcAnswers.value.splice(index, 1)
  if (correctIndex.value >= mcAnswers.value.length) {
    correctIndex.value = 0
  }
}

async function submitNewQuestion() {
  questionModalError.value = ''

  if (!newQuestionText.value.trim()) {
    questionModalError.value = 'Tekst pitanja je obavezan.'
    return
  }

  let answersToSave = []
  if (questionType.value === 'mc') {
    answersToSave = mcAnswers.value
      .map((a, idx) => ({ text: a.text.trim(), isCorrect: idx === correctIndex.value }))
      .filter((a) => a.text)

    if (answersToSave.length < 2) {
      questionModalError.value = 'MC pitanje mora imati bar 2 popunjena odgovora.'
      return
    }
    if (!answersToSave.some((a) => a.isCorrect)) {
      questionModalError.value = 'Izaberi tačan odgovor (ne sme biti prazan red).'
      return
    }
  }

  savingQuestion.value = true
  try {
    const { data } = await addBankQuestion(subjectId.value, {
      question_text: newQuestionText.value.trim(),
      points: newQuestionPoints.value,
      area_id: modalAreaId.value
    })

    if (questionType.value === 'mc') {
      for (const a of answersToSave) {
        await addQuestionAnswer(data.question_id, {
          answer_text: a.text,
          is_correct: a.isCorrect ? 1 : 0
        })
      }
    }

    if (newTeacherExplanation.value.trim()) {
      await setTeacherExplanation(data.question_id, newTeacherExplanation.value.trim())
    }

    showQuestionModal.value = false
    await loadQuestionsForArea(modalAreaId.value)
  } catch (e) {
    questionModalError.value = e?.response?.data?.error || 'Ne mogu da sačuvam pitanje.'
  } finally {
    savingQuestion.value = false
  }
}

async function openEditModal(area, question) {
  editQuestionId.value = question.id
  editAreaId.value = area.id
  editQuestionText.value = question.question_text
  editQuestionPoints.value = question.points
  editTeacherExplanation.value = question.teacher_explanation || ''
  Object.assign(editOriginal, {
    text: question.question_text,
    points: question.points,
    explanation: question.teacher_explanation || ''
  })
  editModalError.value = ''
  editExistingAnswers.value = []
  resetProgramming()
  showEditModal.value = true

  if (question.answer_count === 0) {
    await loadProgramming(question.id)
  }

  if (question.answer_count > 0) {
    editAnswersLoading.value = true
    try {
      const { data } = await getQuestionAnswers(question.id)
      editExistingAnswers.value = data
    } catch (e) {
      editModalError.value = e?.response?.data?.error || 'Ne mogu da učitam odgovore.'
    } finally {
      editAnswersLoading.value = false
    }
  }
}

function closeEditModal() {
  showEditModal.value = false
}

async function submitEditQuestion() {
  editModalError.value = ''

  if (!editQuestionText.value.trim()) {
    editModalError.value = 'Tekst pitanja je obavezan.'
    return
  }

  savingEdit.value = true
  try {
    // Prvo programski deo: ako resenje ne prodje primere, nista se ne cuva.
    if (programmingDirty.value) {
      prog.check = null
      try {
        const { data } = await saveQuestionProgramming(editQuestionId.value, programmingPayload())
        prog.check = data.results?.length ? data : null
        prog.original = JSON.stringify(programmingPayload())
      } catch (e) {
        if (e?.response?.data?.results) prog.check = e.response.data
        throw e
      }
    }

    // Objasnjenje nastavnika ne ulazi u eksperiment, pa se cuva i za zakljucana pitanja.
    if (editTeacherExplanation.value.trim() !== editOriginal.explanation.trim()) {
      await setTeacherExplanation(editQuestionId.value, editTeacherExplanation.value.trim() || null)
      editOriginal.explanation = editTeacherExplanation.value.trim()
    }

    if (editQuestionText.value.trim() !== editOriginal.text.trim()
        || String(editQuestionPoints.value) !== String(editOriginal.points)) {
      await updateQuestion(editQuestionId.value, {
        question_text: editQuestionText.value.trim(),
        points: editQuestionPoints.value
      })
    }

    showEditModal.value = false
    await loadQuestionsForArea(editAreaId.value)
  } catch (e) {
    editModalError.value = e?.response?.data?.error || 'Ne mogu da sačuvam izmene.'
  } finally {
    savingEdit.value = false
  }
}

async function removeQuestion(area, question) {
  const confirmed = confirm('Da li si sigurna da želiš da obrišeš ovo pitanje?')
  if (!confirmed) return

  questionsError[area.id] = ''
  try {
    await deleteQuestion(question.id)
    await loadQuestionsForArea(area.id)
  } catch (e) {
    questionsError[area.id] = e?.response?.data?.error || 'Ne mogu da obrišem pitanje.'
  }
}

async function openGenerateModal(question) {
  generateQuestion.value = question
  generateProvider.value = 'groq'
  generateError.value = ''
  generateBatchId.value = null
  showGenerateModal.value = true
  generateBatchId.value = await loadEvaluationBatches()
}

function closeGenerateModal() {
  if (generating.value) return
  showGenerateModal.value = false
}

async function submitGenerate() {
  generateError.value = ''
  generating.value = true
  try {
    const { data } = await generateSimilarQuestion(generateQuestion.value.id, generateProvider.value, generateBatchId.value)
    showGenerateModal.value = false
    router.push(`/ai/predlozi/${data.artifact_id}`)
  } catch (e) {
    generateError.value = e?.response?.data?.details || e?.response?.data?.error || 'Ne mogu da pokrenem generisanje.'
  } finally {
    generating.value = false
  }
}

// Rezim A zahteva poznato tacno resenje: MC pitanje (tacan odgovor iz
// exam_answers) ili pitanje sa reference_solution. Rezim B radi za svako pitanje.
function hasKnownSolution(question) {
  return question.answer_count > 0 || question.has_reference_solution
}

// MC pitanje: u rezimu B model bira jedan od ponudjenih odgovora (bez uvida u tacan),
// umesto da pise Python resenje koje se izvrsava nad test primerima.
function isMcQuestion(question) {
  return question?.answer_count > 0
}

async function openExplainModal(question) {
  explainQuestion.value = question
  explainMode.value = hasKnownSolution(question) ? 'mode_a' : 'mode_b'
  explainProvider.value = 'groq'
  explainError.value = ''
  explainResult.value = null
  explainBatchId.value = null
  showExplainModal.value = true
  explainBatchId.value = await loadEvaluationBatches()
}

function closeExplainModal() {
  if (explaining.value) return
  showExplainModal.value = false
}

async function submitExplain() {
  explainError.value = ''
  explainResult.value = null
  explaining.value = true
  try {
    const { data } = await generateExplanation(explainQuestion.value.id, explainMode.value, explainProvider.value, explainBatchId.value)
    explainResult.value = data
  } catch (e) {
    explainError.value = e?.response?.data?.details || e?.response?.data?.error || 'Ne mogu da pokrenem generisanje objašnjenja.'
  } finally {
    explaining.value = false
  }
}

onMounted(() => {
  loadSubjectName()
  loadAreas()
})
</script>

<template>
  <div class="container py-4">
    <div class="d-flex align-items-center justify-content-between mb-4">
      <h2 class="page-title mb-0">
        Oblasti<span v-if="subjectName"> - {{ subjectName }}</span>
      </h2>

      <button class="btn btn-primary" @click="toggleAddArea">
        <i class="fa-solid fa-plus me-2"></i>
        Dodaj oblast
      </button>
    </div>

    <div v-if="showAddArea" class="card shadow-sm mb-4">
      <div class="card-body">
        <div v-if="addAreaError" class="alert alert-danger">{{ addAreaError }}</div>

        <div class="row g-2 align-items-end">
          <div class="col-12 col-md-8">
            <label class="form-label">Naziv oblasti</label>
            <input v-model="newAreaName" class="form-control" placeholder="npr. Sintaksa" />
          </div>
          <div class="col-12 col-md-4">
            <button class="btn btn-success w-100" :disabled="addingArea" @click="submitNewArea">
              <i class="fa-solid fa-check me-2"></i>
              Sačuvaj
            </button>
          </div>
        </div>
      </div>
    </div>

    <div v-if="error" class="alert alert-danger">{{ error }}</div>
    <div v-if="loading">Učitavanje...</div>

    <div v-else-if="!areas.length" class="text-muted">
      Nema još nijedne oblasti za ovaj predmet.
    </div>

    <div v-else>
      <div v-for="area in areas" :key="area.id" class="card shadow-sm mb-3">
        <div class="card-body">
          <div class="d-flex align-items-center justify-content-between">
            <h5 class="card-title mb-0 area-name" @click="toggleArea(area)">
              <i class="fa-solid fa-layer-group me-2"></i>
              {{ area.name }}
              <i
                class="fa-solid ms-2 text-muted small"
                :class="expandedAreaId === area.id ? 'fa-chevron-up' : 'fa-chevron-down'"
              ></i>
            </h5>

            <button class="btn btn-outline-primary btn-sm" @click="openQuestionModal(area)">
              <i class="fa-solid fa-plus me-1"></i>
              Dodaj pitanje
            </button>
          </div>

          <div v-if="expandedAreaId === area.id" class="mt-3 border-top pt-3">
            <div v-if="questionsError[area.id]" class="alert alert-danger">
              {{ questionsError[area.id] }}
            </div>

            <div v-if="questionsLoading[area.id]" class="text-muted">Učitavanje pitanja...</div>

            <div v-else-if="!questionsByArea[area.id]?.length" class="text-muted">
              Nema još nijedno pitanje u ovoj oblasti.
            </div>

            <div
              v-for="q in questionsByArea[area.id]"
              :key="q.id"
              class="d-flex justify-content-between align-items-center border rounded p-2 mb-2 flex-wrap gap-2"
            >
              <div>
                <i class="fa-solid fa-circle-question me-2 text-muted"></i>
                {{ q.question_text }}
              </div>
              <div class="d-flex align-items-center gap-2">
                <span class="badge bg-dark">{{ q.points }} poena</span>
                <span class="badge bg-secondary">{{ questionTypeLabel(q) }}</span>
                <span v-if="q.teacher_explanation" class="badge bg-light text-dark border" title="Ima objašnjenje nastavnika">
                  <i class="fa-solid fa-chalkboard-user me-1"></i>
                  Objašnjenje
                </span>
                <button class="btn btn-outline-secondary btn-sm" @click="openGenerateModal(q)">
                  <i class="fa-solid fa-wand-magic-sparkles me-1"></i>
                  Generiši slično
                </button>
                <button class="btn btn-outline-secondary btn-sm" @click="openExplainModal(q)">
                  <i class="fa-solid fa-lightbulb me-1"></i>
                  Generiši objašnjenje
                </button>
                <button class="btn btn-outline-warning btn-sm" @click="openEditModal(area, q)">
                  <i class="fa-solid fa-pen me-1"></i>
                  Izmeni
                </button>
                <button class="btn btn-outline-danger btn-sm" @click="removeQuestion(area, q)">
                  <i class="fa-solid fa-trash me-1"></i>
                  Obriši
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div v-if="showQuestionModal" class="question-modal-backdrop" @click.self="closeQuestionModal">
      <div class="question-modal-card">
        <h5 class="mb-3">
          <i class="fa-solid fa-circle-plus me-2"></i>
          Dodaj pitanje
        </h5>

        <div v-if="questionModalError" class="alert alert-danger">{{ questionModalError }}</div>

        <div class="mb-2">
          <label class="form-label">Tekst pitanja</label>
          <textarea v-model="newQuestionText" class="form-control" rows="3"></textarea>
        </div>

        <div class="mb-3">
          <label class="form-label">Poeni</label>
          <input v-model="newQuestionPoints" type="number" min="1" class="form-control" />
        </div>

        <div class="mb-3">
          <label class="form-label d-block">Tip pitanja</label>
          <div class="form-check form-check-inline">
            <input
              id="type-open"
              v-model="questionType"
              class="form-check-input"
              type="radio"
              value="open"
            />
            <label class="form-check-label" for="type-open">Otvoreno</label>
          </div>
          <div class="form-check form-check-inline">
            <input
              id="type-mc"
              v-model="questionType"
              class="form-check-input"
              type="radio"
              value="mc"
            />
            <label class="form-check-label" for="type-mc">Višestruki izbor (MC)</label>
          </div>
          <div v-if="questionType === 'open'" class="form-text">
            Programski zadatak (referentno rešenje i test primeri) ili referentni odgovor dodaješ posle
            čuvanja, kroz <strong>Izmeni</strong>.
          </div>
        </div>

        <div v-if="questionType === 'mc'" class="mb-3">
          <label class="form-label">Odgovori (izaberi tačan)</label>

          <div
            v-for="(answer, index) in mcAnswers"
            :key="index"
            class="d-flex align-items-center gap-2 mb-2"
          >
            <input
              type="radio"
              class="form-check-input mt-0"
              :checked="correctIndex === index"
              @change="correctIndex = index"
            />
            <input
              v-model="answer.text"
              class="form-control"
              :placeholder="`Odgovor ${index + 1}`"
            />
            <button
              class="btn btn-outline-danger btn-sm"
              :disabled="mcAnswers.length <= 2"
              @click="removeAnswerRow(index)"
            >
              <i class="fa-solid fa-xmark"></i>
            </button>
          </div>

          <button class="btn btn-outline-secondary btn-sm" @click="addAnswerRow">
            <i class="fa-solid fa-plus me-1"></i>
            Dodaj odgovor
          </button>
        </div>

        <div class="mb-3">
          <label class="form-label" for="new-teacher-explanation">Objašnjenje nastavnika (opciono)</label>
          <textarea
            id="new-teacher-explanation"
            v-model="newTeacherExplanation"
            class="form-control"
            rows="3"
          ></textarea>
          <div class="form-text">Student ga vidi uz ovo pitanje u detalju rezultata, tek posle predaje testa.</div>
        </div>

        <div class="d-flex justify-content-end gap-2">
          <button class="btn btn-secondary" @click="closeQuestionModal">Otkaži</button>
          <button class="btn btn-success" :disabled="savingQuestion" @click="submitNewQuestion">
            <i class="fa-solid fa-check me-2"></i>
            Sačuvaj
          </button>
        </div>
      </div>
    </div>

    <div v-if="showEditModal" class="question-modal-backdrop" @click.self="closeEditModal">
      <div class="question-modal-card">
        <h5 class="mb-3">
          <i class="fa-solid fa-pen me-2"></i>
          Izmeni pitanje
        </h5>

        <div v-if="editModalError" class="alert alert-danger">{{ editModalError }}</div>

        <div class="mb-2">
          <label class="form-label">Tekst pitanja</label>
          <textarea v-model="editQuestionText" class="form-control" rows="3"></textarea>
        </div>

        <div class="mb-3">
          <label class="form-label">Poeni</label>
          <input v-model="editQuestionPoints" type="number" min="1" class="form-control" />
        </div>

        <div v-if="editAnswersLoading" class="text-muted mb-3">Učitavanje odgovora...</div>

        <div v-else-if="editExistingAnswers.length" class="mb-3">
          <label class="form-label d-block">Postojeći odgovori (samo za pregled)</label>
          <div
            v-for="a in editExistingAnswers"
            :key="a.id"
            class="d-flex justify-content-between align-items-center border rounded p-2 mb-1"
          >
            <span>{{ a.answer_text }}</span>
            <span v-if="a.is_correct" class="badge bg-success">Tačan</span>
          </div>
          <div class="text-muted small">
            Izmena odgovora nije još podržana u ovom ekranu.
          </div>
        </div>

        <!-- Programski zadatak / referentni odgovor: samo pitanja bez ponudjenih odgovora -->
        <div v-if="prog.loading" class="text-muted mb-3">Učitavanje programskog dela...</div>
        <div v-else-if="prog.enabled" class="programming-section mb-3">
          <h6 class="section-title programming-title">
            <i class="fa-solid fa-code me-2"></i>
            Programski zadatak / referentni odgovor
          </h6>

          <div v-if="prog.locked" class="alert alert-secondary small">
            <i class="fa-solid fa-lock me-1"></i>
            Pitanje je deo eksperimenta (referentni skup ili serija), pa se ovaj deo ne može menjati.
          </div>

          <label class="form-label" for="prog-reference">Referentno rešenje ili referentni odgovor</label>
          <textarea
            id="prog-reference"
            v-model="prog.reference"
            class="form-control code-input mb-1"
            rows="6"
            spellcheck="false"
            :disabled="prog.locked"
            @input="prog.check = null"
          ></textarea>
          <div class="form-text mb-3">
            Sa primerima: Python program koji čita ulaz (<code>input()</code>) i ispisuje rezultat
            (<code>print()</code>); mora da prođe sve primere. Bez primera: referentni odgovor (tekst ili kod),
            koji se ne izvršava. Prazno polje bez primera briše referentni odgovor.
          </div>

          <label class="form-label d-block">Test primeri</label>
          <div v-if="!prog.cases.length" class="text-muted small mb-2">
            Nema primera: čuva se kao referentni odgovor otvorenog pitanja.
          </div>
          <div v-for="(c, index) in prog.cases" :key="index" class="case-row mb-2">
            <div class="case-label text-muted small">Primer {{ index + 1 }}</div>
            <textarea
              v-model="c.input"
              class="form-control code-input"
              rows="2"
              spellcheck="false"
              placeholder="Ulaz (stdin)"
              :disabled="prog.locked"
              @input="prog.check = null"
            ></textarea>
            <textarea
              v-model="c.expected"
              class="form-control code-input"
              rows="2"
              spellcheck="false"
              placeholder="Očekivani izlaz"
              :disabled="prog.locked"
              @input="prog.check = null"
            ></textarea>
            <button
              class="btn btn-outline-danger btn-sm"
              title="Ukloni primer"
              :disabled="prog.locked"
              @click="removeCaseRow(index)"
            >
              <i class="fa-solid fa-xmark"></i>
            </button>
          </div>

          <div class="d-flex flex-wrap gap-2 mb-2">
            <button class="btn btn-outline-secondary btn-sm" :disabled="prog.locked" @click="addCaseRow">
              <i class="fa-solid fa-plus me-1"></i>
              Dodaj primer
            </button>
            <button
              class="btn btn-outline-primary btn-sm"
              :disabled="prog.locked || prog.checking || !prog.cases.length"
              @click="checkSolution"
            >
              <span v-if="prog.checking" class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>
              <i v-else class="fa-solid fa-play me-1"></i>
              Proveri rešenje
            </button>
          </div>

          <div v-if="prog.error" class="alert alert-danger small mb-2">{{ prog.error }}</div>

          <div
            v-if="prog.check && prog.check.results && prog.check.results.length"
            class="alert small mb-0"
            :class="prog.check.all_passed ? 'alert-success' : 'alert-danger'"
          >
            <div class="fw-semibold mb-1">
              {{ prog.check.all_passed
                ? `Rešenje prolazi sve primere (${prog.check.results.length}).`
                : `Rešenje ne prolazi ${prog.check.results.filter((r) => !r.passed).length} od ${prog.check.results.length} primera.` }}
            </div>
            <div v-for="r in prog.check.results" :key="r.order_no" class="case-result">
              <i class="fa-solid me-1" :class="r.passed ? 'fa-check' : 'fa-xmark'"></i>
              {{ caseResultText(r) }}
            </div>
          </div>
        </div>

        <div class="mb-3">
          <label class="form-label" for="edit-teacher-explanation">Objašnjenje nastavnika (opciono)</label>
          <textarea
            id="edit-teacher-explanation"
            v-model="editTeacherExplanation"
            class="form-control"
            rows="3"
          ></textarea>
          <div class="form-text">
            Student ga vidi uz ovo pitanje u detalju rezultata, tek posle predaje testa. Ne ulazi u AI
            generisanje ni u eksperiment, pa može da se menja i kod pitanja iz eksperimenta.
          </div>
        </div>

        <div class="d-flex justify-content-end gap-2">
          <button class="btn btn-secondary" @click="closeEditModal">Otkaži</button>
          <button class="btn btn-success" :disabled="savingEdit" @click="submitEditQuestion">
            <i class="fa-solid fa-check me-2"></i>
            Sačuvaj
          </button>
        </div>
      </div>
    </div>

    <div v-if="showGenerateModal" class="question-modal-backdrop" @click.self="closeGenerateModal">
      <div class="question-modal-card">
        <h5 class="mb-3">
          <i class="fa-solid fa-wand-magic-sparkles me-2"></i>
          Generiši slično pitanje
        </h5>

        <p class="text-muted small mb-3">
          Na osnovu pitanja: "{{ generateQuestion?.question_text }}"
        </p>

        <div v-if="generateError" class="alert alert-danger">{{ generateError }}</div>

        <div class="mb-3">
          <label class="form-label d-block">Model</label>
          <div class="btn-group" role="group">
            <input type="radio" class="btn-check" id="gen-provider-groq" value="groq" v-model="generateProvider" />
            <label class="btn btn-outline-secondary" for="gen-provider-groq">groq</label>

            <input type="radio" class="btn-check" id="gen-provider-gemini" value="gemini" v-model="generateProvider" />
            <label class="btn btn-outline-secondary" for="gen-provider-gemini">gemini</label>

            <template v-if="MISTRAL_ENABLED">
              <input type="radio" class="btn-check" id="gen-provider-mistral" value="mistral" v-model="generateProvider" />
              <label class="btn btn-outline-secondary" for="gen-provider-mistral">mistral</label>
            </template>

            <input type="radio" class="btn-check" id="gen-provider-openrouter" value="openrouter" v-model="generateProvider" />
            <label class="btn btn-outline-secondary" for="gen-provider-openrouter">openrouter</label>
          </div>
        </div>

        <div class="mb-3">
          <label class="form-label" for="gen-batch">Serija (opciono)</label>
          <select id="gen-batch" v-model="generateBatchId" class="form-select" :disabled="generating">
            <option :value="null">Bez serije (razvojna proba)</option>
            <option v-for="b in evaluationBatches" :key="b.id" :value="b.id">
              #{{ b.id }} {{ b.name }}{{ b.is_final ? ' (finalna)' : '' }}
            </option>
          </select>
        </div>

        <div class="d-flex justify-content-end gap-2">
          <button class="btn btn-secondary" :disabled="generating" @click="closeGenerateModal">
            Otkaži
          </button>
          <button class="btn btn-primary" :disabled="generating || batchesLoading" @click="submitGenerate">
            <span v-if="generating" class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>
            <i v-else class="fa-solid fa-wand-magic-sparkles me-2"></i>
            {{ generating ? 'Generišem...' : 'Generiši' }}
          </button>
        </div>
      </div>
    </div>

    <div v-if="showExplainModal" class="question-modal-backdrop" @click.self="closeExplainModal">
      <div class="question-modal-card">
        <h5 class="mb-3">
          <i class="fa-solid fa-lightbulb me-2"></i>
          Generiši objašnjenje
        </h5>

        <p class="text-muted small mb-3">
          Pitanje: "{{ explainQuestion?.question_text }}"
        </p>

        <div v-if="explainError" class="alert alert-danger">{{ explainError }}</div>

        <div v-if="explainResult" class="alert alert-success">
          Predlog objašnjenja #{{ explainResult.artifact_id }} je sačuvan i čeka pregled nastavnika.
          <div v-if="explainResult.mode === 'mode_b'" class="small mt-1">
            Mehanička provera rešenja:
            <strong v-if="explainResult.accuracy_check_passed === 1">prošla</strong>
            <strong v-else-if="explainResult.accuracy_check_passed === 0">nije prošla</strong>
            <strong v-else-if="isMcQuestion(explainQuestion)">nije izvršena</strong>
            <strong v-else>nije izvršena (nema test primera)</strong>
          </div>
        </div>

        <template v-else>
          <div class="mb-3">
            <label class="form-label d-block">Režim</label>
            <div class="btn-group" role="group">
              <input
                type="radio"
                class="btn-check"
                id="exp-mode-a"
                value="mode_a"
                v-model="explainMode"
                :disabled="!hasKnownSolution(explainQuestion)"
              />
              <label class="btn btn-outline-secondary" for="exp-mode-a">A: uz poznato rešenje</label>

              <input
                type="radio"
                class="btn-check"
                id="exp-mode-b"
                value="mode_b"
                v-model="explainMode"
              />
              <label class="btn btn-outline-secondary" for="exp-mode-b">B: model rešava sam</label>
            </div>
            <div v-if="!hasKnownSolution(explainQuestion)" class="form-text">
              Režim A nije dostupan jer pitanje nema poznato tačno rešenje (ni ponuđene odgovore, ni referentno rešenje).
            </div>
            <div v-if="explainMode === 'mode_b' && isMcQuestion(explainQuestion)" class="form-text">
              U režimu B model bira jedan od ponuđenih odgovora, bez uvida u to koji je tačan.
            </div>
            <div v-else-if="explainMode === 'mode_b'" class="form-text">
              U režimu B rešenje modela se izvršava nad test primerima pitanja, ako ih pitanje ima; inače ga pregleda nastavnik.
            </div>
          </div>

          <div class="mb-3">
            <label class="form-label d-block">Model</label>
            <div class="btn-group" role="group">
              <input type="radio" class="btn-check" id="exp-provider-groq" value="groq" v-model="explainProvider" />
              <label class="btn btn-outline-secondary" for="exp-provider-groq">groq</label>

              <input type="radio" class="btn-check" id="exp-provider-gemini" value="gemini" v-model="explainProvider" />
              <label class="btn btn-outline-secondary" for="exp-provider-gemini">gemini</label>

              <template v-if="MISTRAL_ENABLED">
                <input type="radio" class="btn-check" id="exp-provider-mistral" value="mistral" v-model="explainProvider" />
                <label class="btn btn-outline-secondary" for="exp-provider-mistral">mistral</label>
              </template>

              <input type="radio" class="btn-check" id="exp-provider-openrouter" value="openrouter" v-model="explainProvider" />
              <label class="btn btn-outline-secondary" for="exp-provider-openrouter">openrouter</label>
            </div>
          </div>

          <div class="mb-3">
            <label class="form-label" for="exp-batch">Serija (opciono)</label>
            <select id="exp-batch" v-model="explainBatchId" class="form-select" :disabled="explaining">
              <option :value="null">Bez serije (razvojna proba)</option>
              <option v-for="b in evaluationBatches" :key="b.id" :value="b.id">
                #{{ b.id }} {{ b.name }}{{ b.is_final ? ' (finalna)' : '' }}
              </option>
            </select>
          </div>
        </template>

        <div class="d-flex justify-content-end gap-2">
          <button class="btn btn-secondary" :disabled="explaining" @click="closeExplainModal">
            {{ explainResult ? 'Zatvori' : 'Otkaži' }}
          </button>
          <button v-if="!explainResult" class="btn btn-primary" :disabled="explaining || batchesLoading" @click="submitExplain">
            <span v-if="explaining" class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>
            <i v-else class="fa-solid fa-lightbulb me-2"></i>
            {{ explaining ? 'Generišem...' : 'Generiši' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.page-title {
  font-size: 2rem;
  font-weight: 800;
}

.area-name {
  cursor: pointer;
}

.question-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1050;
}

.question-modal-card {
  background: #fff;
  border-radius: 12px;
  padding: 1.5rem;
  width: 100%;
  max-width: 520px;
  max-height: 85vh;
  overflow-y: auto;
}

/* Programski zadatak / referentni odgovor u modalu Izmeni pitanje */
.programming-section {
  border-top: 1px solid var(--app-border);
  padding-top: 1rem;
}

.programming-title {
  font-size: 1rem;
}

.code-input {
  font-family: ui-monospace, SFMono-Regular, Consolas, 'Liberation Mono', monospace;
  font-size: 0.85rem;
  white-space: pre;
}

.case-row {
  display: grid;
  grid-template-columns: 1fr 1fr auto;
  gap: 0.5rem;
  align-items: start;
}

.case-label {
  grid-column: 1 / -1;
}

.case-result {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>