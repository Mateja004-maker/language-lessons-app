-- Migracija 25: otvorena pitanja u testu (student kuca odgovor, nastavnik ga rucno ocenjuje).
-- Ne pokretati automatski - pokrece se rucno (phpMyAdmin ili mysql klijent).
-- Pre pokretanja napraviti backup van repozitorijuma.
--
-- - exam_attempt_answers.answer_id postaje NULL-dozvoljen (strani kljuc na exam_answers ostaje):
--   tekstualni odgovor nema izabran ponudjeni odgovor.
-- - exam_attempt_answers.answer_text: tekst koji je student uneo (samo za pitanja bez ponudjenih odgovora).
-- - exam_attempt_answers.graded_at: kada je nastavnik ocenio tekstualni odgovor; NULL = ceka ocenu.
--   Za odgovore sa ponudjenim odgovorima ostaje NULL (boduju se odmah pri predaji, kao i do sada).
-- - exam_attempts.needs_grading: 1 dok bar jedan tekstualni odgovor tog pokusaja ceka ocenu.
--   Status pokusaja ostaje COMPLETED (od njega zavisi i studentski pristup AI objasnjenjima).
-- - Postojeci redovi: answer_id ostaje kakav jeste, nove kolone su NULL / 0.
-- - Bezbedno za ponovno pokretanje (MariaDB 10.4: IF NOT EXISTS; MODIFY je idempotentan).

ALTER TABLE exam_attempt_answers
  MODIFY COLUMN answer_id BIGINT(20) UNSIGNED NULL DEFAULT NULL;

ALTER TABLE exam_attempt_answers
  ADD COLUMN IF NOT EXISTS answer_text TEXT NULL DEFAULT NULL AFTER answer_id;

ALTER TABLE exam_attempt_answers
  ADD COLUMN IF NOT EXISTS graded_at TIMESTAMP NULL DEFAULT NULL AFTER points_awarded;

ALTER TABLE exam_attempts
  ADD COLUMN IF NOT EXISTS needs_grading TINYINT(1) NOT NULL DEFAULT 0 AFTER status;

-- Rollback (samo ako u bazi NEMA tekstualnih odgovora, tj. nijednog reda sa answer_id IS NULL;
-- proveriti: SELECT COUNT(*) FROM exam_attempt_answers WHERE answer_id IS NULL;):
-- ALTER TABLE exam_attempts DROP COLUMN needs_grading;
-- ALTER TABLE exam_attempt_answers DROP COLUMN graded_at;
-- ALTER TABLE exam_attempt_answers DROP COLUMN answer_text;
-- ALTER TABLE exam_attempt_answers MODIFY COLUMN answer_id BIGINT(20) UNSIGNED NOT NULL;
