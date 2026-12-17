import os, datetime as dt
from decimal import Decimal
import pymysql
from pymysql.cursors import DictCursor
from werkzeug.security import generate_password_hash
import config

try:
    from zoneinfo import ZoneInfo
    _TZ = ZoneInfo(config.TIMEZONE)
except Exception:  # tzdata missing (e.g. some Windows installs)
    _TZ = None


def now():
    return dt.datetime.now(_TZ).replace(tzinfo=None) if _TZ else dt.datetime.now()


def today():
    return now().date()


def stamp():
    return now().strftime("%Y-%m-%d %H:%M:%S")


REGISTRATION_DB = "org_registration_db"   # the Student Registration system's database


def connect():
    return MySQLConnection(pymysql.connect(
        host=config.DB_HOST, port=config.DB_PORT, user=config.DB_USER,
        password=config.DB_PASSWORD, database=config.DB_NAME, charset="utf8mb4",
        cursorclass=DictCursor, autocommit=False, connect_timeout=10))


class MySQLConnection:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, params=()):
        cursor = self.connection.cursor()
        cursor.execute(sql.replace("?", "%s"), params)
        return cursor

    def commit(self):
        self.connection.commit()

    def rollback(self):
        self.connection.rollback()

    def close(self):
        self.connection.close()


def _statements(sql):
    """Splits a .sql file into statements, following DELIMITER lines like phpMyAdmin does."""
    delimiter, current = ";", []
    for line in sql.splitlines():
        text = line.strip()
        if not text or text.startswith("--"):
            continue
        if text.upper().startswith("DELIMITER "):
            delimiter = text.split()[1]
            continue
        current.append(line)
        if text.endswith(delimiter):
            yield "\n".join(current).rstrip()[:-len(delimiter)]
            current = []


def init():
    """Creates or upgrades the tables, views and loan rules from utangpalweb_db.sql."""
    try:
        c = connect()
    except pymysql.err.OperationalError as e:
        raise SystemExit(f"Cannot open the MySQL database '{config.DB_NAME}'. Start MySQL in XAMPP and import "
                         f"utangpalweb_db.sql in phpMyAdmin first.\nDetails: {e.args[-1]}")
    if not c.execute("SELECT 1 FROM information_schema.views WHERE table_schema=? AND table_name='v_collected_fees'",
                     (REGISTRATION_DB,)).fetchone():
        raise SystemExit(f"The Student Registration database ({REGISTRATION_DB}) is missing or not updated yet.\n"
                         "Start the Student Registration system once (or import its database.sql), then start PautangPal again.")
    with open(os.path.join(config.BASE_DIR, "utangpalweb_db.sql"), encoding="utf-8") as f:
        for statement in _statements(f.read()):
            if not statement.upper().startswith(("CREATE DATABASE", "USE ")):
                c.connection.cursor().execute(statement)
    if not c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        c.execute("INSERT INTO users(username,password_hash,full_name) VALUES (?,?,?)",
                  ("admin", generate_password_hash("admin123"), "Administrator"))
    c.commit()
    c.close()


def rows(c, sql, *a):
    return [_normalize_row(r) for r in c.execute(sql, a).fetchall()]


def one(c, sql, *a):
    r = c.execute(sql, a).fetchone()
    return _normalize_row(r) if r else None


def scalar(c, sql, *a):
    r = c.execute(sql, a).fetchone()
    return next(iter(r.values())) if r else None


def _normalize_row(row):
    return {key: float(value) if isinstance(value, Decimal) else value for key, value in dict(row).items()}


def begin(c):
    c.execute("START TRANSACTION")


def add_status(r, today_=None):
    t = (today_ or today()).isoformat()
    r["status"] = "PAID" if r["balance"] <= 0 else ("OVERDUE" if r["due_date"] < t else "ACTIVE")
    return r


LOAN_COLS = "id,borrower_id,full_name,fund_name,principal,interest,total,paid,balance,due_date,next_interest_date,monthly_rate,purpose"


def loans(c, borrower_id=None):
    sql = f"SELECT {LOAN_COLS} FROM v_loans" + (" WHERE borrower_id=?" if borrower_id else "") + " ORDER BY due_date, id"
    return [add_status(r) for r in rows(c, sql, *([borrower_id] if borrower_id else []))]


def loan(c, loan_id):
    r = one(c, "SELECT * FROM v_loans WHERE id=?", loan_id)
    return add_status(r) if r else None


def funds(c):
    return rows(c, "SELECT id,source_type,name,description,total_amount,lent,collected,available "
                   "FROM v_funds ORDER BY source_type, name")


def org_fund(c, lock=False):
    """The collected org fees. lock=True makes other officers' new loans wait until this one is saved,
    so the same money cannot be lent twice."""
    if lock:
        c.execute("SELECT id FROM fund_sources WHERE source_type='ORG_FEES' FOR UPDATE").fetchall()
    return one(c, "SELECT * FROM v_funds WHERE source_type='ORG_FEES'")


def members(c):
    """All registered students, read live from the Student Registration system."""
    return rows(c, "SELECT registration_id,student_id,full_name,year_section,payment_status,can_borrow,email "
                   "FROM v_members ORDER BY full_name")


def member(c, registration_id):
    """One registered student. The record is locked until commit so its fee status cannot change meanwhile."""
    return one(c, f"SELECT id AS registration_id,student_id,full_name,year_section,payment_status "
                  f"FROM {REGISTRATION_DB}.registrations WHERE id=? FOR UPDATE", registration_id)


def borrower_for(c, m, email):
    """Returns the borrower id of a registered student, creating the record on the first loan."""
    bid = (scalar(c, "SELECT id FROM borrowers WHERE registration_id=?", m["registration_id"])
           or scalar(c, "SELECT id FROM borrowers WHERE registration_id IS NULL AND TRIM(student_no)=? ORDER BY id LIMIT 1",
                     m["student_id"]))
    if not bid:
        return c.execute("INSERT INTO borrowers(registration_id,student_no,full_name,course_year,email,created_at) "
                         "VALUES(?,?,?,?,?,?)", (m["registration_id"], m["student_id"], m["full_name"],
                                                 m["year_section"], email, stamp())).lastrowid
    c.execute("UPDATE borrowers SET registration_id=?,student_no=?,full_name=?,course_year=?,email=COALESCE(NULLIF(?,''),email) "
              "WHERE id=?", (m["registration_id"], m["student_id"], m["full_name"], m["year_section"], email, bid))
    return bid


def log_notif(c, loan_id, type_, status):
    c.execute("INSERT INTO notifications(loan_id,type,channel,status,sent_at) VALUES(?,?,?,?,?)",
              (loan_id, type_, "EMAIL", status, stamp()))
    c.commit()
