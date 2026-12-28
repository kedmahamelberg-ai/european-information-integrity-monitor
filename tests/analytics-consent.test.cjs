const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const analytics = fs.readFileSync('apps/dashboard/analytics.js', 'utf8');
const visitor = fs.readFileSync('apps/dashboard/visitor-count.js', 'utf8');
function page({respond, retryAfter, footer = true, mobile = false, online = true, userAgent = '', blocked = false, hostname = 'monitor.hamelberg-ai.com', pathname = '/', clock = Date, consent = null, search = '', referrer = ''} = {}) {
  const nodes = [], requests = [], store = new Map();
  const listeners = new Map(), intervals = [];
  if(consent)store.set('esm-analytics-consent-v1',consent);
  const uuids = require('node:crypto').randomUUID;
  const head = {appendChild(node) { nodes.push(node); }};
  const ids = {'visitor-message': {hidden: true}, 'visitor-number': {}};
  const ctx = {URL, Date: clock, JSON, Intl, AbortController, setTimeout: retryAfter || setTimeout, setInterval: (callback,ms) => intervals.push({callback,ms}),
    location: {protocol: 'https:', hostname, search, origin: 'https://' + hostname, pathname},
    localStorage: {getItem(k) { if (blocked) throw Error('blocked'); return store.get(k) || null; },
      setItem(k, v) { if (blocked) throw Error('blocked'); store.set(k, v); },
      removeItem(k) { if (blocked) throw Error('blocked'); store.delete(k); }},
    document: {referrer, addEventListener(name, callback) {
      if (!listeners.has(name)) listeners.set(name, []);
      listeners.get(name).push(callback);
    }, title: 'Monitor', cookie: '', head, body: {appendChild(node) { nodes.push(node); }},
      createElement: tag => ({tag, setAttribute(k,v){this[k]=v;},addEventListener(){},focus(){},querySelector(){return null;}}), getElementById: k => nodes.find(x=>x.id===k) || (footer ? ids[k] : null)},
    navigator: {onLine: online, userAgent, userAgentData: {mobile}}, matchMedia: () => ({matches: mobile}),
    crypto: {randomUUID: uuids},
    fetch: (url, options) => { requests.push({url, options}); if (respond) return respond(requests.length); return Promise.resolve({ok: true, json: () => Promise.resolve({number: 7, total: 42})}); },
    addEventListener(name, callback) {
      if (!listeners.has(name)) listeners.set(name, []);
      listeners.get(name).push(callback);
    }
  };
  ctx.window = ctx; ctx.globalThis = ctx;
  vm.runInNewContext(analytics, ctx);
  vm.runInNewContext(visitor, ctx);
  return {ctx, nodes, ids, store, requests, intervals, show() { ctx.document.visibilityState='visible'; for (const f of listeners.get('visibilitychange')||[]) f(); }, reconnect() { ctx.navigator.onLine = true; for (const f of listeners.get('online')) f(); }, restore() { for (const f of listeners.get('pageshow')) f({persisted: true}); },
    ga: () => nodes.filter(n => n.src && new URL(n.src).origin === 'https://www.googletagmanager.com')};
}
for (const [name, options] of [['phone', {mobile: true, userAgent: 'iPhone'}], ['tablet', {userAgent: 'iPad'}], ['narrow desktop', {mobile: true}], ['desktop', {}]]) {
  test(name + ': offers a cookie choice while basic cookieless counts start automatically', async () => {
    const p = page(options);
    assert.equal(p.ga().length, 1);
    assert.equal(p.requests.length, 1);
    assert.equal(p.nodes.some(node => node.id === 'monitor-cookie-choice'), true);
    assert.equal(p.ctx['ga-disable-G-1JQ1MNNVKR'], false);
    const defaultConsent = p.ctx.dataLayer.find(x => x[0] === 'consent' && x[1] === 'default');
    assert.equal(defaultConsent[2].analytics_storage, 'denied');
    assert.equal(defaultConsent[2].ad_storage, 'denied');
    assert.equal(p.ctx.dataLayer.some(x => x[0] === 'consent' && x[2]?.analytics_storage === 'granted'), false);
    await new Promise(setImmediate);
    assert.equal(p.ids['visitor-message'].hidden, false);
    p.ctx.MonitorAnalytics.event('source_open', {kind: 'official'});
    assert.equal(p.ctx.dataLayer.some(x => x[0] === 'event' && x[1] === 'source_open'), true);
  });
}
test('blocked storage still measures; local preview sends nothing', () => {
  const p = page({blocked: true});
  assert.equal(p.ga().length, 1); assert.equal(p.requests.length, 1);
  const preview = page({hostname: 'localhost'});
  assert.equal(preview.ga().length, 0); assert.equal(preview.requests.length, 0);
});

