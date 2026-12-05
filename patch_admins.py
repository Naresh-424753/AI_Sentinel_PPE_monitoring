import io
def edit(path, old, new):
    s = io.open(path, encoding="utf-8").read()
    if new.strip() in s:
        print(path, "already done"); return
    if old not in s:
        print(path, "STOPPED: expected text not found"); return
    io.open(path, "w", encoding="utf-8", newline="").write(s.replace(old, new, 1)); print(path, "OK")

edit("backend/config.py", 'MONGODB_URI = env_str("MONGODB_URI")',
 'SUPER_ADMIN_EMAILS = [x.lower() for x in env_list("SUPER_ADMIN_EMAILS")]\nADMIN_EMAILS = [x.lower() for x in env_list("ADMIN_EMAILS")]\n\nMONGODB_URI = env_str("MONGODB_URI")')
edit("backend/api.py", "from backend import camera_watch, config, db, mongo_sync,",
 "from backend import bootstrap_admins, camera_watch, config, db, mongo_sync,")
edit("backend/api.py", "    mongo_sync.start()", "    mongo_sync.start()\n    bootstrap_admins.start()")
