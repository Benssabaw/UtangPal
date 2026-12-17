-- PautangPal database (MySQL / MariaDB), linked to the Student Registration database.
-- Import this file in phpMyAdmin AFTER student_org_registration/database.sql:
-- both databases must be on the same MySQL server.
-- Safe to import again: existing loans, payments and users stay, only what is missing is added.
--
-- How the two databases are connected:
--   borrowers.registration_id  ->  org_registration_db.registrations.id (foreign key)
--   v_funds    the loan fund = fees collected in org_registration_db (v_collected_fees)
--   v_members  every registered student and whether the org fee is paid
--   trg_loans_before_insert  refuses a loan if the student is not registered, has not
--                            paid the org fee, or the collected fees are not enough

CREATE DATABASE IF NOT EXISTS utangpalweb_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE utangpalweb_db;

CREATE TABLE IF NOT EXISTS users (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(100) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  full_name VARCHAR(150) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Students who have borrowed. registration_id is the link to the Student Registration system.
CREATE TABLE IF NOT EXISTS borrowers (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  registration_id INT,
  student_no VARCHAR(30),
  full_name VARCHAR(100) NOT NULL,
  course_year VARCHAR(50),
  email VARCHAR(120),
  created_at VARCHAR(19),
  INDEX idx_borrowers_full_name (full_name),
  UNIQUE KEY uq_borrowers_registration (registration_id),
  CONSTRAINT fk_borrowers_registration FOREIGN KEY (registration_id) REFERENCES org_registration_db.registrations(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ORG_FEES = the collected org fees; its amount is always read from the Student Registration system.
-- MANUAL   = sources typed in before the systems were linked; kept for their old loans only.
CREATE TABLE IF NOT EXISTS fund_sources (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  source_type ENUM('ORG_FEES','MANUAL') NOT NULL DEFAULT 'MANUAL',
  name VARCHAR(100) NOT NULL,
  description VARCHAR(200),
  total_amount DECIMAL(12,2) NOT NULL DEFAULT 0.00,
  created_at VARCHAR(19),
  INDEX idx_fund_sources_name (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS loans (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  borrower_id BIGINT UNSIGNED NOT NULL,
  fund_id BIGINT UNSIGNED NOT NULL,
  amount DECIMAL(12,2) NOT NULL,
  monthly_rate DECIMAL(7,4) NOT NULL DEFAULT 5.0000,
  date_lent CHAR(10) NOT NULL,
  due_date CHAR(10) NOT NULL,
  next_interest_date CHAR(10) NOT NULL,
  purpose VARCHAR(200),
  INDEX idx_loans_borrower (borrower_id),
  INDEX idx_loans_fund (fund_id),
  INDEX idx_loans_due_date (due_date),
  INDEX idx_loans_next_interest_date (next_interest_date),
  CONSTRAINT fk_loans_borrower FOREIGN KEY (borrower_id) REFERENCES borrowers(id) ON DELETE CASCADE,
  CONSTRAINT fk_loans_fund FOREIGN KEY (fund_id) REFERENCES fund_sources(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS interest_charges (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  loan_id BIGINT UNSIGNED NOT NULL,
  amount DECIMAL(12,2) NOT NULL,
  rate DECIMAL(7,4) NOT NULL,
  balance_before DECIMAL(12,2) NOT NULL,
  applied_on CHAR(10) NOT NULL,
  INDEX idx_interest_charges_loan (loan_id),
  CONSTRAINT fk_interest_charges_loan FOREIGN KEY (loan_id) REFERENCES loans(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS payments (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  loan_id BIGINT UNSIGNED NOT NULL,
  amount DECIMAL(12,2) NOT NULL,
  method VARCHAR(10) NOT NULL,
  reference VARCHAR(100),
  verified TINYINT(1) NOT NULL DEFAULT 0,
  recorded_by VARCHAR(100),
  paid_at VARCHAR(19),
  INDEX idx_payments_loan (loan_id),
  CONSTRAINT fk_payments_loan FOREIGN KEY (loan_id) REFERENCES loans(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS notifications (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  loan_id BIGINT UNSIGNED NOT NULL,
  type VARCHAR(30) NOT NULL,
  channel VARCHAR(20) NOT NULL,
  status VARCHAR(20) NOT NULL,
  sent_at VARCHAR(19),
  INDEX idx_notifications_loan_type (loan_id, type),
  CONSTRAINT fk_notifications_loan FOREIGN KEY (loan_id) REFERENCES loans(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- Upgrade: add the link columns to tables made by an older version
-- ---------------------------------------------------------------------
SET @ddl = IF((SELECT COUNT(*) FROM information_schema.columns
               WHERE table_schema = DATABASE() AND table_name = 'borrowers' AND column_name = 'registration_id') = 0,
  'ALTER TABLE borrowers
     ADD COLUMN registration_id INT AFTER id,
     ADD UNIQUE KEY uq_borrowers_registration (registration_id),
     ADD CONSTRAINT fk_borrowers_registration FOREIGN KEY (registration_id) REFERENCES org_registration_db.registrations(id)',
  'DO 0');
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @ddl = IF((SELECT COUNT(*) FROM information_schema.columns
               WHERE table_schema = DATABASE() AND table_name = 'fund_sources' AND column_name = 'source_type') = 0,
  'ALTER TABLE fund_sources ADD COLUMN source_type ENUM(''ORG_FEES'',''MANUAL'') NOT NULL DEFAULT ''MANUAL'' AFTER id',
  'DO 0');
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

-- Link borrowers who already have loans to their registration, matched by Student ID.
UPDATE borrowers b
JOIN (
  SELECT r.id AS registration_id, MIN(old.id) AS borrower_id
  FROM borrowers old
  JOIN org_registration_db.registrations r ON r.student_id = TRIM(old.student_no)
  WHERE old.registration_id IS NULL
    AND EXISTS (SELECT 1 FROM loans l WHERE l.borrower_id = old.id)
    AND NOT EXISTS (SELECT 1 FROM borrowers linked WHERE linked.registration_id = r.id)
  GROUP BY r.id
) m ON m.borrower_id = b.id
SET b.registration_id = m.registration_id;

-- The one fund source that new loans come from.
INSERT INTO fund_sources (source_type, name, created_at)
SELECT 'ORG_FEES', 'JPCS Organization Fees', LEFT(NOW(), 19) FROM DUAL
WHERE NOT EXISTS (SELECT 1 FROM fund_sources WHERE source_type = 'ORG_FEES');

-- ---------------------------------------------------------------------
-- Views
-- ---------------------------------------------------------------------
-- Every registered student, read live from the Student Registration system.
CREATE OR REPLACE VIEW v_members AS
SELECT r.id AS registration_id, r.student_id, r.full_name, r.year_section, r.org_fee, r.payment_status,
  r.payment_status = 'Paid' AS can_borrow, b.id AS borrower_id, b.email
FROM org_registration_db.registrations r
LEFT JOIN borrowers b ON b.registration_id = r.id;

-- Balance = principal + all interest charges - all payments (always recalculated).
CREATE OR REPLACE VIEW v_loans AS
SELECT l.id, l.borrower_id, COALESCE(r.full_name, b.full_name) AS full_name, b.email, l.fund_id, f.name AS fund_name,
  l.amount AS principal, l.monthly_rate, l.date_lent, l.due_date, l.next_interest_date, l.purpose,
  ROUND(COALESCE(i.interest, 0), 2) AS interest,
  ROUND(l.amount + COALESCE(i.interest, 0), 2) AS total,
  ROUND(COALESCE(p.paid, 0), 2) AS paid,
  ROUND(l.amount + COALESCE(i.interest, 0) - COALESCE(p.paid, 0), 2) AS balance
FROM loans l
JOIN borrowers b ON b.id = l.borrower_id
LEFT JOIN org_registration_db.registrations r ON r.id = b.registration_id
JOIN fund_sources f ON f.id = l.fund_id
LEFT JOIN (
  SELECT loan_id, SUM(amount) AS interest FROM interest_charges GROUP BY loan_id
) i ON i.loan_id = l.id
LEFT JOIN (
  SELECT loan_id, SUM(amount) AS paid FROM payments GROUP BY loan_id
) p ON p.loan_id = l.id;

-- Available = collected fees - lent out + loan payments received.
CREATE OR REPLACE VIEW v_funds AS
SELECT t.id, t.source_type, t.name, t.description, t.total_amount, t.lent, t.collected,
  t.total_amount - t.lent + t.collected AS available
FROM (
  SELECT f.id, f.source_type, f.name,
    IF(f.source_type = 'ORG_FEES',
       CONCAT('Org fees paid by ', fees.paid_members, ' registered student(s)'),
       CONCAT_WS(' - ', 'Old source, closed to new loans', NULLIF(f.description, ''))) AS description,
    IF(f.source_type = 'ORG_FEES', fees.total_collected, f.total_amount) AS total_amount,
    COALESCE((SELECT SUM(l.amount) FROM loans l WHERE l.fund_id = f.id), 0) AS lent,
    COALESCE((SELECT SUM(p.amount) FROM payments p JOIN loans l ON l.id = p.loan_id WHERE l.fund_id = f.id), 0) AS collected
  FROM fund_sources f
  CROSS JOIN org_registration_db.v_collected_fees fees
) t;

-- ---------------------------------------------------------------------
-- Loan rules, enforced by the database itself (also when a row is added in phpMyAdmin)
-- ---------------------------------------------------------------------
DROP TRIGGER IF EXISTS trg_loans_before_insert;

DELIMITER $$
CREATE TRIGGER trg_loans_before_insert BEFORE INSERT ON loans
FOR EACH ROW
BEGIN
  DECLARE fee_status VARCHAR(10);
  DECLARE fund_type VARCHAR(10);
  DECLARE fund_available DECIMAL(12,2);

  SET fee_status = (SELECT payment_status FROM v_members WHERE borrower_id = NEW.borrower_id);
  SET fund_type = (SELECT source_type FROM fund_sources WHERE id = NEW.fund_id);
  SET fund_available = (SELECT available FROM v_funds WHERE id = NEW.fund_id);

  IF fee_status IS NULL THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Only students registered in the Student Registration system can borrow.';
  ELSEIF fee_status <> 'Paid' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'This student has not paid the org fee yet, so a loan is not allowed.';
  ELSEIF fund_type IS NULL OR fund_type <> 'ORG_FEES' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'New loans can only come from the collected org fees.';
  ELSEIF NEW.amount > fund_available THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Insufficient funds: the collected org fees are not enough for this loan.';
  END IF;
END$$
DELIMITER ;