test('direct article landings register a session without a dashboard footer', async () => {
  const p = page({footer: false});
  assert.equal(p.ga().length, 1);
  assert.equal(p.requests.length, 1);
  await new Promise(setImmediate);
});

test('a cached return records a GA view and keeps the current visit number', () => {
  for (const blocked of [false, true]) {
    const p = page({blocked});
    p.ctx.document.visibilityState = 'visible';
    p.restore();
    const tokens = p.requests.map(r => JSON.parse(r.options.body).token);
    assert.equal(tokens.length, 2);
    assert.equal(tokens[0], tokens[1]);
    assert.equal(p.ga().length, 1);
    assert.equal(p.ctx.dataLayer.filter(a => a[0] === 'event' && a[1] === 'page_view').length, 2);
  }
});

test('GA4 uses the published URL for supported extensionless paths', () => {
  for (const [pathname, canonical] of [['/about', '/about.html'], ['/findings/sample/index', '/findings/sample/']]) {
    const p = page({pathname});
    const config = p.ctx.dataLayer.find(call => call[0] === 'config');
    assert.equal(config[2].page_location, 'https://monitor.hamelberg-ai.com' + canonical);
  }
});

test('an offline landing registers its session once it is online', () => {
  const p = page({online: false});
  assert.equal(p.ga().length, 0);
  assert.equal(p.requests.length, 0);
  p.reconnect();
  p.reconnect();
  assert.equal(p.requests.length, 1);
  assert.equal(p.ga().length, 1);
  p.ctx.navigator.onLine = false;
  p.restore();
  const restored = () => p.ctx.dataLayer.filter(a => a[1] === 'page_view').length;
  assert.equal(restored(), 1);
  p.reconnect();
  p.reconnect();
  assert.equal(restored(), 2);
});

test('a failed visit retries with the original session token and stops after success', async () => {
  const timers = [];
  const p = page({
    retryAfter: callback => timers.push(callback),
    respond: attempt => attempt === 1
      ? Promise.reject(new Error('connection interrupted'))
      : Promise.resolve({ok: true, json: async () => ({number: 7, total: 42})})
  });
  const settle = () => new Promise(resolve => setImmediate(resolve));
  await settle();
  assert.equal(timers.length, 1);
  timers.shift()();
  await settle();
  p.reconnect();
  assert.equal(p.requests.length, 2);
  assert.equal(p.requests[0].options.body, p.requests[1].options.body);
  assert.equal(p.ids['visitor-number'].textContent, '42');
  assert.equal(timers.length, 0);
});

test('a refused visit stops and a server error gets only one automatic retry', async () => {
  for (const [status, attempts] of [[403, 1], [503, 2]]) {
    const timers = [];
    const p = page({
      retryAfter: callback => timers.push(callback),
      respond: async () => ({ok: false, status})
    });
    await new Promise(resolve => setImmediate(resolve));
    if (timers.length) timers.shift()();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(p.requests.length, attempts);
    assert.equal(timers.length, 0);
    assert.equal(p.ids['visitor-message'].hidden, true);
  }
});

test('returning to an open tab after inactivity creates one new session without counting active repeats', async () => {
  for (const blocked of [false,true]) {
    let now=Date.parse('2026-12-01T10:00:00Z');
    class Clock extends Date { static now() { return now; } }
    const p=page({blocked,clock:Clock});
    await new Promise(setImmediate);
    const visits=()=>p.requests.filter(x=>x.options.method==='POST');
    const first=visits()[0].options.body;
    now+=29*60*1000;
    p.reconnect();
    assert.equal(visits().length,1);
    p.ctx.document.visibilityState='hidden';
    now+=2*60*1000;
    p.show();
    await new Promise(setImmediate);
    assert.equal(visits().length,2);
    assert.notEqual(visits()[1].options.body,first);
    p.reconnect();p.reconnect();
    assert.equal(visits().length,2);
  }
});

test('visible automatic refresh reads the latest total without registering another visit', async () => {
  let now=Date.parse('2026-12-01T10:00:00Z');
  class Clock extends Date { static now() { return now; } }
  const p=page({clock:Clock,respond:async attempt=>({
    ok:true,json:async()=>attempt===1?{number:268,total:273}:{total:274}
  })});
  await new Promise(setImmediate);
  assert.equal(p.ids['visitor-number'].textContent,'273');
  const timer=p.intervals.find(x=>x.ms===60000);
  assert.ok(timer);
  now+=60001;timer.callback();
  await new Promise(setImmediate);
  assert.equal(p.ids['visitor-number'].textContent,'274');
  assert.equal(p.requests.filter(x=>x.options.method==='POST').length,1);
  assert.equal(p.requests[1].options.method,'GET');
  assert.equal(p.requests[1].options.body,undefined);
  assert.equal(p.requests[1].options.cache,'no-store');
  timer.callback();p.show();
  assert.equal(p.requests.length,2);
  now+=60001;p.ctx.document.visibilityState='hidden';timer.callback();
  assert.equal(p.requests.length,2);
  p.show();await new Promise(setImmediate);
  assert.equal(p.requests.length,3);
  assert.equal(p.requests[2].options.method,'GET');
});

