(() => {
  "use strict";

  const message = document.getElementById("visitor-message");
  const number = document.getElementById("visitor-number");
  if (!globalThis.crypto?.randomUUID ||
      /bot\b|spider|crawler|headless|ChatGPT-User|Claude-User/i.test(navigator.userAgent)) return;

  const endpoint = "https://jnzibjjejmfochertwco.supabase.co/functions/v1/monitor-visit";
  const refreshMs = 60 * 1000;
  let started = false, controller, lastSession, visitPending = false;
  let totalPending = false, lastTotalAt = null;
  function showTotal(data) {
    if (!message || !number || !window.MonitorAnalytics?.allowed() ||
        !Number.isSafeInteger(data.total) || data.total < 0) return false;
    number.textContent = new Intl.NumberFormat("en").format(data.total);
    message.hidden = false;
    lastTotalAt = Date.now();
    return true;
  }
  async function refreshTotal() {
    if (!message || !number || visitPending || totalPending || navigator.onLine === false ||
        document.visibilityState === 'hidden' || !window.MonitorAnalytics?.allowed() ||
        (lastTotalAt !== null && Date.now() - lastTotalAt < refreshMs)) return;
    totalPending = true;
    try {
      const response = await fetch(endpoint, {method: "GET", cache: "no-store",
        credentials: "omit", referrerPolicy: "no-referrer"});
      if (response.ok) showTotal(await response.json());
    } catch (_) { /* Keep the last confirmed total and retry at the next refresh. */ }
    finally { totalPending = false; }
  }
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
    if (started && active && saved.token === lastSession?.token) { refreshTotal(); return; }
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
        const response = await fetch(endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ token }),
          cache: "no-store", keepalive: true, credentials: "omit", referrerPolicy: "no-referrer", signal
        });
        if (!response.ok && response.status < 500) { visitPending = false; return; }
        if (!response.ok) throw new Error("Visit counter unavailable");
        const data = await response.json();
        visitPending = false;
        if (signal.aborted) return;
        if (!showTotal(data)) refreshTotal();
      } catch {
        if (signal.aborted) return;
        // The server assigns one number per token, even if a response is lost.
        if (retry) setTimeout(() => registerVisit(false), 2000);
        else { started = false; visitPending = false; }
      }
    }
    visitPending = true;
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
  window.addEventListener("focus", countVisit);
  setInterval(refreshTotal, refreshMs);
  countVisit();
})();
