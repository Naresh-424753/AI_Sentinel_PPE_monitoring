"""Make chosen accounts SUPER_ADMIN / ADMIN without a shell (useful on Render free, which has none).

Set in .env or Render variables (comma separated e-mails):
  SUPER_ADMIN_EMAILS=you@gmail.com
  ADMIN_EMAILS=a@gmail.com,b@gmail.com
Sign up in the dashboard with that e-mail first. Within ~30 seconds the account gets the role
(log out and log in again to see it). Only accounts that already exist are changed, and an account is
never lowered from SUPER_ADMIN by ADMIN_EMAILS.
"""
import threading

from backend import config
from backend.db import get_db, log_audit

_started = False


def run_once():
    changed = 0
    conn = get_db()
    try:
        for emails, role, allowed_from in ((config.SUPER_ADMIN_EMAILS, "SUPER_ADMIN", ("USER", "VIEWER", "SUPERVISOR", "ADMIN")),
                                            (config.ADMIN_EMAILS, "ADMIN", ("USER", "VIEWER", "SUPERVISOR"))):
            for email in emails:
                row = conn.execute("SELECT id, role FROM users WHERE LOWER(email)=LOWER(?)", (email,)).fetchone()
                if row and str(row["role"]).upper() in allowed_from:
                    conn.execute("UPDATE users SET role=?, status='ACTIVE' WHERE id=?", (role, row["id"]))
                    conn.commit()
                    changed += 1
                    print(f"bootstrap: {email} is now {role}")
                    try:
                        log_audit("system", "ROLE_BOOTSTRAP", "user", row["id"], role)
                    except Exception:
                        pass
    finally:
        conn.close()
    return changed


def _loop(stop):
    while not stop.wait(30):
        try:
            run_once()
        except Exception as e:
            print("bootstrap admins failed:", type(e).__name__, str(e)[:150])


def start():
    global _started
    if _started or not (config.SUPER_ADMIN_EMAILS or config.ADMIN_EMAILS):
        return
    _started = True
    try:
        run_once()
    except Exception as e:
        print("bootstrap admins failed:", type(e).__name__, str(e)[:150])
    threading.Thread(target=_loop, args=(threading.Event(),), daemon=True, name="bootstrap-admins").start()
