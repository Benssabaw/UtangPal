import os, re, secrets, threading, time, datetime as dt
import pymysql
from flask import Flask, g, jsonify, request, session, send_from_directory
from werkzeug.security import check_password_hash, generate_password_hash
import config, db, services

app = Flask(__name__, static_folder="static", static_url_path="/static")
_key = os.path.join(config.BASE_DIR, "data", "secret.key")
os.makedirs(os.path.dirname(_key), exist_ok=True)
if not os.path.exists(_key):
    with open(_key, "w") as f:
        f.write(secrets.token_hex(32))
app.secret_key = open(_key).read().strip()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=dt.timedelta(hours=12), MAX_CONTENT_LENGTH=1_000_000)
db.init()


# ---------------- plumbing ----------------
class ApiError(Exception):
    def __init__(self, msg, code=400):
        self.msg, self.code = msg, code


@app.errorhandler(ApiError)
def _api_error(e):
    return jsonify(error=e.msg), e.code


@app.errorhandler(Exception)
def _unexpected(e):
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return jsonify(error=e.description), e.code
    app.logger.exception(e)
    return jsonify(error="Server error. Please try again."), 500


def conn():
    if "db" not in g:
        g.db = db.connect()
    return g.db


@app.teardown_appcontext
def _close(_):
    c = g.pop("db", None)
    if c:
        c.close()


@app.before_request
def _guard():
    if not request.path.startswith("/api/"):
        return
    if request.method != "GET" and request.headers.get("X-Requested-With") != "UtangPal":   # CSRF guard
        raise ApiError("Bad request.", 400)
    if request.endpoint not in ("login", "me") and "user" not in session:
        raise ApiError("Please log in.", 401)


@app.after_request
def _headers(r):
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'"
    if request.path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    return r


def body():
    return request.get_json(silent=True) or {}


def text(d, k, maxlen=200, required=False, label=None):
    v = str(d.get(k) or "").strip()
    if required and not v:
        raise ApiError(f"{label or k} is required.")
    if len(v) > maxlen:
        raise ApiError(f"{label or k} is too long.")
    return v


def money(v):
    t = str(v if v is not None else "").strip().replace(",", "")
    if not re.fullmatch(r"\d+(\.\d{1,2})?", t) or float(t) <= 0:
        raise ApiError("Enter a valid amount greater than 0.")
    return round(float(t), 2)


# ---------------- pages ----------------
@app.route("/")
def index():
    return send_from_directory("static", "index.html")


# ---------------- auth ----------------
_fails = {}   # ip -> (count, locked_until)


@app.post("/api/login")
def login():
    d, ip = body(), request.remote_addr
    cnt, until = _fails.get(ip, (0, 0))
    if until > time.time():
        raise ApiError("Too many attempts. Try again in a few minutes.", 429)
    u = db.one(conn(), "SELECT * FROM users WHERE username=?", str(d.get("username", "")).strip())
    if not u or not check_password_hash(u["password_hash"], str(d.get("password", ""))):
        cnt += 1
        _fails[ip] = (cnt, time.time() + 300 if cnt >= 5 else 0)
        raise ApiError("Incorrect username or password.", 401)
    _fails.pop(ip, None)
    session.clear()
    session.permanent = True
    session["user"] = u["username"]
    return jsonify(user=u["username"], full_name=u["full_name"])


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/me")
def me():
    if "user" not in session:
        return jsonify(user=None)
    return jsonify(user=session["user"], remind_days=config.REMIND_DAYS, rate=config.MONTHLY_RATE,
                   mail_ready=bool(config.MAIL_USER and config.MAIL_APP_PASSWORD))


@app.post("/api/password")
def change_password():
    d = body()
    new = str(d.get("new_password", ""))
    if len(new) < 8:
        raise ApiError("Password must be at least 8 characters.")
    if new != str(d.get("confirm", "")):
        raise ApiError("The new passwords do not match.")
    c = conn()
    u = db.one(c, "SELECT * FROM users WHERE username=?", session["user"])
    if not u or not check_password_hash(u["password_hash"], str(d.get("old_password", ""))):
        raise ApiError("The current password is incorrect.")
    c.execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(new), u["id"]))
    c.commit()
    return jsonify(ok=True)


