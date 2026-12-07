<script>
import { ref, onMounted, onUnmounted, computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getExamDetails, startExam, submitExam } from '@/services/api'
import { PROGRAMMING_LANGUAGES, DEFAULT_PROGRAMMING_LANGUAGE, buildSubmitPayload } from '@/services/examAnswers'
import {
  MAX_WARNINGS,
  createWarningTracker,
  shouldCountLeaveOnLoad,
  warningMessage
} from '@/services/examWarnings'

export default {
  setup() {
    const route = useRoute()

    const exam = ref(null)
    const answers = ref({})
    // upisani odgovori na otvorena pitanja (question_type 'open'): {question_id: tekst}
    const textAnswers = ref({})
    // jezik koda za programske zadatke (question_type 'programming'): {question_id: 'python' | ...}
    const answerLanguages = ref({})
    const result = ref(null)
    const error = ref('')
    const isSubmitting = ref(false)

    const timeLeft = ref(0)
    const tabWarnings = ref(0)
    const showWarningModal = ref(false)
    const warningText = ref('')
    // true kada je test predat automatski posle MAX_WARNINGS upozorenja
    const autoSubmittedByWarnings = ref(false)
    const fullscreenRequired = ref(false)

    let timerInterval = null

    // Rok racuna server (POST /exams/:id/start). serverEnd je lokalni trenutak
    // isteka = sada + remaining_seconds sa servera, pa sat racunara ne utice.
    // Bez /start (stari backend) tajmer radi kao ranije, od ucitavanja stranice.
    let serverEnd = null

    // Odgovori i upozorenja se cuvaju u localStorage po pokusaju, da se ne
    // izgube pri osvezavanju stranice; brisu se posle uspesne predaje.
    let storageKey = null

    // Vraca sacuvano stanje i da li je student pre ovog ucitavanja napustio
    // stranicu (left_page, upisano pri beforeunload/pagehide).
    const loadSaved = () => {
      if (!storageKey) return { leftPage: false }
      try {
        const saved = JSON.parse(localStorage.getItem(storageKey) || 'null')
        if (!saved) return { leftPage: false }
        const questionIds = new Set((exam.value?.questions || []).map(q => String(q.id)))
        const restored = {}
        for (const [questionId, answerId] of Object.entries(saved.answers || {})) {
          if (questionIds.has(String(questionId))) restored[questionId] = answerId
        }
        answers.value = restored
        const restoredText = {}
        for (const [questionId, text] of Object.entries(saved.text_answers || {})) {
          if (questionIds.has(String(questionId)) && typeof text === 'string') restoredText[questionId] = text
        }
        textAnswers.value = restoredText
        const restoredLanguages = {}
        for (const [questionId, language] of Object.entries(saved.answer_languages || {})) {
          if (questionIds.has(String(questionId)) && PROGRAMMING_LANGUAGES.some(l => l.value === language)) {
            restoredLanguages[questionId] = language
          }
        }
        answerLanguages.value = restoredLanguages
        tabWarnings.value = Number.isInteger(saved.tab_warnings) ? saved.tab_warnings : 0
        return { leftPage: saved.left_page === true }
      } catch (err) {
        console.log('Saved answers error:', err)
        return { leftPage: false }
      }
    }

    const saveProgress = ({ leftPage = false } = {}) => {
      if (!storageKey || result.value) return
      try {
        localStorage.setItem(storageKey, JSON.stringify({
          answers: answers.value,
          text_answers: textAnswers.value,
          answer_languages: answerLanguages.value,
          tab_warnings: tabWarnings.value,
          left_page: leftPage
        }))
      } catch (err) {
        console.log('Save answers error:', err)
      }
    }

    const clearSaved = () => {
      if (!storageKey) return
      try {
        localStorage.removeItem(storageKey)
      } catch (err) {
        console.log('Clear answers error:', err)
      }
    }

    watch(answers, () => saveProgress(), { deep: true })
    watch(textAnswers, () => saveProgress(), { deep: true })
    watch(answerLanguages, () => saveProgress(), { deep: true })
    watch(tabWarnings, () => saveProgress())

    const isOpen = (question) => question.question_type === 'open'
    const isProgramming = (question) => question.question_type === 'programming'
    const isWritten = (question) => isOpen(question) || isProgramming(question)
    const isAnswered = (question) =>
      isWritten(question) ? Boolean((textAnswers.value[question.id] || '').trim()) : Boolean(answers.value[question.id])
    const languageOf = (question) => answerLanguages.value[question.id] || DEFAULT_PROGRAMMING_LANGUAGE
    const setLanguage = (question, language) => {
      answerLanguages.value = { ...answerLanguages.value, [question.id]: language }
    }

    // Tab u polju za kod upisuje 4 razmaka umesto prelaska na sledece polje
    const insertIndent = (event, question) => {
      const el = event.target
      const value = textAnswers.value[question.id] || ''
      const start = el.selectionStart
      const end = el.selectionEnd
      textAnswers.value[question.id] = value.slice(0, start) + '    ' + value.slice(end)
      requestAnimationFrame(() => {
        el.selectionStart = el.selectionEnd = start + 4
      })
    }
    const answeredCount = computed(() => (exam.value?.questions || []).filter(isAnswered).length)

    const totalQuestions = computed(() => exam.value?.questions?.length || 0)

    const formattedTime = computed(() => {
      const minutes = Math.floor(timeLeft.value / 60)
      const seconds = timeLeft.value % 60
      return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
    })

    const isFullscreen = () => !!document.fullscreenElement

    const playWarningSound = () => {
      try {
        const audioContext = new (window.AudioContext || window.webkitAudioContext)()
        const oscillator = audioContext.createOscillator()
        const gainNode = audioContext.createGain()

        oscillator.connect(gainNode)
        gainNode.connect(audioContext.destination)

        oscillator.frequency.value = 800
        oscillator.type = 'sine'
        gainNode.gain.setValueAtTime(0.2, audioContext.currentTime)

        oscillator.start()
        oscillator.stop(audioContext.currentTime + 0.3)
      } catch (err) {
        console.log('Sound error:', err)
      }
    }

    // Pravilo: posle MAX_WARNINGS (3) upozorenja test se automatski predaje sa
    // odgovorima koje je student do tada dao; pre toga se prikazuje poruka.
    const addWarning = (reason) => {
      if (!exam.value || result.value || isSubmitting.value) return

      tabWarnings.value += 1
      playWarningSound()

      if (tabWarnings.value >= MAX_WARNINGS) {
        showWarningModal.value = false
        autoSubmittedByWarnings.value = true
        submit()
      } else {
        warningText.value = warningMessage(reason, tabWarnings.value)
        showWarningModal.value = true
      }
    }

    const tracker = createWarningTracker({ onWarning: addWarning })

    const isActive = () => exam.value && !result.value && !isSubmitting.value

    const requestFullscreen = async () => {
      try {
        if (!isFullscreen()) {
          await document.documentElement.requestFullscreen()
        }
        fullscreenRequired.value = false
      } catch (err) {
        fullscreenRequired.value = true
      }
    }

    const handleFullscreenChange = () => {
      if (!exam.value?.exam_mode || result.value || isSubmitting.value) return

      if (!isFullscreen() && !tracker.isUnloading()) {
        fullscreenRequired.value = true
        tracker.fullscreenExit()
      }
    }

    const handleVisibilityChange = () => {
      if (document.hidden) {
        if (isActive()) tracker.hidden()
      } else {
        tracker.returned()
      }
    }

    const handleWindowBlur = () => {
      if (isActive()) tracker.blur()
    }

    const handleWindowFocus = () => {
      tracker.returned()
    }

    // Zatvaranje ili osvezavanje stranice: ne racuna se odmah, nego se zapamti;
    // pri sledecem ucitavanju osvezavanje se ne racuna, a povratak se racuna.
    const handlePageLeave = () => {
      tracker.unloading()
      if (isActive()) saveProgress({ leftPage: true })
    }

    const handlePageShow = (event) => {
      if (event.persisted && isActive()) tracker.restoredFromCache()
    }

    const closeWarningModal = () => {
      showWarningModal.value = false
    }

    const submit = async () => {
      if (isSubmitting.value || result.value) return

      try {
        isSubmitting.value = true

        if (timerInterval) clearInterval(timerInterval)

        const res = await submitExam(route.params.id, buildSubmitPayload({
          questions: exam.value?.questions || [],
          answers: answers.value,
          textAnswers: textAnswers.value,
          answerLanguages: answerLanguages.value,
          tabWarnings: tabWarnings.value
        }))

        result.value = res.data
        clearSaved()

        if (isFullscreen()) {
          await document.exitFullscreen()
        }
      } catch (err) {
        console.log(err)
        // 403 posle isteka roka: server je pokusaj zatvorio, sacuvani odgovori vise ne vaze
        if (err.response?.status === 403) clearSaved()
        error.value =
          err.response?.data?.error ||
          err.response?.data?.message ||
          'Predaja testa nije uspela.'
      }
    }

    const startTimer = () => {
      let finalEnd

      if (serverEnd) {
        finalEnd = serverEnd
      } else {
        if (!exam.value?.duration_minutes) return

        const now = new Date()
        const durationEnd = new Date(now.getTime() + exam.value.duration_minutes * 60 * 1000)
        finalEnd = durationEnd

        if (exam.value.close_at) {
          const closeAt = new Date(exam.value.close_at)
          if (closeAt < durationEnd) finalEnd = closeAt
        }
      }

      const updateTimer = () => {
        const diff = Math.floor((finalEnd - new Date()) / 1000)
        timeLeft.value = diff > 0 ? diff : 0

        if (timeLeft.value <= 0) {
          clearInterval(timerInterval)
          submit()
        }
      }

      updateTimer()
      timerInterval = setInterval(updateTimer, 1000)
    }

    const loadExam = async () => {
      try {
        try {
          const startRes = await startExam(route.params.id)
          serverEnd = new Date(Date.now() + startRes.data.remaining_seconds * 1000)
          storageKey = `exam_progress_${route.params.id}_${startRes.data.attempt_id}`
        } catch (err) {
          // Ruta /start ne postoji (stari backend): 404/405 bez JSON greske -> stari tok.
          // Svaka druga greska (rok istekao, test vec uradjen, nije otvoren...) se prikazuje.
          const status = err.response?.status
          if (!((status === 404 || status === 405) && !err.response?.data?.error)) throw err
        }

        const res = await getExamDetails(route.params.id)
        exam.value = res.data
        const { leftPage } = loadSaved()

        if (exam.value.exam_mode) {
          fullscreenRequired.value = true
        }

        startTimer()

        // Stranica je pre ovog ucitavanja zatvorena: osvezavanje se ne racuna,
        // a odlazak sa stranice i povratak se racuna kao jedno upozorenje.
        if (leftPage) {
          const navigationType = performance.getEntriesByType?.('navigation')?.[0]?.type
          if (shouldCountLeaveOnLoad(leftPage, navigationType)) addWarning('left_page')
          saveProgress()
        }
      } catch (err) {
        error.value = err.response?.data?.error || 'Ovaj test ne možeš da radiš.'
      }
    }

    onMounted(() => {
      loadExam()
      document.addEventListener('visibilitychange', handleVisibilityChange)
      document.addEventListener('fullscreenchange', handleFullscreenChange)
      window.addEventListener('blur', handleWindowBlur)
      window.addEventListener('focus', handleWindowFocus)
      window.addEventListener('beforeunload', handlePageLeave)
      window.addEventListener('pagehide', handlePageLeave)
      window.addEventListener('pageshow', handlePageShow)
    })

    onUnmounted(() => {
      if (timerInterval) clearInterval(timerInterval)
      document.removeEventListener('visibilitychange', handleVisibilityChange)
      document.removeEventListener('fullscreenchange', handleFullscreenChange)
      window.removeEventListener('blur', handleWindowBlur)
      window.removeEventListener('focus', handleWindowFocus)
      window.removeEventListener('beforeunload', handlePageLeave)
      window.removeEventListener('pagehide', handlePageLeave)
      window.removeEventListener('pageshow', handlePageShow)
    })

    return {
      exam,
      answers,
      textAnswers,
      isOpen,
      isProgramming,
      isAnswered,
      languageOf,
      setLanguage,
      insertIndent,
      PROGRAMMING_LANGUAGES,
      result,
      submit,
      error,
      isSubmitting,
      timeLeft,
      formattedTime,
      tabWarnings,
      showWarningModal,
      warningText,
      autoSubmittedByWarnings,
      MAX_WARNINGS,
      closeWarningModal,
      fullscreenRequired,
      requestFullscreen,
      answeredCount,
      totalQuestions
    }
  }
}
</script>