test('failed or malformed total refresh preserves the last verified total', async () => {
  let now=Date.parse('2026-12-01T10:00:00Z');
  class Clock extends Date { static now() { return now; } }
  const p=page({clock:Clock,respond:async attempt=>({
    ok:attempt!==2,json:async()=>attempt===1?{number:268,total:273}:{number:999}
  })});
  await new Promise(setImmediate);
  const timer=p.intervals.find(x=>x.ms===60000);
  now+=60001;timer.callback();await new Promise(setImmediate);
  assert.equal(p.ids['visitor-number'].textContent,'273');
  now+=60001;timer.callback();await new Promise(setImmediate);
  assert.equal(p.ids['visitor-number'].textContent,'273');
  assert.equal(p.requests.filter(x=>x.options.method==='POST').length,1);
});

test('Field Wire index and daily editions send the correct GA4 page path', () => {
  for (const pathname of ['/field-wire/','/field-wire/2026-12-01/']) {
    const p=page({pathname,footer:false});
    const config=p.ctx.dataLayer.find(call=>call[0]==='config');
    assert.equal(config[1],'G-1JQ1MNNVKR');
    assert.equal(config[2].page_location,'https://monitor.hamelberg-ai.com'+pathname);
    assert.equal(p.ga().length,1);
  }
});



test('analytics consent is remembered, can be withdrawn, and never enables ads consent', () => {
 const p=page({consent:'granted'});
 assert.equal(p.ctx.dataLayer.find(x=>x[0]==='consent')[2].analytics_storage,'granted');
 assert.equal(p.nodes.some(x=>x.id==='monitor-cookie-choice'),false);
 assert.ok(p.nodes.some(x=>x.id==='monitor-analytics-settings'));
 p.ctx.MonitorAnalytics.setConsent('denied');
 assert.equal(p.store.get('esm-analytics-consent-v1'),'denied');
 assert.equal(p.ctx.dataLayer.filter(x=>x[0]==='consent').at(-1)[2].analytics_storage,'denied');
 assert.equal(p.ctx.dataLayer.some(x=>x[0]==='consent'&&x[2].ad_storage==='granted'),false);
});

test('tab changes send one safe virtual page view with the preceding page', () => {
 const p=page();
 p.ctx.location.hash='#government';p.show();p.show();
 const views=()=>p.ctx.dataLayer.filter(x=>x[0]==='event'&&x[1]==='page_view');
 assert.equal(views().length,2);
 assert.equal(views()[1][2].page_location,'https://monitor.hamelberg-ai.com/#government');
 assert.equal(views()[1][2].page_referrer,'https://monitor.hamelberg-ai.com/');
 assert.match(views()[1][2].page_title,/Government narratives/);
 p.ctx.location.hash='#private-arbitrary-fragment';p.show();
 assert.equal(views().at(-1)[2].page_location,'https://monitor.hamelberg-ai.com/');
 assert.equal(p.ctx.dataLayer.find(x=>x[0]==='config')[2].send_page_view,false);
});


test('accepting analytics records the current page once after consent', () => {
  const p = page();
  const views = () => p.ctx.dataLayer.filter(x => x[0] === 'event' && x[1] === 'page_view').length;
  assert.equal(views(), 1);
  p.ctx.MonitorAnalytics.setConsent('granted');
  assert.equal(views(), 2);
  p.ctx.MonitorAnalytics.setConsent('granted');
  assert.equal(views(), 2);
  p.ctx.MonitorAnalytics.setConsent('denied');
  assert.equal(views(), 2);
});

test('campaign fields and external origins require consent', () => {
  for (const consent of ['denied', 'granted']) {
    const p = page({consent, search:'?utm_source=linkedin&utm_medium=social&utm_campaign=weekly&email=private',
      referrer:'https://www.google.com/search?q=private'});
    const view = p.ctx.dataLayer.find(call => call[1] === 'page_view')[2];
    assert.equal(view.page_referrer, consent === 'granted' ? 'https://www.google.com' : '');
    assert.equal(view.campaign_source, consent === 'granted' ? 'linkedin' : undefined);
    assert.doesNotMatch(JSON.stringify(view), /private/);
  }
});