# ---------------- dashboard ----------------
@app.get("/api/dashboard")
def dashboard():
    c = conn()
    ls = db.loans(c)
    fund = db.org_fund(c)
    coll = round(sum(l["paid"] for l in ls), 2)
    td = db.today()
    soon = []
    for l in ls:
        left = (dt.date.fromisoformat(l["due_date"]) - td).days
        if l["balance"] > 0 and 0 <= left <= config.REMIND_DAYS:
            soon.append({**l, "days_left": left})
    return jsonify(
        stats=dict(total_fund=fund["total_amount"], available=fund["available"],
                   outstanding=round(sum(l["balance"] for l in ls if l["balance"] > 0), 2),
                   overdue=round(sum(l["balance"] for l in ls if l["status"] == "OVERDUE"), 2), collected=coll),
        due_soon=soon, overdue=[l for l in ls if l["status"] == "OVERDUE"], remind_days=config.REMIND_DAYS)


# ---------------- members (Student Registration system) ----------------
@app.get("/api/members")
def members():
    return jsonify(db.members(conn()))


# ---------------- funds ----------------
@app.get("/api/funds")
def funds():
    return jsonify(db.funds(conn()))


@app.delete("/api/funds/<int:fid>")
def del_fund(fid):
    c = conn()
    if db.scalar(c, "SELECT source_type FROM fund_sources WHERE id=?", fid) == "ORG_FEES":
        raise ApiError("Cannot delete: this fund comes from the Student Registration system.")
    if c.execute("SELECT 1 FROM loans WHERE fund_id=? LIMIT 1", (fid,)).fetchone():
        raise ApiError("Cannot delete: loans were issued from this fund source.")
    c.execute("DELETE FROM fund_sources WHERE id=?", (fid,))
    c.commit()
    return jsonify(ok=True)


# ---------------- loans ----------------
@app.get("/api/loans")
def loans():
    b = request.args.get("borrower_id", type=int)
    return jsonify(db.loans(conn(), b))


EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


@app.post("/api/loans")
def add_loan():
    d, c = body(), conn()
    try:
        rid = int(d.get("registration_id"))
    except (TypeError, ValueError):
        raise ApiError("Choose a registered student.")
    amt = money(d.get("amount"))
    try:
        due = dt.date.fromisoformat(str(d.get("due_date", "")).strip())
    except ValueError:
        raise ApiError("Due date must be in yyyy-mm-dd format.")
    td = db.today()
    if due < td:
        raise ApiError("The due date has already passed.")
    email, purpose = text(d, "email", 120), text(d, "purpose", 200)
    if email and not EMAIL_RE.fullmatch(email):
        raise ApiError("Invalid email format.")
    db.begin(c)   # nothing is saved unless every check passes
    fund = db.org_fund(c, lock=True)
    m = db.member(c, rid)
    if not m:
        raise ApiError("Only students registered in the Student Registration system can borrow.")
    if m["payment_status"] != "Paid":
        raise ApiError(f"{m['full_name']} has not paid the org fee yet, so a loan is not allowed.")
    if amt > fund["available"]:
        raise ApiError(f"Insufficient funds. Available from org fees: {services.php(fund['available'])}")
    try:
        c.execute("INSERT INTO loans(borrower_id,fund_id,amount,monthly_rate,date_lent,due_date,next_interest_date,purpose) "
                  "VALUES(?,?,?,?,?,?,?,?)", (db.borrower_for(c, m, email), fund["id"], amt, config.MONTHLY_RATE,
                                              td.isoformat(), due.isoformat(), services.add_months(td).isoformat(), purpose))
    except pymysql.MySQLError as e:
        if e.args[0] == 1644:   # refused by the trg_loans_before_insert trigger
            raise ApiError(e.args[1])
        raise
    c.commit()
    return jsonify(ok=True)


