const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../apps/dashboard/app.js'), 'utf8');
const speed = source.match(/^function updateGovernmentTickerSpeed\(\)\{[\s\S]*?^\}/m)?.[0];
const route = source.match(/^function route\(\)\{[^\n]*\}/m)?.[0];

test('returning from Government Narratives restores map stars and visible ticker speed', () => {
  assert.ok(speed && route);
  const sections = Object.fromEntries(['monitor', 'government', 'evidence', 'methodology'].map(id => [id, {hidden: id !== 'monitor'}]));
  const track = {
    style: {animationDuration: '120s'},
    get scrollWidth() { return sections.monitor.hidden ? 0 : 16800; },
  };
  const location = {hash: '#government'};
  const nav = [{hash: '#monitor', setAttribute() {}}, {hash: '#government', setAttribute() {}}];
  let mapRedraws = 0;
  const context = {
    location, window: {monitorDataReady: false}, renderMap: () => {mapRedraws++;},
    document: {querySelectorAll: () => nav},
    $: selector => selector === '#government-ticker .ticker-track' ? track : sections[selector.slice(1)],
  };
  vm.runInNewContext(`${speed}\n${route}\nthis.updateSpeed=updateGovernmentTickerSpeed;this.navigate=route;`, context);

  context.navigate();
  context.updateSpeed(); // Government data refresh while Situation Room is hidden.
  assert.equal(track.style.animationDuration, '120s');
  location.hash = '#monitor';
  context.window.monitorDataReady = true;
  context.navigate();
  assert.equal(sections.monitor.hidden, false);
  assert.equal(track.style.animationDuration, '300s'); // 8400px at 28px/s.
  assert.equal(mapRedraws, 1);
});

const collectionDate = source.match(/^function collectionDate\(value\)\{[\s\S]*?^\}/m)?.[0];
const selectionStart = source.indexOf('function buildGovernmentHighlights(');
const selectionEnd = source.indexOf('function updateGovernmentTickerSpeed()', selectionStart);
assert.ok(collectionDate && selectionStart >= 0 && selectionEnd > selectionStart);
const selection = {
  governmentTopicCodes: item => item.topics || [],
  localStorage: {getItem: () => '[]', setItem() {}},
};
vm.runInNewContext(collectionDate + '\n' + source.slice(selectionStart, selectionEnd) +
  '\nthis.pick=buildGovernmentHighlights;this.cached=getGovernmentHighlights;', selection);
const item = (country, day, extra={}) => ({
  country_code:country, published_date:day, url:'https://example.test/'+country+'/'+day,
  related:true, classification_status:'provisional', ...extra,
});

test('ticker excludes old, future, undated and unclassified stories and keeps all benchmarks eligible', () => {
  const now=Date.parse('2026-12-01T16:00:00Z');
  const rows=[
    item('NL','2026-12-01'), item('DE','2026-11-30'),
    item('US','2026-11-29'), item('CA','2026-11-30'), item('CN','2026-12-01'),
    item('FR','2026-12-02'), item('BE',''), item('IT','2026-12-01',{related:false}),
    item('ES','2026-12-01',{classification_status:'pending_classification'}),
    item('PT','2026-12-01',{published_at:'2026-12-01T20:00:00Z'}),
    item('US','2026-12-01'),
  ];
  const picks=selection.pick(rows,[],()=>0.5,now);
  assert.deepEqual(Array.from(picks,x=>x.country_code).sort(),['CA','CN','DE','NL','US']);
  assert.equal(new Set(picks.map(x=>x.url)).size,picks.length);
  assert.equal(selection.pick([item('NL','2026-11-28')],[],()=>0.5,now).length,0);
});

test('newest native publication day wins over a previously unseen older story', () => {
  const newest=item('CA','2026-12-01');
  const picks=selection.pick([item('CA','2026-11-30'),newest],[newest.url],()=>0.5,Date.parse('2026-12-01T16:00:00Z'));
  assert.equal(picks.length,1);
  assert.equal(picks[0].url,newest.url);
});

test('Amsterdam calendar dates handle midnight and both daylight-saving transitions', () => {
  for(const [now,today,yesterday,old] of [
    ['2026-12-01T23:05:00Z','2026-12-02','2026-12-01','2026-11-30'],
    ['2026-03-29T22:05:00Z','2026-03-30','2026-03-29','2026-03-28'],
    ['2026-10-25T23:05:00Z','2026-10-26','2026-10-25','2026-10-24'],
  ]){
    const picks=selection.pick([item('NL',today),item('DE',yesterday),item('CA',old)],[],()=>0.5,Date.parse(now));
    assert.deepEqual(Array.from(picks,x=>x.country_code).sort(),['DE','NL']);
  }
  const timestampOnly=item('US','',{published_at:'2026-11-30T23:30:00Z'});
  assert.equal(selection.pick([timestampOnly],[],()=>0.5,Date.parse('2026-12-02T00:00:00Z')).length,1);
});

test('cached selection expires at Amsterdam midnight without a data snapshot change', () => {
  const rows=[item('NL','2026-11-30')];
  assert.equal(selection.cached(rows,Date.parse('2026-12-01T22:59:00Z')).length,1);
  assert.equal(selection.cached(rows,Date.parse('2026-12-01T23:01:00Z')).length,0);
  assert.match(source,/if\(governmentWatchDay!==collectionDate\(Date.now\(\)\)\)renderGovernment\(\);/);
});
