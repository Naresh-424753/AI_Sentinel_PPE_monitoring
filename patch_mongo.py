import re, io
def edit(path, old, new):
    s = io.open(path, encoding="utf-8").read()
    if new.strip() in s:
        print(path, "already done"); return
    if old not in s:
        print(path, "STOPPED: expected text not found"); return
    io.open(path, "w", encoding="utf-8", newline="").write(s.replace(old, new, 1)); print(path, "OK")

edit("backend/config.py", 'DB_PATH = env_str("DB_PATH")',
 'MONGODB_URI = env_str("MONGODB_URI")\nMONGODB_DB = env_str("MONGODB_DB", "ai_sentinel")\nMONGO_SYNC_SECONDS = env_int("MONGO_SYNC_SECONDS", 30)\nMONGO_RESTORE = env_str("MONGO_RESTORE", "if_missing")\n\nDB_PATH = env_str("DB_PATH")')
edit("backend/api.py", "from backend import camera_watch, config, db, privacy, report_scheduler, sla",
 "from backend import camera_watch, config, db, mongo_sync, privacy, report_scheduler, sla")
edit("backend/api.py", "    db.init_db()\n    db.seed_default_camera()",
 "    mongo_sync.restore()\n    db.init_db()\n    db.seed_default_camera()\n    mongo_sync.start()")
edit("backend/api.py", "    yield\n    manager.stop_all()", "    yield\n    manager.stop_all()\n    mongo_sync.stop()")
s = io.open("requirements.txt", encoding="utf-8").read()
if "pymongo" not in s:
    io.open("requirements.txt", "w", encoding="utf-8").write(s.rstrip() + "\npymongo>=4.6\n"); print("requirements OK")
