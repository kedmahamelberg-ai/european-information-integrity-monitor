(() => {
  "use strict";

  const message = document.getElementById("visitor-message");
  const number = document.getElementById("visitor-number");
  if (!globalThis.crypto?.randomUUID ||
      /bot\b|spider|crawler|headless|ChatGPT-User|Claude-User/i.test(navigator.userAgent)) return;

  let started = false, controller, lastSession;
  function countVisit() {
    if (navigator.onLine === false || document.visibilityState === 'hidden' || !window.MonitorAnalytics?.allowed()) return;
    const storageKey = "esm-visit-session";
    const idleLimitMs = 30 * 60 * 1000;
    const now = Date.now();
    let saved = lastSession;
    try {
      saved = JSON.parse(localStorage.getItem(storageKey)) || lastSession;
    } catch (_) { /* A restored document can reuse its in-memory session. */ }
    const active = saved && typeof saved.token === "string" && Number.isFinite(saved.lastSeen)
      && now >= saved.lastSeen && now - saved.lastSeen < idleLimitMs;
    // A visible return can start a new session after inactivity, even when
    // this document has remained open. Repeated activity within it is one visit.
    if (started && active && saved.token === lastSession?.token) return;
    started = true;
    controller?.abort();
    controller = new AbortController();
    const {signal} = controller;
    const token = active ? saved.token : crypto.randomUUID();
    lastSession = {token, lastSeen: now};
    try {
      localStorage.setItem(storageKey, JSON.stringify(lastSession));
    } catch (_) { /* Storage can be unavailable in private browsing. */ }

    async function registerVisit(retry) {
      if (signal.aborted) return;
      if (navigator.onLine === false || document.visibilityState === 'hidden' || !window.MonitorAnalytics?.allowed()) {
        started = false;
        return;
      }
      try {
        const response = await fetch("https://jnzibjjejmfochertwco.supabase.co/functions/v1/monitor-visit", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ token }),
          cache: "no-store", keepalive: true, signal
        });
        if (!response.ok && response.status < 500) return;
        if (!response.ok) throw new Error("Visit counter unavailable");
        const data = await response.json();
        if (signal.aborted || !message || !number || !window.MonitorAnalytics?.allowed() || !Number.isSafeInteger(data.number) || data.number < 1) return;
        number.textContent = `#${new Intl.NumberFormat("en").format(data.number)}`;
        message.hidden = false;
      } catch {
        if (signal.aborted) return;
        // The server assigns one number per token, even if a response is lost.
        if (retry) setTimeout(() => registerVisit(false), 2000);
        else started = false;
      }
    }
    registerVisit(true);
  }
  window.addEventListener('monitor-consent', () => {
    if (window.MonitorAnalytics?.allowed()) countVisit();
    else { controller?.abort(); if (message) message.hidden = true; }
  });
  window.addEventListener('pageshow', event => {
    if (!event.persisted) return;
    started = false;
    countVisit();
  });
  document.addEventListener('visibilitychange', countVisit);
  window.addEventListener("online", countVisit);
  countVisit();
})();
