"""Privacy: blur faces in saved pictures / clips, and delete old media after N days.

Settings live in app_settings (key "privacy") and are edited in Admin > Privacy:
  blur_faces      blur faces in screenshots, clips and retraining frames BEFORE they are saved (live view is not changed)
  retention_days  media older than this many days is deleted (0 = keep forever)

Retention deletes picture / video FILES only. Incident rows stay in the database (counts, reports, audit log).
Files of incidents that are still OPEN or ASSIGNED are never deleted. Resolution-proof photos are kept.
Face detection uses OpenCV Haar cascades (no extra download). It is a best-effort filter, not a guarantee:
small, far away, turned or masked faces can be missed.
"""
import json
import os
import re
import threading
import time
from datetime import datetime

import cv2

from backend import config
from backend.db import get_db, log_audit, now_str

KEY = "privacy"
MEDIA_DIRS = ("INCIDENTS_DIR", "CLIPS_DIR", "TRAINING_DIR")
CODE_RE = re.compile(r"(INC-\d+)")
_cache = {"at": 0.0, "value": None}
_cascades = None
_cascade_lock = threading.Lock()


def default_settings():
    return {"blur_faces": False, "retention_days": 0, "last_purge": None}


def sanitize(data):
    try:
        days = int(data.get("retention_days") or 0)
    except (TypeError, ValueError):
        raise ValueError("Retention days must be a whole number")
    if days < 0 or days > 3650:
        raise ValueError("Retention days must be between 0 and 3650 (0 = keep forever)")
    if 0 < days < 1:
        raise ValueError("Retention days must be at least 1")
    return {"blur_faces": bool(data.get("blur_faces")), "retention_days": days}


def get_settings():
    conn = get_db()
    try:
        row = conn.execute("SELECT value FROM app_settings WHERE key=?", (KEY,)).fetchone()
        return {**default_settings(), **json.loads(row["value"])} if row else default_settings()
    except Exception as e:
        print("could not read privacy settings:", e)
        return default_settings()
    finally:
        conn.close()


def _write(settings):
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO app_settings (key, value, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (KEY, json.dumps(settings), now_str()))
        conn.commit()
    finally:
        conn.close()
    _cache["at"] = 0.0


def save_settings(data):
    clean = sanitize(data)
    _write({**get_settings(), **clean})
    return get_settings()


def blur_enabled():
    """Cached for 5 seconds so the detector does not hit the database for every frame."""
    if time.time() - _cache["at"] > 5 or _cache["value"] is None:
        _cache["value"] = bool(get_settings().get("blur_faces"))
        _cache["at"] = time.time()
    return _cache["value"]


# ------------------------------------------------------------------ face blur
def _load_cascades():
    global _cascades
    if _cascades is None:
        found = []
        for name in ("haarcascade_frontalface_default.xml", "haarcascade_profileface.xml"):
            c = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, name))
            if not c.empty():
                found.append(c)
        if not found:
            print("WARNING: OpenCV face cascade files not found - face blur cannot work. "
                  "Install the normal 'opencv-python' (or opencv-python-headless) package.")
        _cascades = found
    return _cascades


def find_faces(img):
    """List of (x, y, w, h). Detection runs on a downscaled grey copy (max 800 px wide) for speed."""
    h, w = img.shape[:2]
    scale = 800.0 / w if w > 800 else 1.0
    grey = cv2.cvtColor(cv2.resize(img, None, fx=scale, fy=scale) if scale != 1.0 else img, cv2.COLOR_BGR2GRAY)
    grey = cv2.equalizeHist(grey)
    faces = []
    with _cascade_lock:                       # OpenCV cascades are not safe to share between threads
        for c in _load_cascades():
            for (x, y, fw, fh) in c.detectMultiScale(grey, scaleFactor=1.1, minNeighbors=5, minSize=(24, 24)):
                faces.append((int(x / scale), int(y / scale), int(fw / scale), int(fh / scale)))
    return faces