@app.get("/api/loans/<int:lid>/message")
def loan_message(lid):
    m = services.draft(conn(), lid)
    if m is None:
        raise ApiError("This loan is already fully paid.")
    return jsonify(message=m)


@app.post("/api/loans/<int:lid>/notify")
def loan_notify(lid):
    ok, msg = services.notify_loan(conn(), lid, "MANUAL")
    return jsonify(ok=ok, message=msg)


# ---------------- payments ----------------
@app.get("/api/payments")
def payments():
    return jsonify(db.rows(conn(), """SELECT p.id,l.full_name,p.amount,p.method,p.reference,
        CASE p.verified WHEN 1 THEN 'YES' ELSE 'NO' END AS verified,p.recorded_by,p.paid_at
        FROM payments p JOIN v_loans l ON l.id=p.loan_id ORDER BY p.id DESC"""))


@app.post("/api/payments")
def add_payment():
    d, c = body(), conn()
    l = db.loan(c, d.get("loan_id"))
    if not l:
        raise ApiError("Loan not found.")
    if l["balance"] <= 0:
        raise ApiError("This loan is already fully paid.")
    amt = money(d.get("amount"))
    if amt > l["balance"] + 0.005:
        raise ApiError(f"The amount exceeds the balance ({services.php(l['balance'])}).")
    method = str(d.get("method", "CASH")).upper()
    if method not in ("CASH", "GCASH"):
        raise ApiError("Invalid payment method.")
    ref, ok = text(d, "reference", 100), bool(d.get("verified"))
    if method == "GCASH":
        if not ref:
            raise ApiError("GCash reference number is required.")
        if not ok:
            raise ApiError("Verify the GCash receipt first, then tick 'Verified'.")
    c.execute("INSERT INTO payments(loan_id,amount,method,reference,verified,recorded_by,paid_at) VALUES(?,?,?,?,?,?,?)",
              (l["id"], amt, method, ref, int(ok), session["user"], db.stamp()))
    c.commit()
    return jsonify(ok=True)


@app.delete("/api/payments/<int:pid>")
def del_payment(pid):
    c = conn()
    c.execute("DELETE FROM payments WHERE id=?", (pid,))
    c.commit()
    return jsonify(ok=True)


# ---------------- logs ----------------
@app.get("/api/interest")
def interest_log():
    return jsonify(db.rows(conn(), """SELECT c.id,l.full_name,c.applied_on,c.balance_before,c.rate,c.amount
        FROM interest_charges c JOIN v_loans l ON l.id=c.loan_id ORDER BY c.id DESC"""))


@app.get("/api/notifications")
def notifications():
    return jsonify(db.rows(conn(), """SELECT n.id,l.full_name,n.type,n.channel,n.status,n.sent_at FROM notifications n
        JOIN v_loans l ON l.id=n.loan_id ORDER BY n.id DESC LIMIT 300"""))


# ---------------- auto tasks ----------------
_task_lock = threading.Lock()


def run_auto_tasks():
    with _task_lock:
        c = db.connect()
        try:
            return services.run_interest(c), services.run_reminders(c)
        finally:
            c.close()


@app.post("/api/tasks/run")
def run_tasks_now():
    i, r = run_auto_tasks()
    return jsonify(interest_loans=i, reminders=r)


def _engine():
    time.sleep(5)
    while True:
        try:
            run_auto_tasks()
        except Exception as e:
            print("Auto-task error:", e)
        time.sleep(3600)


def start_engine():
    if config.ENGINE_ENABLED:
        threading.Thread(target=_engine, daemon=True).start()


if __name__ == "__main__":
    start_engine()
    print(f"PautangPal running on http://localhost:{config.PORT}  (default login: admin / admin123)")
    try:
        from waitress import serve
        serve(app, host=config.HOST, port=config.PORT, threads=8)
    except ImportError:
        app.run(host=config.HOST, port=config.PORT, threaded=True)
