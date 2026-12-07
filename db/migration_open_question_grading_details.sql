-- Migracija 26: otvorena pitanja u testu, faza 2 (komentar i autor ocene, jezik programskog odgovora).
-- Ne pokretati automatski - pokrece se rucno (phpMyAdmin ili mysql klijent).
-- Pre pokretanja napraviti backup van repozitorijuma.
--
-- - exam_attempt_answers.grader_comment: komentar nastavnika uz rucnu ocenu; student ga vidi
--   u detalju rezultata. NULL = bez komentara.
-- - exam_attempt_answers.graded_by: ko je poslednji upisao ili izmenio rucnu ocenu
--   (FK na users, ON DELETE SET NULL - brisanje nastavnika ne brise ocenu).
--   graded_at (migracija 25) se pri svakoj izmeni ocene pomera na NOW().
-- - exam_attempt_answers.answer_language: jezik koda za odgovor na programski zadatak
--   ('python', 'c', 'cpp', 'java', 'csharp', 'javascript', 'drugo'); test primeri se
--   pokrecu samo za 'python'. Za MC i otvorena pitanja ostaje NULL.
-- - Postojeci redovi: nove kolone su NULL (stare ocene nemaju zabelezenog autora).
-- - Bezbedno za ponovno pokretanje (MariaDB 10.4: IF NOT EXISTS).

ALTER TABLE exam_attempt_answers
  ADD COLUMN IF NOT EXISTS answer_language VARCHAR(20) NULL DEFAULT NULL AFTER answer_text;

ALTER TABLE exam_attempt_answers
  ADD COLUMN IF NOT EXISTS grader_comment TEXT NULL DEFAULT NULL AFTER graded_at;

ALTER TABLE exam_attempt_answers
  ADD COLUMN IF NOT EXISTS graded_by BIGINT(20) UNSIGNED NULL DEFAULT NULL AFTER grader_comment;

ALTER TABLE exam_attempt_answers
  ADD CONSTRAINT `fk_exam_attempt_answers_graded_by` FOREIGN KEY IF NOT EXISTS (graded_by)
  REFERENCES users (id) ON DELETE SET NULL;

-- Rollback (brise komentare, autore ocena i jezik programskih odgovora; poeni i graded_at ostaju):
-- ALTER TABLE exam_attempt_answers DROP FOREIGN KEY fk_exam_attempt_answers_graded_by;
-- ALTER TABLE exam_attempt_answers DROP INDEX fk_exam_attempt_answers_graded_by;
-- ALTER TABLE exam_attempt_answers DROP COLUMN graded_by;
-- ALTER TABLE exam_attempt_answers DROP COLUMN grader_comment;
-- ALTER TABLE exam_attempt_answers DROP COLUMN answer_language;
