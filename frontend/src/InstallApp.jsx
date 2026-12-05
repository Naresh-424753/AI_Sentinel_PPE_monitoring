import React, { useEffect, useState } from "react";
import { Modal } from "./ui.jsx";

// "Install app" button: puts AI Sentinel on the phone or computer like a normal app (PWA).
let deferred = null;
const listeners = new Set();
const ping = () => listeners.forEach((f) => f());

if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferred = e;
    ping();
  });
  window.addEventListener("appinstalled", () => {
    deferred = null;
    ping();
  });
}

function isStandalone() {
  return (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) || window.navigator.standalone === true;
}

function isIOS() {
  return /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

export default function InstallApp() {
  const [, setTick] = useState(0);
  const [info, setInfo] = useState(null);

  useEffect(() => {
    const f = () => setTick((n) => n + 1);
    listeners.add(f);
    return () => listeners.delete(f);
  }, []);

  if (isStandalone()) return null;

  async function click() {
    if (deferred) {
      deferred.prompt();
      try { await deferred.userChoice; } catch (e) { /* ignored */ }
      deferred = null;
      setTick((n) => n + 1);
      return;
    }
    if (isIOS()) {
      setInfo({
        title: "Install on iPhone / iPad",
        steps: ["Open this page in Safari.", "Tap the Share button (square with an arrow).", "Choose \"Add to Home Screen\".", "Tap Add. The app icon appears on your home screen."],
      });
    } else {
      setInfo({
        title: "Install the app",
        steps: [
          "Android (Chrome): tap the 3-dot menu, then \"Install app\" or \"Add to Home screen\".",
          "Computer (Chrome / Edge): click the install icon at the right end of the address bar.",
          "If you do not see these, open the site once over https and refresh the page.",
        ],
      });
    }
  }

  return (
    <>
      <button type="button" className="hivis" onClick={click} title="Install AI Sentinel as an app on this device">
        Install app
      </button>
      {info && (
        <Modal title={info.title} onClose={() => setInfo(null)}>
          <ol style={{ paddingLeft: 18, lineHeight: 1.6 }}>
            {info.steps.map((s) => <li key={s}>{s}</li>)}
          </ol>
        </Modal>
      )}
    </>
  );
}
