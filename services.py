"""Interest engine, reminders and Gmail sender (ports of InterestEngine, Reminder, Notifier)."""
import calendar, datetime as dt, smtplib
from email.message import EmailMessage
from email.utils import formataddr
import config, db


def php(x):
    return f"PHP {float(x or 0):,.2f}"


def add_months(d, n=1):
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


# ---------------- email ----------------
def send_email(to, subject, body):
    if not config.MAIL_USER or not config.MAIL_APP_PASSWORD:
        raise RuntimeError("Gmail is not set up (see config.ini)")
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = formataddr(("PautangPal", config.MAIL_USER)), to, subject
    m.set_content(body)
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as s:
        s.starttls()
        s.login(config.MAIL_USER, config.MAIL_APP_PASSWORD)
        s.send_message(m)


def _send(c, loan_id, type_, name, email, subject, msg):
    if not email or not email.strip():
        return False, f"{name}: no email address on file."
    try:
        send_email(email.strip(), subject, msg)
        db.log_notif(c, loan_id, type_, "SENT")
        return True, f"{name}: Gmail OK"
    except Exception as e:
        db.log_notif(c, loan_id, type_, "FAILED")
        return False, f"{name}: Gmail FAILED ({e})"


# ---------------- reminders ----------------
def draft(c, loan_id):
    r = db.loan(c, loan_id)
    if not r or r["balance"] <= 0:
        return None
    when = f"is now overdue (due date: {r['due_date']})" if r["status"] == "OVERDUE" else f"is due on {r['due_date']}"
    return (f"Dear {r['full_name']},\n\nThis is a reminder from PautangPal (JPCS-OCC) that your outstanding "
            f"loan balance of {php(r['balance'])} {when}.\n\nPlease settle your payment with a JPCS-OCC officer. "
            f"Thank you.\n\nRegards,\nPautangPal - JPCS-OCC")


def notify_loan(c, loan_id, type_="MANUAL"):
    r = db.loan(c, loan_id)
    if not r:
        return False, "Loan not found."
    msg = draft(c, loan_id)
    if msg is None:
        return False, f"{r['full_name']}: loan is fully paid."
    return _send(c, loan_id, type_, r["full_name"], r["email"], "PautangPal - Payment Reminder", msg)


def remindable(c, days):
    limit = (db.today() + dt.timedelta(days=days)).isoformat()
    td = db.today().isoformat()
    ids = []
    for r in db.rows(c, "SELECT id,balance FROM v_loans WHERE due_date<=?", limit):
        if r["balance"] <= 0:
            continue
        sent = db.scalar(c, "SELECT COUNT(*) AS count FROM notifications WHERE loan_id=? AND type='DUE_REMINDER' "
                            "AND status='SENT' AND substr(sent_at,1,10)=?", r["id"], td)
        failed = db.scalar(c, "SELECT COUNT(*) AS count FROM notifications WHERE loan_id=? AND type='DUE_REMINDER' "
                              "AND status='FAILED' AND substr(sent_at,1,10)=?", r["id"], td)
        if not sent and failed < 3:
            ids.append(r["id"])
    return ids


def run_reminders(c):
    n = 0
    for lid in remindable(c, config.REMIND_DAYS):
        ok, _ = notify_loan(c, lid, "DUE_REMINDER")
        n += 1 if ok else 0
    return n


def interest_applied(c, loan_id, amount, months, rate):
    r = db.loan(c, loan_id)
    if not r:
        return
    pct = int(rate) if rate == int(rate) else rate
    msg = (f"Dear {r['full_name']},\n\nA {pct}% monthly interest charge of {php(amount)}"
           f"{f' (covering {months} months)' if months > 1 else ''} has been applied to your loan with JPCS-OCC. "
           f"Your new balance is {php(r['balance'])}.\n\nPlease settle your payment as soon as possible to avoid "
           f"further interest.\n\nRegards,\nPautangPal - JPCS-OCC")
    _send(c, loan_id, "INTEREST", r["full_name"], r["email"], "PautangPal - Interest Applied", msg)


# ---------------- monthly interest ----------------
def charge_interest(c, loan_id, expected, amount, rate, before):
    """Advance next_interest_date + record the charge in ONE transaction.
    Returns False if someone else already applied it (prevents double interest)."""
    try:
        db.begin(c)
        cur = c.execute("UPDATE loans SET next_interest_date=? WHERE id=? AND next_interest_date=?",
                        (add_months(dt.date.fromisoformat(expected)).isoformat(), loan_id, expected))
        if cur.rowcount != 1:
            c.rollback()
            return False
        c.execute("INSERT INTO interest_charges(loan_id,amount,rate,balance_before,applied_on) VALUES(?,?,?,?,?)",
                  (loan_id, amount, rate, before, expected))
        c.commit()
        return True
    except Exception:
        c.rollback()
        raise


def run_interest(c):
    """Compound monthly interest on unpaid balance; catches up missed months. Returns loans charged."""
    td = db.today().isoformat()
    charged = 0
    for r in db.rows(c, "SELECT id FROM v_loans WHERE balance>0 AND next_interest_date<=?", td):
        lid, total, months, rate = r["id"], 0.0, 0, 0.0
        for _ in range(60):
            li = db.one(c, "SELECT balance,monthly_rate,next_interest_date FROM v_loans "
                           "WHERE id=? AND balance>0 AND next_interest_date<=?", lid, td)
            if not li:
                break
            rate = li["monthly_rate"]
            amt = round(li["balance"] * rate) / 100.0   # balance * rate%, rounded to centavos
            if not charge_interest(c, lid, li["next_interest_date"], amt, rate, li["balance"]):
                break
            total += amt
            months += 1
        if months:
            charged += 1
            interest_applied(c, lid, total, months, rate)
    return charged
