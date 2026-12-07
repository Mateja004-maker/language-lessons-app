<script>
import PageHeader from '@/components/PageHeader.vue'
import { ref, onMounted, computed } from 'vue'
import { useRouter } from 'vue-router'
import { createExam, api } from '@/services/api'

export default {
  components: { PageHeader },
  setup() {
    const router = useRouter()

    const title = ref('')
    const description = ref('')
    const subject_id = ref('')
    const duration_minutes = ref(30)
    const allSubjects = ref([])
    const profile = ref(null)
    const open_at = ref('')
    const close_at = ref('')
    const exam_mode = ref(false)
    const show_correct_answers = ref(false)

    const role = localStorage.getItem('user_role')

    const isTeacher = computed(() => role === 'TEACHER')
    const isAdmin = computed(() => role === 'ADMIN')

    const teacherSubjects = ref([])
    // greska pri ucitavanju forme ili pravljenju testa (poruka na stranici, umesto alert())
    const pageError = ref('')

    onMounted(async () => {
      try {
        const profileRes = await api.get('/profile')
        profile.value = profileRes.data

        if (role === 'TEACHER') {
          const subjectsRes = await api.get('/subjects')
          const subjectIds = profileRes.data.subjects || []
          teacherSubjects.value = subjectsRes.data.filter(
            s => subjectIds.includes(s.id)
          )

          if (teacherSubjects.value.length === 1) {
            subject_id.value = teacherSubjects.value[0].id
          }
        }

        // Test pripada predmetu (exams.subject_id) - i ADMIN bira iz subjects
        if (role === 'ADMIN') {
          const res = await api.get('/subjects')
          allSubjects.value = res.data
        }
      } catch (err) {
        console.error(err)
        pageError.value = 'Učitavanje forme nije uspelo.'
      }
    })

    const submit = async () => {
      pageError.value = ''
      try {
        const res = await createExam({
          title: title.value,
          description: description.value,
          subject_id: subject_id.value,
          duration_minutes: duration_minutes.value,
          is_published: 0,
          open_at: open_at.value || null,
          close_at: close_at.value || null,
          exam_mode: exam_mode.value ? 1 : 0,
          show_correct_answers: show_correct_answers.value
        })

        router.push(`/exams/${res.data.exam_id}`)
      } catch (err) {
        console.error(err)
        pageError.value = err.response?.data?.error || 'Pravljenje testa nije uspelo.'
      }
    }

    return {
      title,
      description,
      subject_id,
      duration_minutes,
      allSubjects,
      teacherSubjects,
      profile,
      isTeacher,
      isAdmin,
      submit,
      open_at,
      close_at,
      exam_mode,
      show_correct_answers,
      pageError
    }
  }
}
</script>

<template>
  <div class="container py-4">
    <PageHeader title="Napravi test" />

    <div v-if="pageError" class="alert alert-danger">{{ pageError }}</div>

    <div class="card border-0 shadow-sm">
      <div class="card-body">
        <h5 class="section-title mb-3">
          <i class="fa-solid fa-circle-info me-2"></i>
          Osnovni podaci
        </h5>

        <div class="mb-3">
          <label class="form-label">
            <i class="fa-solid fa-heading me-1"></i>
            Naziv
          </label>
          <input v-model="title" class="form-control" />
        </div>

        <div v-if="isAdmin" class="mb-3">
          <label class="form-label">
            <i class="fa-solid fa-book me-1"></i>
            Predmet
          </label>
          <select v-model="subject_id" class="form-select">
            <option value="">Izaberi predmet</option>
            <option v-for="subject in allSubjects" :key="subject.id" :value="subject.id">
              {{ subject.name }}
            </option>
          </select>
        </div>

        <div v-if="isTeacher" class="mb-3">
          <label class="form-label">
            <i class="fa-solid fa-book me-1"></i>
            Predmet
          </label>
          <select v-model="subject_id" class="form-select">
            <option value="">Izaberi predmet</option>
            <option v-for="subject in teacherSubjects" :key="subject.id" :value="subject.id">
              {{ subject.name }}
            </option>
          </select>
          <small class="text-muted">
            Test možeš da napraviš samo za predmete koje predaješ.
          </small>
        </div>

        <div class="row">
          <div class="col-md-6 mb-3">
            <label class="form-label">
              <i class="fa-solid fa-clock me-1"></i>
              Trajanje (minuta)
            </label>
            <input v-model="duration_minutes" type="number" class="form-control" />
          </div>
        </div>

        <hr />

        <h5 class="section-title mb-3">
          <i class="fa-solid fa-calendar-days me-2"></i>
          Termin i režim
        </h5>

        <div class="row">
          <div class="col-md-6 mb-3">
            <label class="form-label">
              <i class="fa-solid fa-calendar-plus me-1"></i>
              Otvara se
            </label>
            <input v-model="open_at" type="datetime-local" class="form-control" />
          </div>

          <div class="col-md-6 mb-3">
            <label class="form-label">
              <i class="fa-solid fa-calendar-xmark me-1"></i>
              Zatvara se
            </label>
            <input v-model="close_at" type="datetime-local" class="form-control" />
          </div>
        </div>

        <div class="form-check mb-4">
          <input
            v-model="exam_mode"
            class="form-check-input"
            type="checkbox"
            id="examMode"
          />
          <label class="form-check-label" for="examMode">
            <i class="fa-solid fa-lock me-1"></i>
            Uključi ispitni režim
          </label>
        </div>

        <div class="form-check mb-4">
          <input
            v-model="show_correct_answers"
            class="form-check-input"
            type="checkbox"
            id="showCorrectAnswers"
          />
          <label class="form-check-label" for="showCorrectAnswers">
            <i class="fa-solid fa-eye me-1"></i>
            Studenti posle testa vide tačne odgovore
          </label>
          <div class="form-text">
            Prikazuju se u detalju rezultata tek kada se test zatvori (bez vremena zatvaranja: odmah posle predaje).
          </div>
        </div>

        <button class="btn btn-primary px-4" @click="submit">
          <i class="fa-solid fa-plus me-2"></i>
          Napravi test
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
</style>