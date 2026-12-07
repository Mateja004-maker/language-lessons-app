# CLAUDE.md — Sistem za onlajn testiranje (proširenje za Akademiju)

## Šta je ovo
Web aplikacija za onlajn testiranje, izvorno napravljena za školu jezika,
proširena za akademske predmete i AI funkcionalnosti: generisanje sličnih
pitanja (Anđa) i generisanje rešenja/objašnjenja (Andrej). Pregled za ljude je
u `README.md`, ponavljanje eksperimenta u `docs/PONAVLJANJE_EKSPERIMENTA.md` (pitanja)
i `docs/PONAVLJANJE_EKSPERIMENTA_OBJASNJENJA.md` (objašnjenja).

## Tehnologije
- Frontend: Vue 3 + Vite + Bootstrap (folder `frontend/`); `/api` se kroz Vite proxy prosleđuje na 127.0.0.1:5000
- Backend: Flask, glavni fajl `backend/app.py` (~5400 linija, bez blueprint podele).
  Pomoćni moduli: `ai_provider.py`, `prompt_templates.py`, `question_validation.py`,
  `generation_failures.py`, `question_similarity.py`, `edit_distance.py`, `agreement.py`,
  `question_programming.py` (provera programskog zadatka / referentnog odgovora, za uvoz i rutu),
  `explanation_*.py` i `code_executor.py` (Andrejev modul)
- Baza: MariaDB 10.4 (XAMPP), baza `language_learning`, pristup preko phpMyAdmin-a
  ili `mysql.exe` / `mysqldump.exe`; putanja zavisi od instalacije XAMPP-a (na primer
  `C:/xampp/mysql/bin` ili `D:/xampp/mysql/bin`). `sql_mode` nije strict.
- Auth: JWT (flask-jwt-extended); uloge ADMIN (1), TEACHER (2), STUDENT (3), dekorator `role_required`
- Konfiguracija: `backend/.env` (MYSQL_*, JWT_SECRET_KEY, *_API_KEY). Vrednosti se nikad ne ispisuju.
  `app` se importuje pre `ai_provider`, jer `app.py` učitava `.env`.

## Baza
- `db/schema.sql` je POTPUNA trenutna šema (28 tabela, sve migracije uračunate). Izvučena je
  iz stvarne baze 2026-10-08 i proverena na praznoj probnoj bazi (struktura identična).
  Ne sadrži podatke. `db/reference_data.sql` sadrži uloge i kriterijume ocenjivanja.
- `db/MIGRATIONS.md`: redosled migracija za staru bazu i postupak osvežavanja `schema.sql`.
- Pre svake izmene šeme proveriti stvarnu bazu (`SHOW CREATE TABLE` / `information_schema`)
  i napraviti backup VAN repozitorijuma (`../backup_*.sql`).
- Migracije se samo pišu, sa rollback-om u komentaru. Pokreću se tek uz potvrdu korisnika,
  tačno jednom: pre pokretanja proveriti da kolone ili tabele već ne postoje.
  Posle svake nove migracije osvežiti `schema.sql` (vidi `MIGRATIONS.md`).
- id-jevi u pravoj bazi ne moraju da odgovaraju `reference_data.sql` (kriterijumi pitanja su u pravoj
  bazi na id 17–24): migracije podataka ne navode id, a postojanje proveravaju po prirodnom ključu
  (npr. `applies_to` + `dimension_key`).
- Upiti samo za čitanje su u `db/queries/`.

## Jezik → predmet (stanje)
- Predmeti: `subjects` + many-to-many `teacher_subjects` / `student_subjects`;
  `get_user_subject_ids` / `user_has_subject` u app.py. Predmete korisniku dodeljuje samo ADMIN
  (`PUT /api/users/<id>/subjects`); `PUT /api/profile` ignoriše `subject_ids`.
- Testovi i pitanja pripadaju predmetu: `exams.subject_id`, `exam_questions.subject_id`
  (banka pitanja, `exam_id IS NULL`), oblasti u `areas`, a veza test ↔ pitanje ide preko `exam_test_questions`.
- Rad na testu: `POST /api/exams/<id>/start` pravi ili nastavlja `IN_PROGRESS` pokušaj, a rok
  (min(`started_at` + trajanje, `close_at`), + 2 min za predaju) računa baza. Predaja nastavlja taj pokušaj;
  bez `/start` radi stari tok. Napušten pokušaj posle roka zatvara se sa 0 poena (`close_expired_attempts`:
  `/start`, predaja i liste rezultata). Odgovori se do predaje čuvaju samo u `localStorage` studenta.
- Tačni odgovori posle testa: `exams.show_correct_answers` (migracija 23, podrazumevano 0); menja se pri
  pravljenju testa ili kroz `PUT /api/exams/<id>/show-correct-answers` (nastavnik predmeta / ADMIN).
  `GET /api/my-results/<id>` vraća `correct_answers` po pitanju samo ako je polje 1 i prošao je `close_at`
  (test bez `close_at`: odmah posle predaje).
