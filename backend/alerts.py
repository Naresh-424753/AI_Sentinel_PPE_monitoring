"""Outgoing alerts: Telegram, e-mail, WhatsApp (Twilio) and a generic webhook, plus e-mail to one person.
Each channel is optional - it is used only when configured in .env."""
import json
import os
import smtplib
import threading
import time

from backend import config, mailer
from backend.services.incident_service import SEVERITIES, pretty


def _rank(sev):
    return SEVERITIES.index(sev) if sev in SEVERITIES else 1


def _text(inc):
    if inc.get("_text"):
        return inc["_text"]
    return (f"AI Sentinel alert - {inc.get('severity', 'MEDIUM')}\n"
            f"{inc['incident_id']}: {pretty(inc['violation'])}\n"
            f"Camera: {inc.get('camera_name') or '-'}  Zone: {inc.get('zone') or '-'}\n"
            f"Time: {inc.get('timestamp')}  Confidence: {float(inc.get('confidence') or 0) * 100:.0f}%\n"
            f"Open: {config.FRONTEND_URL}/incidents")


def _shot(inc):
    if not inc.get("screenshot"):
        return None
    p = os.path.join(config.INCIDENTS_DIR, os.path.basename(inc["screenshot"]))
    return p if os.path.exists(p) else None


def channels_status():
    return {
        "telegram": bool(config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID),
        "email": bool(mailer.configured() and config.ALERT_EMAILS),
        "whatsapp": bool(config.TWILIO_SID and config.TWILIO_TOKEN and config.TWILIO_WHATSAPP_FROM and config.WHATSAPP_TO),
        "webhook": bool(config.ALERT_WEBHOOK_URL),
        "min_severity": config.ALERT_MIN_SEVERITY,
    }


def _telegram(inc):
    import requests
    base = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}"
    shot = _shot(inc)
    if shot:
        with open(shot, "rb") as f:
            requests.post(f"{base}/sendPhoto", data={"chat_id": config.TELEGRAM_CHAT_ID, "caption": _text(inc)},
                          files={"photo": f}, timeout=20)
    else:
        requests.post(f"{base}/sendMessage", data={"chat_id": config.TELEGRAM_CHAT_ID, "text": _text(inc)}, timeout=20)


def _email(inc):
    subject = inc.get("_subject") or \
        f"[AI Sentinel] {inc.get('severity')} - {pretty(inc['violation'])} ({inc['incident_id']})"
    attachments = []
    shot = _shot(inc)
    if shot:
        with open(shot, "rb") as f:
            attachments.append((os.path.basename(shot), f.read(), "image/jpeg"))
    mailer.send(config.ALERT_EMAILS, subject, _text(inc), attachments)


def _whatsapp(inc):
    import requests
    url = f"https://api.twilio.com/2010-04-01/Accounts/{config.TWILIO_SID}/Messages.json"
    for to in config.WHATSAPP_TO:
        data = {"From": config.TWILIO_WHATSAPP_FROM, "To": to, "Body": _text(inc)}
        if inc.get("screenshot"):
            data["MediaUrl"] = f"{config.PUBLIC_API_URL}/images/{os.path.basename(inc['screenshot'])}"
        requests.post(url, data=data, auth=(config.TWILIO_SID, config.TWILIO_TOKEN), timeout=20)


def _webhook(inc):
    import requests
    payload = {k: v for k, v in inc.items() if not k.startswith("_")}
    requests.post(config.ALERT_WEBHOOK_URL, json={"event": "incident", "incident": payload, "text": _text(inc)}, timeout=15)


def _record(inc, channels, note=""):
    """Save what happened to this incident's alert (shown in the incident window). Escalation re-sends
    (they carry their own text) and the test button are not recorded."""
    code = str(inc.get("incident_id") or "")
    if inc.get("_text") or not code or code.startswith("TEST"):
        return
    try:
        from backend import db
        from backend.events import bus
        db.update_incident_fields(code, notify_status=json.dumps(
            {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "note": note, "channels": channels}))
        bus.publish({"type": "incident_updated", "incident_id": code})
    except Exception as e:
        print("could not save alert status:", e)


def _send_all(inc, force=False):
    if not force and _rank(inc.get("severity")) < _rank(config.ALERT_MIN_SEVERITY):
        _record(inc, {}, f"Not sent: severity is below the minimum ({config.ALERT_MIN_SEVERITY}).")
        return
    result = {}
    try:
        from backend import push
        n = push.push_incident(inc)       # phones / browsers that turned on push alerts
        result["push"] = {"ok": True, "detail": f"{n} device(s)"} if n else {"ok": None, "detail": "no device subscribed"}
    except Exception as e:
        print(f"alert via push failed: {e}")
        result["push"] = {"ok": False, "detail": str(e)[:160]}
    st = channels_status()
    for name, fn in (("telegram", _telegram), ("email", _email), ("whatsapp", _whatsapp), ("webhook", _webhook)):
        if st[name]:
            try:
                fn(inc)
                result[name] = {"ok": True, "detail": "sent"}
            except Exception as e:
                print(f"alert via {name} failed: {e}")
                result[name] = {"ok": False, "detail": str(e)[:160]}
        else:
            result[name] = {"ok": None, "detail": "not configured"}
    _record(inc, result)


def dispatch(inc, force=False):
    """Send an incident alert to every configured channel (in the background).
    Set inc["_text"] / inc["_subject"] to override the wording (used for escalations).
    During quiet hours (Admin > Quiet hours) the alert is dropped; the incident itself is still saved.
    force=True (the test button) always goes out."""
    if not force:
        try:
            from backend import mute
            if mute.is_muted(inc.get("severity")):
                print(f"alert for {inc.get('incident_id')} not sent: quiet hours")
                _record(inc, {}, "Not sent: quiet hours were active (Admin > Quiet hours).")
                return
        except Exception as e:
            print("quiet-hour check failed, sending the alert:", e)
    threading.Thread(target=_send_all, args=(inc, force), daemon=True).start()


def _send_one(to_email, subject, body):
    """Send one e-mail. A temporary SMTP refusal (4xx, e.g. Gmail 'Try again later') is retried twice."""
    for attempt in range(3):
        try:
            mailer.send(to_email, subject, body)
            return True
        except smtplib.SMTPResponseException as e:
            if 400 <= e.smtp_code < 500 and attempt < 2:
                time.sleep(30 * (attempt + 1))
                continue
            print(f"e-mail to {to_email} failed: {e}")
            return False
        except Exception as e:
            print(f"e-mail to {to_email} failed: {e}")
            return False
    return False


def email_user(to_email, subject, body):
    """E-mail one person (assignment, reply, escalation). Silently skipped when SMTP is not configured."""
    if not (mailer.configured() and to_email):
        return
    threading.Thread(target=_send_one, args=(to_email, subject, body), daemon=True).start()


def send_email_with_attachment(to_list, subject, body, filename, data, mime="application/pdf"):
    """Synchronous (the caller wants to know if it failed). Used for scheduled reports."""
    if not mailer.configured():
        raise RuntimeError("E-mail is not configured (set BREVO_API_KEY + MAIL_FROM, or SMTP_EMAIL + SMTP_PASSWORD)")
    mailer.send(to_list, subject, body, [(filename, data, mime)])


def send_test():
    inc = {"incident_id": "TEST-0000", "violation": "no_helmet", "severity": "CRITICAL",
           "camera_name": "Test camera", "zone": "Test", "confidence": 0.99, "timestamp": "now"}
    dispatch(inc, force=True)