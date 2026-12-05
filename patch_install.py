import io
p = "frontend/src/App.jsx"
s = io.open(p, encoding="utf-8").read()
if "InstallApp" in s:
    print("already done")
else:
    s = s.replace('import PushToggle from "./PushToggle.jsx";', 'import PushToggle from "./PushToggle.jsx";\nimport InstallApp from "./InstallApp.jsx";', 1)
    s = s.replace("<PushToggle />", "<PushToggle />\n            <InstallApp />", 1)
    io.open(p, "w", encoding="utf-8", newline="").write(s)
    print("OK")
