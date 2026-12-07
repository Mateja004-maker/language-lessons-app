-- Migracija 24: exam_questions dobija teacher_explanation (objašnjenje nastavnika uz pitanje).
-- Ne pokretati automatski - pokreće se ručno (phpMyAdmin ili mysql klijent).
-- Pre pokretanja napraviti backup van repozitorijuma.
--
-- - Opciono (NULL); postojeća pitanja ostaju bez objašnjenja.
-- - Upisuje ga nastavnik predmeta ili ADMIN (PUT /api/questions/<id>/teacher-explanation),
--   za sve tipove pitanja. Student ga vidi samo u detalju rezultata, posle predaje testa.
-- - Odvojeno je od AI objašnjenja (ai_generated_artifacts) i ne ulazi u prompt-ove,
--   run-ove ni analizu eksperimenta.
-- - Bezbedno za ponovno pokretanje (MariaDB 10.4: IF NOT EXISTS).

ALTER TABLE exam_questions
  ADD COLUMN IF NOT EXISTS teacher_explanation TEXT NULL DEFAULT NULL AFTER reference_solution;

-- Rollback (briše samo objašnjenja nastavnika; pitanja ostaju):
-- ALTER TABLE exam_questions DROP COLUMN teacher_explanation;
