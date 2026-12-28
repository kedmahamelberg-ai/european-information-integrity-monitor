(() => {
  'use strict';
  const MEASUREMENT_ID = 'G-1JQ1MNNVKR';
  const CONSENT_KEY = 'esm-analytics-consent-v1';
  const production = location.protocol === 'https:' && location.hostname === 'monitor.hamelberg-ai.com';
  const titles = {monitor:'Situation room', government:'Government narratives', evidence:'Source archive', methodology:'Methods'};
  function pageLocation() {
    const path = location.pathname.replace(/\/index(?:\.html)?$/, '/').replace(/^\/(about|contact|privacy|research)$/, '/$1.html');
    const section = path === '/' ? location.hash?.slice(1) : '';
    return location.origin + path + (titles[section] && section !== 'monitor' ? '#' + section : '');
  }
  function campaignFields() {
    const fields = {};
    if (!location.search) return fields;
    const query = new URL(location.origin + '/' + location.search).searchParams;
    for (const [key, field] of [['utm_source', 'campaign_source'], ['utm_medium', 'campaign_medium'],
                                ['utm_campaign', 'campaign_name'], ['utm_content', 'campaign_content']]) {
      const value = query.get(key);
      if (value && /^[a-z0-9][a-z0-9_.-]{0,79}$/i.test(value)) fields[field] = value;
    }
    return fields;
  }
  function referrerOrigin() {
    try {
      const url = new URL(document.referrer);
      return /^https?:$/.test(url.protocol) ? url.origin : '';
    } catch { return ''; }
  }
  function pageTitle() {
    const section = location.pathname === '/' ? location.hash?.slice(1) || 'monitor' : '';
    return titles[section] ? titles[section] + ' | European AI Security Monitor' : document.title;
  }
  function clearAnalyticsCookies() {
    try {
      for (const name of document.cookie.split(';').map(part => part.trim().split('=')[0]).filter(name => /^_ga(?:_|$)|^_gid$|^_gat/.test(name))) {
        document.cookie = name + '=;Max-Age=0;path=/;SameSite=Lax';
        const parts = location.hostname.split('.');
        while (parts.length > 1) {
          document.cookie = name + '=;Max-Age=0;path=/;domain=.' + parts.join('.') + ';SameSite=Lax';
          parts.shift();
        }
      }
    } catch (_) { /* Cookie controls can be unavailable. */ }
  }
  let choice = null;
  try { const saved = localStorage.getItem(CONSENT_KEY); if (['granted','denied'].includes(saved)) choice = saved; } catch (_) {}
  if (choice !== 'granted') clearAnalyticsCookies();
  window.dataLayer = window.dataLayer || [];
  window.gtag = window.gtag || function () { window.dataLayer.push(arguments); };
  window['ga-disable-' + MEASUREMENT_ID] = !production;
  window.gtag('consent', 'default', {
    analytics_storage: choice === 'granted' ? 'granted' : 'denied', ad_storage: 'denied',
    ad_user_data: 'denied', ad_personalization: 'denied'
  });
  window.gtag('set', 'ads_data_redaction', true);
  let previousLocation = '';
  let landing = true;
  try { const referrer = new URL(document.referrer); if (referrer.origin === location.origin) previousLocation = referrer.origin + referrer.pathname.replace(/\/index(?:\.html)?$/, '/'); } catch (_) {}
  let tagStarted = false, restoredViewPending = false, lastLocation = '';
  function arrivalFields() {
    if (!landing || choice !== 'granted') return {page_referrer:previousLocation};
    return {page_referrer:referrerOrigin(), ...campaignFields()};
  }
  function sendView() {
    const current = pageLocation();
    window.gtag('event', 'page_view', {page_location:current, ...arrivalFields(), page_title:pageTitle()});
    previousLocation = current;
    lastLocation = current;
  }
  function setConsent(value) {
    if (!production || !['granted','denied'].includes(value)) return;
    const previous = choice;
    choice = value;
    try { localStorage.setItem(CONSENT_KEY, value); } catch (_) {}
    window.gtag('consent', 'update', {analytics_storage:value});
    if (value === 'granted' && previous !== 'granted' && tagStarted) sendView();
    if (value === 'denied') clearAnalyticsCookies();
    const banner = document.getElementById('monitor-cookie-choice');
    if (banner) banner.hidden = true;
  }
  window.MonitorAnalytics = {
    allowed: () => production,
    setConsent,
    event(name, parameters = {}) {
      if (!production || !/^[a-z][a-z0-9_]{0,39}$/.test(name)) return;
      const safe = {};
      for (const key of ['kind','channel','placement']) {
        if (typeof parameters[key] === 'string') safe[key] = parameters[key].slice(0,80);
      }
      window.gtag('event', name, {...safe, page_location:pageLocation(), page_referrer:previousLocation, page_title:pageTitle()});
    }
  };
  if (!production) return;
  function recordVisibleView() {
    if (navigator.onLine === false || document.visibilityState === 'hidden') return;
    if (!tagStarted) {
      tagStarted = true;
      window.gtag('js', new Date());
      // One explicit owner for document, tab and back/forward-cache page views.
      window.gtag('config', MEASUREMENT_ID, {send_page_view:false,
        allow_google_signals:false, allow_ad_personalization_signals:false,
        page_location:pageLocation(), page_referrer:''});
      const script = document.createElement('script');
      script.async = true;
      script.src = 'https://www.googletagmanager.com/gtag/js?id=' + encodeURIComponent(MEASUREMENT_ID);
      document.head.appendChild(script);
      sendView();
    } else if (restoredViewPending || lastLocation !== pageLocation()) sendView();
    restoredViewPending = false;
  }
  window.addEventListener('pageshow', event => { if (event.persisted) { landing = false; restoredViewPending = true; recordVisibleView(); } });
  window.addEventListener('hashchange', () => { landing = false; recordVisibleView(); });
  window.addEventListener('online', recordVisibleView);
  document.addEventListener('visibilitychange', recordVisibleView);
  function showChoices() {
    let banner = document.getElementById('monitor-cookie-choice');
    if (!banner) {
      const style = document.createElement('style');
      style.textContent = '#monitor-cookie-choice{position:fixed;bottom:54px;right:12px;z-index:1000;box-sizing:border-box;width:min(720px,calc(100% - 24px));max-height:calc(100dvh - 76px);overflow:auto;padding:24px;background:#fff;color:#17291f;border:2px solid #385844;box-shadow:0 4px 24px #0005;font:16px/1.5 system-ui,sans-serif}#monitor-cookie-choice h2{margin:0 0 8px;font-size:21px}#monitor-cookie-choice p{margin:0 0 12px}#monitor-cookie-choice button,#monitor-analytics-settings{font:13px system-ui,sans-serif;background:#fff;color:#17291f;border:1px solid #385844;padding:12px 16px;min-height:48px;cursor:pointer}#monitor-cookie-choice button{margin:0 6px 6px 0;font-size:15px;font-weight:700;background:#17291f;color:#fff;border:2px solid #17291f}#monitor-cookie-choice button[data-analytics-choice="granted"]{background:#286447;border-color:#286447;color:#fff}#monitor-cookie-choice a{color:#254d35;text-decoration:underline}#monitor-analytics-settings{position:fixed;bottom:8px;right:12px;z-index:999;border-radius:4px}#monitor-cookie-choice button:focus-visible,#monitor-analytics-settings:focus-visible{outline:3px solid #b27512;outline-offset:2px}';
      document.head.appendChild(style);
      banner = document.createElement('section');
      banner.id = 'monitor-cookie-choice';
      banner.setAttribute('aria-labelledby','monitor-cookie-title');
      banner.innerHTML = '<h2 id="monitor-cookie-title">Another cookie request? We understand.</h2><p>Would it be too much to ask for your help improving this independent website? Analytics cookies show which pages readers find useful. Your choice is optional and you can change it anytime. Without them, we use basic cookieless counts. Advertising choices are separate.</p><button type="button" data-analytics-choice="granted">Allow analytics cookies</button><button type="button" data-analytics-choice="denied">Continue without cookies</button><a href="/privacy.html">Privacy details</a>';
      banner.addEventListener('click', event => {
        const button = event.target.closest('[data-analytics-choice]');
        if (button) { setConsent(button.dataset.analyticsChoice); document.getElementById('monitor-analytics-settings')?.focus(); }
      });
      document.body.appendChild(banner);
    }
    banner.hidden = false;
  }
  if (document.body) {
    const settings = document.createElement('button');
    settings.id = 'monitor-analytics-settings'; settings.type = 'button'; settings.textContent = 'Analytics cookies';
    settings.setAttribute('aria-controls','monitor-cookie-choice');
    settings.addEventListener('click', () => { showChoices(); document.getElementById('monitor-cookie-choice')?.querySelector('button')?.focus(); });
    document.body.appendChild(settings);
    if (!choice) showChoices();
  }
  recordVisibleView();
})();
