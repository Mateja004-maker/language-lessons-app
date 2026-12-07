-- Migracija 23: exams dobija show_correct_answers (student posle testa vidi tačne odgovore).
-- Ne pokretati automatski - pokreće se ručno (phpMyAdmin ili mysql klijent).
-- Pre pokretanja napraviti backup van repozitorijuma.
--
-- - 0 (podrazumevano) = kao do sada: student u detalju rezultata vidi samo svoj
--   odgovor i tačno/netačno. Postojeći testovi dobijaju 0.
-- - 1 = posle predaje student vidi i tačne odgovore, ali tek kada prođe close_at
--   testa (test bez close_at: odmah posle predaje). To proverava backend.
-- - Polje podešava nastavnik predmeta ili ADMIN: pri pravljenju testa ili kroz
--   PUT /api/exams/<id>/show-correct-answers.
-- - Bezbedno za ponovno pokretanje (MariaDB 10.4: IF NOT EXISTS).

ALTER TABLE exams
  ADD COLUMN IF NOT EXISTS show_correct_answers TINYINT(1) NOT NULL DEFAULT 0 AFTER exam_mode;

-- Rollback (briše samo ovo podešavanje; ostali podaci testa ostaju):
-- ALTER TABLE exams DROP COLUMN show_correct_answers;