<template>
  <div class="container py-4">
    <div v-if="error" class="alert alert-danger">
      {{ error }}
    </div>

    <div v-else-if="!exam" class="card">
      <div class="card-body">
        Učitavanje...
      </div>
    </div>

    <div v-else>
      <div
        v-if="fullscreenRequired && !result"
        class="alert alert-danger d-flex justify-content-between align-items-center"
      >
        <div>
          <strong>Ispitni režim je uključen.</strong>
          Za nastavak uključi prikaz preko celog ekrana.
        </div>

        <button class="btn btn-primary" @click="requestFullscreen">
          Ceo ekran
        </button>
      </div>

      <div
        v-if="showWarningModal"
        class="modal fade show d-block"
        tabindex="-1"
        style="background-color: rgba(0, 0, 0, 0.5);"
      >
        <div class="modal-dialog modal-dialog-centered">
          <div class="modal-content">
            <div class="modal-header bg-warning">
              <h5 class="modal-title">Upozorenje</h5>
            </div>

            <div class="modal-body">
              <p class="fw-semibold">
                {{ warningText }}
              </p>

              <p class="mb-0">
                Posle {{ MAX_WARNINGS }}. upozorenja test se automatski predaje sa odgovorima
                koje ste do tada dali. Ne napuštajte stranicu testa do predaje.
              </p>
            </div>

            <div class="modal-footer">
              <button class="btn btn-primary" @click="closeWarningModal">
                Razumem
              </button>
            </div>
          </div>
        </div>
      </div>

      <div class="card border-0 shadow-sm mb-4 sticky-top" style="top: 1rem; z-index: 10;">
        <div class="card-body">
          <div class="d-flex justify-content-between align-items-start flex-wrap gap-3">
            <div>
              <h2 class="h4 mb-1">{{ exam.title }}</h2>

              <div class="text-muted small">
                Trajanje: {{ exam.duration_minutes }} min
                <span class="mx-2">|</span>
                Pitanja: {{ totalQuestions }}
                <span v-if="exam.exam_mode" class="badge bg-dark ms-2">
                  Ispitni režim
                </span>
              </div>
            </div>

            <div class="d-flex gap-2 flex-wrap">
              <div v-if="!result" class="badge bg-warning text-dark fs-6 p-2">
                Preostalo vreme: {{ formattedTime }}
              </div>

              <div
                v-if="!result"
                class="badge bg-primary fs-6 p-2"
              >
                Odgovoreno: {{ answeredCount }} / {{ totalQuestions }}
              </div>

              <div
                v-if="!result && tabWarnings > 0"
                class="badge bg-danger fs-6 p-2"
              >
                Upozorenja: {{ tabWarnings }}
              </div>
            </div>
          </div>
        </div>
      </div>

      <div v-if="result" class="alert alert-info">
        <h5 class="mb-2">Test je predat</h5>
        <p v-if="autoSubmittedByWarnings" class="mb-2">
          Test je automatski predat jer ste {{ MAX_WARNINGS }} puta napustili stranicu testa.
        </p>
        <div>Poeni: {{ result.score }} / {{ result.total }}</div>
        <p v-if="result.needs_grading" class="mt-2 mb-0">
          <i class="fa-solid fa-hourglass-half me-1"></i>
          Odgovori na otvorena pitanja i programske zadatke čekaju ocenu nastavnika. Poeni za sada važe samo za pitanja sa
          ponuđenim odgovorima; konačan rezultat videćete u Mojim rezultatima posle ocenjivanja.
        </p>
        <div>Upozorenja: {{ tabWarnings }}</div>
      </div>

      <div v-if="!result">
        <div
          v-for="(question, index) in exam.questions"
          :key="question.id"
          class="card border-0 shadow-sm mb-3"
        >
          <div class="card-body">
            <div class="d-flex justify-content-between align-items-start mb-3">
              <h5 class="mb-0">
                Pitanje {{ index + 1 }}
              </h5>

              <span
                class="badge"
                :class="isAnswered(question) ? 'bg-success' : 'bg-secondary'"
              >
                {{ isAnswered(question) ? 'Odgovoreno' : 'Bez odgovora' }}
              </span>
            </div>

            <p class="fw-semibold mb-3">
              {{ question.question_text }}
            </p>

            <!-- otvoreno pitanje: student upisuje odgovor, nastavnik ga kasnije ocenjuje -->
            <div v-if="isOpen(question)">
              <label class="form-label small text-muted" :for="'text-answer-' + question.id">
                Upiši odgovor (ocenjuje ga nastavnik posle predaje)
              </label>
              <textarea
                :id="'text-answer-' + question.id"
                v-model="textAnswers[question.id]"
                class="form-control"
                rows="5"
                maxlength="10000"
                :disabled="isSubmitting"
              ></textarea>
            </div>

            <!-- programski zadatak: student pise kod; nastavnik ga ocenjuje (Python kod moze i da pokrene nad test primerima) -->
            <div v-else-if="isProgramming(question)">
              <div class="d-flex flex-wrap align-items-center gap-2 mb-2">
                <label class="form-label small text-muted mb-0" :for="'code-language-' + question.id">Jezik</label>
                <select
                  :id="'code-language-' + question.id"
                  class="form-select form-select-sm w-auto"
                  :value="languageOf(question)"
                  :disabled="isSubmitting"
                  @change="setLanguage(question, $event.target.value)"
                >
                  <option v-for="lang in PROGRAMMING_LANGUAGES" :key="lang.value" :value="lang.value">{{ lang.label }}</option>
                </select>
                <span class="small text-muted">
                  Program čita ulaz sa standardnog ulaza i ispisuje rezultat. Kod ocenjuje nastavnik posle predaje.
                </span>
              </div>
              <textarea
                :id="'code-answer-' + question.id"
                v-model="textAnswers[question.id]"
                class="form-control code-input"
                rows="12"
                maxlength="10000"
                spellcheck="false"
                autocomplete="off"
                aria-label="Kod"
                :disabled="isSubmitting"
                @keydown.tab.prevent="insertIndent($event, question)"
              ></textarea>
            </div>

            <template v-else>
              <div
                v-for="answer in question.answers"
                :key="answer.id"
                class="form-check border rounded p-3 mb-2"
              >
                <input
                  class="form-check-input ms-0 me-2"
                  type="radio"
                  :name="'question-' + question.id"
                  :value="answer.id"
                  v-model="answers[question.id]"
                  :disabled="isSubmitting"
                />

                <label class="form-check-label ms-2">
                  {{ answer.answer_text }}
                </label>
              </div>
            </template>
          </div>
        </div>

        <div class="card border-0 shadow-sm mt-4">
          <div class="card-body d-flex justify-content-between align-items-center flex-wrap gap-3">
            <div>
              <h5 class="mb-1">Predaja testa</h5>
              <p class="text-muted mb-0">
                Odgovoreno je na {{ answeredCount }} od {{ totalQuestions }} pitanja.
              </p>
            </div>

            <button
              class="btn btn-primary px-4"
              @click="submit"
              :disabled="isSubmitting"
            >
              {{ isSubmitting ? 'Predaja u toku...' : 'Predaj test' }}
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
<style scoped>
.code-input {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.9rem;
  white-space: pre;
  tab-size: 4;
}
</style>
