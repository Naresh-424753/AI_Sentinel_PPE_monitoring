"""Keeps the SQLite database safe in MongoDB Atlas, so data survives a restart on hosts without a disk (Render free).

How it works (the rest of the code is not changed):
  * at start-up, if the local database file is missing, the newest saved copy is downloaded from MongoDB (restore);
  * every MONGO_SYNC_SECONDS the database is copied safely (SQLite backup API) and saved to MongoDB (GridFS),
    but only when something changed; the 2 newest copies are kept;
  * at shutdown one last copy is saved.

Settings (.env / Render variables):
  MONGODB_URI          mongodb+srv://user:password@cluster0.xxxxx.mongodb.net/   (empty = this feature is off)
  MONGODB_DB           database name in Atlas, default ai_sentinel
  MONGO_SYNC_SECONDS   how often to save, default 30
  MONGO_RESTORE        if_missing (default) | always | never
Use ONE running copy of the app at a time (the last one to save wins).
"""
import os
import sqlite3
import tempfile
import threading
import time
from datetime import datetime

from backend import config

FILENAME = "ai_sentinel.db"
KEEP = 2

_fs = None
_last_sig = None
_started = False
_lock = threading.Lock()
_stop = threading.Event()


def enabled():
    return bool(config.MONGODB_URI)


def _gridfs():
    global _fs
    if _fs is None:
        import gridfs
        import pymongo
        client = pymongo.MongoClient(config.MONGODB_URI, serverSelectionTimeoutMS=8000)
        _fs = gridfs.GridFS(client[config.MONGODB_DB], collection="db_snapshots")
    return _fs


def _newest(fs):
    return next(iter(fs.find({"filename": FILENAME}).sort("uploadDate", -1).limit(1)), None)


def _signature():
    sig = []
    for p in (config.DB_PATH, config.DB_PATH + "-wal"):
        try:
            st = os.stat(p)
            sig.append((st.st_mtime_ns, st.st_size))
        except OSError:
            sig.append(None)
    return tuple(sig)


def restore():
    """Call BEFORE db.init_db(). Returns True when a saved copy was downloaded."""
    if not enabled():
        return False
    mode = (config.MONGO_RESTORE or "if_missing").lower()
    if mode == "never":
        return False
    try:
        fs = _gridfs()
        latest = _newest(fs)
        have_local = os.path.isfile(config.DB_PATH) and os.path.getsize(config.DB_PATH) > 0
        if latest is None:
            print("MongoDB: no saved database yet. The current one will be saved there.")
            return False
        if have_local and mode != "always":
            print("MongoDB: a local database exists, keeping it (set MONGO_RESTORE=always to replace it).")
            return False
        tmp = config.DB_PATH + ".restore"
        os.makedirs(os.path.dirname(config.DB_PATH) or ".", exist_ok=True)
        with open(tmp, "wb") as f:
            f.write(latest.read())
        chk = sqlite3.connect(tmp)
        try:
            ok = chk.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            chk.close()
        if not ok:
            os.remove(tmp)
            print("MongoDB: the saved copy is damaged, not restoring it.")
            return False
        for ext in ("-wal", "-shm"):
            try:
                os.remove(config.DB_PATH + ext)
            except OSError:
                pass
        os.replace(tmp, config.DB_PATH)
        print(f"MongoDB: database restored (saved {getattr(latest, 'saved_at', '') or latest.upload_date}).")
        return True
    except Exception as e:
        print("MongoDB restore failed:", type(e).__name__, str(e)[:200])
        return False


def snapshot(force=False):
    """Save the database to MongoDB if it changed. Returns True when a copy was uploaded."""
    global _last_sig
    if not enabled() or not os.path.isfile(config.DB_PATH):
        return False
    with _lock:
        if not force and _signature() == _last_sig:
            return False
        fd, tmp = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            src = sqlite3.connect(config.DB_PATH, timeout=15)
            dst = sqlite3.connect(tmp)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
            fs = _gridfs()
            with open(tmp, "rb") as f:
                fs.put(f, filename=FILENAME, saved_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            for old in list(fs.find({"filename": FILENAME}).sort("uploadDate", -1))[KEEP:]:
                fs.delete(old._id)
            _last_sig = _signature()
            return True
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass


def _loop():
    failed = False
    while not _stop.wait(max(5, config.MONGO_SYNC_SECONDS)):
        try:
            snapshot()
            failed = False
        except Exception as e:
            if not failed:
                print("MongoDB save failed (will retry):", type(e).__name__, str(e)[:200])
            failed = True


def start():
    global _started
    if not enabled() or _started:
        return
    _started = True
    try:
        if snapshot():
            print("MongoDB: database saved. It will be saved again every", config.MONGO_SYNC_SECONDS, "seconds when it changes.")
    except Exception as e:
        print("MongoDB first save failed:", type(e).__name__, str(e)[:200])
    threading.Thread(target=_loop, daemon=True, name="mongo-sync").start()


def stop():
    _stop.set()
    if enabled():
        try:
            snapshot()
        except Exception as e:
            print("MongoDB final save failed:", type(e).__name__, str(e)[:200])