def blur_faces(img, force=False):
    """Blur every face found in img (in place) and return the number of faces blurred.
    Does nothing (returns 0) unless blur is switched on in Admin > Privacy, or force=True."""
    if img is None or not (force or blur_enabled()):
        return 0
    try:
        faces = find_faces(img)
    except Exception as e:
        print("face blur failed:", e)
        return 0
    H, W = img.shape[:2]
    for (x, y, w, h) in faces:
        pad = int(0.2 * max(w, h))                       # a little extra: forehead and chin
        x1, y1, x2, y2 = max(0, x - pad), max(0, y - pad), min(W, x + w + pad), min(H, y + h + pad)
        k = max(15, (max(x2 - x1, y2 - y1) // 2) | 1)    # odd kernel, strong enough to hide the face
        img[y1:y2, x1:x2] = cv2.GaussianBlur(img[y1:y2, x1:x2], (k, k), 0)
    return len(faces)


# ------------------------------------------------------------------ retention
def _open_codes():
    conn = get_db()
    try:
        return {r[0] for r in conn.execute("SELECT incident_id FROM incidents WHERE status IN ('OPEN','ASSIGNED')")}
    finally:
        conn.close()


def purge_old(days, dry_run=True, now=None):
    """Delete media older than `days`. Returns {"files": n, "bytes": n, "dry_run": bool, "days": n}."""
    days = int(days or 0)
    if days <= 0:
        return {"files": 0, "bytes": 0, "dry_run": dry_run, "days": days}
    cutoff = (now or time.time()) - days * 86400
    keep = _open_codes()
    files, size, gone = 0, 0, []
    for attr in MEDIA_DIRS:
        folder = getattr(config, attr)
        if not os.path.isdir(folder):
            continue
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if not os.path.isfile(path) or name == "classes.txt":
                continue
            m = CODE_RE.search(name)
            if m and m.group(1) in keep:
                continue
            try:
                if os.path.getmtime(path) >= cutoff:
                    continue
                n = os.path.getsize(path)
                if not dry_run:
                    os.remove(path)
                    gone.append((attr, name))
                files += 1
                size += n
            except OSError as e:
                print("purge skipped", path, e)
    if gone:
        _forget(gone)
    return {"files": files, "bytes": size, "dry_run": dry_run, "days": days}


def _forget(gone):
    """Clear the screenshot / clip name on incidents whose file was deleted, so the page shows 'no screenshot'."""
    conn = get_db()
    try:
        for attr, name in gone:
            if attr == "INCIDENTS_DIR":
                conn.execute("UPDATE incidents SET screenshot=NULL WHERE screenshot=?", (name,))
            elif attr == "CLIPS_DIR":
                conn.execute("UPDATE incidents SET clip=NULL WHERE clip=?", (name,))
        conn.commit()
    finally:
        conn.close()


def run_purge(actor="system", dry_run=False):
    s = get_settings()
    res = purge_old(s.get("retention_days", 0), dry_run=dry_run)
    if not dry_run:
        s["last_purge"] = {"at": now_str(), "files": res["files"], "bytes": res["bytes"], "by": actor}
        _write({k: s[k] for k in ("blur_faces", "retention_days", "last_purge")})
        if res["files"] or actor != "system":
            log_audit(actor, "PRIVACY_PURGE", "settings", KEY,
                      f"deleted {res['files']} files ({res['bytes'] // 1024} KB) older than {res['days']} days")
    return res


# ------------------------------------------------------------------ background job
_started = False


def _loop():
    while True:
        try:
            s = get_settings()
            if s.get("retention_days", 0) > 0:
                last = (s.get("last_purge") or {}).get("at")
                due = True
                if last:
                    try:
                        due = (datetime.now() - datetime.strptime(last, "%Y-%m-%d %H:%M:%S")).total_seconds() >= 86400
                    except ValueError:
                        due = True
                if due:
                    run_purge("system")
        except Exception as e:
            print("privacy purge failed:", e)
        time.sleep(config.PRIVACY_PURGE_CHECK_SECONDS)


def start():
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_loop, daemon=True, name="privacy-purge").start()