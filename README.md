# PautangPal Web - Student Loan & Interest Tracking (JPCS-OCC)

The Java Swing + MySQL app, rebuilt as a web system:
**Python (Flask)** backend, **MySQL/MariaDB (XAMPP)** database, **HTML + CSS + vanilla JavaScript** frontend.

Its database is **linked to the Student Organization Registration System**: the loan fund is the collected org fees,
and only registered students who have paid the org fee can borrow.

## Run it
1. Start **MySQL** in XAMPP.
2. Set up the **Student Registration system first** (import its `database.sql`, or start it once).
3. In phpMyAdmin, import `utangpalweb_db.sql`. Both databases must be on the same MySQL server.
4. Double-click `run.bat` (or run `pip install -r requirements.txt`, then `python app.py`). Open **http://localhost:5000**

Default login: **admin / admin123**  -> change it right away (sidebar > Change Password).

## Connection to the Student Registration system
| Rule | How it works |
|---|---|
| Funds come from org fees | `v_funds` reads the Paid fees in `org_registration_db` live. Available = collected fees - lent out + loan payments |
| Only registered students can borrow | The New Loan list is `v_members`, read live from `registrations`; `borrowers.registration_id` is a foreign key to it |
| Unpaid students cannot borrow | They are greyed out in the New Loan list, and the server refuses them too |
| The rules cannot be skipped | The trigger `trg_loans_before_insert` checks every new loan, even one typed in phpMyAdmin |

On the other side, the Student Registration system will not delete a student who has loan records, will not set a student
who still owes back to Unpaid, and will not remove a fee that is already lent out.

### Upgrading an existing database
1. Back up both databases (phpMyAdmin > Export).
2. Start the Student Registration system, then PautangPal. Each one updates its own database. Importing
   `database.sql` and then `utangpalweb_db.sql` does the same thing.

- Old loans, payments and logins stay. Old borrowers are linked by Student ID. An old borrower whose Student ID is not
  registered keeps the loan and can still pay, but cannot get a new one.
- Fund sources typed in before the link stay only for their old loans. They are closed to new loans and are not counted in
  Total Fund or Available Fund on the Dashboard. Delete one on the JPCS Funds Sources page once it has no loans.
- To delete the databases and start over, drop `utangpalweb_db` first, then `org_registration_db`.

## Same features as the desktop app
- Loans linked to registered students, Payments (CASH / GCASH with reference no. + manual "verified" check)
- JPCS Funds Sources: Total / Lent Out / Collected / Available, from the collected org fees; loans can't exceed available funds
- Fixed 5% monthly interest, compounding on the unpaid balance, auto-applied by a background
  thread (catches up missed months), with an Interest Log
- Balance = principal + interest - payments, computed by the database view
- Gmail reminders (near due / interest applied) + Notifications Log, once per day per loan
- Dashboard (5 totals, Due Soon, Overdue), login alert for due/overdue loans, "Copy Message" fallback
- Many officers at once: everyone opens the same URL; screens auto-refresh every 30 seconds

## Several officers on the LAN
Run `python app.py` on ONE computer (the server). Find its IP with `ipconfig` (e.g. 192.168.1.10),
allow port 5000 in Windows Firewall, and officers open `http://192.168.1.10:5000`.
Only that server runs the interest/reminder engine, so nothing is doubled.
(If you ever run more than one copy, set `engine_enabled = false` on the extras.)

## Settings (`config.ini`, copy from `config.ini.example`)
`monthly_rate`, `remind_days`, `engine_enabled`, `timezone`, database settings (`[database]`), and Gmail (`[mail]`).
Environment variables also work, e.g. `UTANGPAL_MAIL_USER`, `UTANGPAL_MAIL_APP_PASSWORD`, `UTANGPAL_SERVER_PORT`.
Use a Google **App Password** for Gmail, never your real password.

## Files
```
app.py        Flask API + login/session + background engine
services.py   interest engine, reminders, Gmail sender
db.py         MySQL connection, database setup/upgrade, queries
utangpalweb_db.sql  MySQL tables, views and loan rules (linked to org_registration_db)
config.py     settings
static/       index.html, css/style.css, js/app.js, img/jpcs_logo.png
data/         secret.key for logins (utangpal.db is the old SQLite file, no longer used)
```

## Security notes
Passwords are salted hashes; sessions are HttpOnly cookies; every write needs a CSRF header; all data
is rendered as text (no HTML injection); login locks for 5 minutes after 5 wrong tries.
Plain http on a trusted LAN is OK; if you expose it to the internet, put it behind HTTPS (e.g. Caddy/nginx).

## Limitations (same as before)
No GCash API (an officer verifies the receipt), email needs internet, no member portal.