- Objašnjenje nastavnika: `exam_questions.teacher_explanation` (migracija 24, NULL), za sve tipove pitanja, kroz
  `PUT /api/questions/<id>/teacher-explanation` (nastavnik predmeta / ADMIN, BEZ zaključavanja eksperimenta jer
  ne ulazi u prompt-ove ni run-ove). Student ga vidi samo u `GET /api/my-results/<id>`, odvojeno od AI objašnjenja.
- Otvorena pitanja u testu (migracija 25): vrsta pitanja iz podataka (`exam_question_kinds`: mc / open / programming,
  BEZ `detect_question_type`). Predaja prima neobavezni `text_answers` uz nepromenjen `answers`; upisan odgovor ima
  `answer_id` NULL i `graded_at` NULL dok ga nastavnik ne oceni (`GET /api/exams/<id>/grading`,
  `PUT /api/attempt-answers/<id>/grade`, ponovni zbir u `recompute_attempt_grading`). Pokušaj ostaje `COMPLETED`
  (od toga zavisi `student_completed_question` za AI objašnjenja), a `exam_attempts.needs_grading` = 1 znači
  "Čeka ocenu" (frontend: `services/resultStatus.js`).
- Faza 2 (migracija 26): ocena ima neobavezan `grader_comment` (student ga vidi u detalju rezultata tek posle ocene),
  `graded_by` i `graded_at` (menjaju se pri svakoj izmeni ocene). `GET .../grading` daje i `reference_solution` i
  `teacher_explanation` pitanja, a `?anonymous=1` skriva ime studenta ("Student N"). `question-stats` za otvorena pitanja
  daje `avg_points` i `points_distribution` (samo ocenjeni odgovori). `GET /api/grading/pending` = neocenjeni odgovori po
  testu (početna strana nastavnika). Uz "prikaži tačne odgovore" posle zatvaranja testa student dobija `reference_answer`
  otvorenog pitanja.
- Programski zadatak u testu: samo ako ima `reference_solution` (objavljivanje). Student šalje kod u `text_answers` i
  jezik u `answer_languages` (podrazumevano python; `exam_attempt_answers.answer_language`). Nastavnik može da pokrene
  Python kod nad test primerima (`POST /api/attempt-answers/<id>/run-tests`, `code_executor` se samo koristi; ništa se
  ne upisuje), a poene upisuje ručno. Kod studenta se ne pokreće automatski pri predaji (code_executor nije sandbox).
- Nasleđe škole jezika:
  - `languages`, `lessons.language_id`, `users.learning_language_id`
    (registracija, izmena i prikaz profila) i `exams.language_id` (više se ne upisuje).
  - Kreiranje testa još prima `language_id` kao rezervu za `subject_id`.
  - Lekcije pripadaju predmetu preko `lessons.subject_id` (migracije 19 i 20); filtriranje, detalj,
    izmena i brisanje proveravaju predmet korisnika. Frontend šalje `subject_id`;
    `lessons.language_id` je neobavezan (NULL) i rute ga primaju samo zbog starih zahteva
    (tada se koristi kao `subject_id`).
  - Lekcija može da ima oblast: `lessons.area_id` (migracija 21, FK na `areas`, ON DELETE SET NULL);
    backend proverava da oblast pripada predmetu lekcije.
- Predmete pravi ADMIN na stranici Upravljanje predmetima (`/admin/predmeti`; stara adresa
  `/admin/languages` preusmerava ovde): `POST /api/subjects`, `PUT /api/subjects/<id>` (naziv),
  `DELETE /api/subjects/<id>` (409 ako predmet nešto koristi). Glavni meni "Predmeti" (`/predmeti`)
  je posebna stranica za oblasti i banku pitanja.

## AI modul
- Provajderi: groq `openai/gpt-oss-20b`, gemini `gemini-3.6-flash`,
  openrouter `nvidia/nemotron-3-super-120b-a12b:free` (`ai_provider.DEFAULT_MODELS`).
  Mistral postoji u kodu, ali se ne dira i nije u eksperimentu.
- Promptovi su fajlovi u `backend/prompts/`, a verzija je u prvom redu `{# version: … #}`.
  - Aktivni: `mc-v3`, `open-v3` (jedno pitanje) i `set-v1` (skup pitanja).
  - Arhiva: `*_v2.txt`.
  - Andrej: `explanation_mode_a_v2` (arhiva `_v1`), `explanation_mode_b_v1` (programski zadatak sa test primerima),
    `explanation_mode_b_mc_v1` (MC u režimu B) i `explanation_mode_b_open_v1` (otvoreno pitanje bez test primera).
- Režim B bez mehaničke provere (`accuracy_check_passed` NULL): nastavnik ručno ocenjuje `tacnost_resenja`
  (0/1, `applies_to = 'explanation_open_b'`); ocena "netačno" dozvoljava samo odbacivanje.
- Nijedan generisan sadržaj ne ide automatski studentima: status `predlog` → slepi
  pregled nastavnika → `prihvaceno` / `prihvaceno_izmena` / `odbaceno`. Odobreno pitanje
  ide u banku, ne direktno u test.
- Slepi pregled: model se ne sme otkriti dok je predlog u statusu `predlog` / serija otvorena.
  Nastavnik bira težinu i Blumov nivo PRE nego što vidi oznake modela.
- Eksperiment:
  - referentni skup → evaluaciona serija → `backend/tools/run_experiment.py`
    (režimi `single` / `set`, `--dry-run`; za objašnjenja `--task explanation --explain-mode mode_a|mode_b`);
  - prvi i drugi ocenjivač (`evaluation_round` 1/2, `ai_label_evaluations`);
  - zatvaranje serije;
  - CSV izvoz `GET /api/evaluation-batches/<id>/export.csv` (ADMIN; korisnici samo kao HMAC heš);
  - analiza `backend/tools/analyze_experiment.py` (kapa, alfa, SVG grafikoni, samo stdlib;
    `tabela_tacnost.csv` za Režim B objašnjenja; `tabela_tacnost_rucna.csv` i
    `tabela_saglasnost_rucna.csv` za ručnu `tacnost_resenja`, van tabela skale 1–5).
- Tačka F (`retry_count` / `response_model` / `model_version`): za objašnjenja je urađena
  (`model_version` iz `EXPLANATION_MODEL_VERSIONS`, `retry_count` = broj ponavljanja, `attempts` − 1).
  Za pitanja je `model_version` iz istog rečnika (novi run-ovi; stari ostaju na redu sa NULL), a `retry_count`
  je i dalje 0 (pokušaji su u `params_used.attempts`). Tekst verzije mora da stane u `varchar(50)`.
  Kolona `response_model` ne postoji.
- Probni redovi (probe v3, gemini i set) su zabeleženi u `backend/probe_v3_ids.json`
  (gitignore). Ne brisati ih bez dogovora.

## Testovi (iz `backend/`, uz `PYTHONIOENCODING=utf-8`)
- `tests/test_*.py`: unit testovi, bez baze i mreže.
- `tests/verify_*.py`: integracioni testovi nad bazom iz `.env`, sa lažnim AI provajderom.
  Brišu privremene podatke i porede broj redova pre i posle.
- `tools/test_clean_db.py`: svi testovi na praznoj probnoj bazi (`*_test`, iz `schema.sql` + seed), koja se na kraju briše.
  Testovi ne smeju da pokreću nov Python proces koji importuje `app` (ponovo bi učitao `.env`, tj. pravu bazu).
- Pravi modeli se nikad ne pozivaju iz testova. Pravi pozivi idu samo uz izričitu potvrdu korisnika
  (npr. `tools/probe_v3.py --confirm`, `run_experiment.py` bez `--dry-run`).

## Pravila rada u ovom projektu
- Male izmene, čest commit, jasne poruke na srpskom bez dijakritika
- Pre veće izmene: prvo plan, pa tek kod
- Ne menjati postojeće rute/ponašanje bez izričitog dogovora
- Svaka izmena koja ne sme da promeni ponašanje mora se proveriti pre/posle na istom ulazu
- Prompt šabloni se čuvaju kao fajlovi u repozitorijumu, ne kao stringovi razbacani u kodu
- `main` se ne push-uje bez potvrde; feature grana tek kad se traži

## Komande
- Baza od nule: vidi `README.md` (`schema.sql` + `reference_data.sql`)
- Backend: `cd backend && venv\Scripts\activate && python app.py` ako postoji virtuelno okruženje (`venv`),
  inače `cd backend && python app.py` sistemskim Python-om
- Frontend: `cd frontend && npm run dev` (build: `npm run build`)
- Testovi: vidi `README.md`, odeljak 4
- Uvoz skupa pitanja (predmet, oblasti, MC/otvorena/programska pitanja, referentni skup) iz JSON-a:
  `python tools/import_question_set.py <fajl.json>` je probni rad, a upis tek uz `--apply` (prvo backup).
  Idempotentno (isti tekst u predmetu se preskače), a `reference_solution` mora da prođe sve test primere.
  Primer: `backend/tools/question_set_example.json`; uputstvo u `README.md` (odeljak 1).
  `--apply` nad pravom bazom samo uz potvrdu korisnika. Otvoreno pitanje može imati samo `reference_solution`
  (referentni odgovor, ne izvršava se).
- Kroz aplikaciju: `GET/PUT /api/questions/<id>/programming` (nastavnik predmeta / ADMIN, zaključavanja kao
  izmena pitanja, `dry_run` za proveru bez upisa); MC pitanje ne dobija programska polja (400). Upis zamenjuje
  `reference_solution` i sve test primere; menja ulaz Režima A/B, zato je pitanje iz eksperimenta zaključano (409).
