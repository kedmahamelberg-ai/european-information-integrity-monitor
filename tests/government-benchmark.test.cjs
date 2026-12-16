const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const app = fs.readFileSync(path.join(__dirname, '../apps/dashboard/app.js'), 'utf8');
const start = app.indexOf('function trendCountrySeries(');
const end = app.indexOf('function renderGovernmentTrends()', start);
assert.ok(start >= 0 && end > start);
const scope = {governmentTopicCodes: item => item.topics};
vm.runInNewContext(app.slice(start, end) + '\nthis.series=trendCountrySeries;this.selected=trendSelectedCountries;', scope);
const firstStart = app.indexOf('function firstPublishedDate(');
assert.ok(firstStart >= 0 && firstStart < start);
vm.runInNewContext('const MONITOR_START_DATE="2026-10-04";'+app.slice(firstStart,start)+'\nthis.firstPublished=firstPublishedDate;',scope);
const labelStart = app.indexOf('const governmentCountryLabel=');
const labelEnd = app.indexOf('function getGovernmentHighlights(', labelStart);
assert.ok(labelStart >= 0 && labelEnd > labelStart);
vm.runInNewContext(app.slice(labelStart, labelEnd) + '\nthis.countryLabel=governmentCountryLabel;', scope);

test('Europe totals exclude all benchmarks while each benchmark keeps its own denominator', () => {
  const items = [
    {country_code: 'NL', chartDate: '2026-10-05', topics: ['cyber']},
    {country_code: 'US', chartDate: '2026-10-05', topics: ['cyber', 'civil_protection']},
    {country_code: 'CA', chartDate: '2026-10-05', topics: ['cyber']},
    {country_code: 'CN', chartDate: '2026-10-05', topics: ['civil_protection']},
  ];
  const days = ['2026-10-05'];
  const topics = ['cyber', 'civil_protection'];
  const europe = scope.series('all', topics, items, days);
  const usa = scope.series('US', topics, items, days);
  assert.equal(europe.items, 1);
  assert.equal(europe.series.get('cyber')[0], 1);
  assert.equal(scope.series('all',topics,items,days,'share').series.get('cyber')[0], 100);
  assert.equal(usa.items, 1);
  assert.equal(usa.series.get('cyber')[0], 1);
  assert.equal(scope.series('US',topics,items,days,'share').series.get('cyber')[0], 100);
  assert.equal(scope.series('CA',topics,items,days).items,1);
  assert.equal(scope.series('CN',topics,items,days).items,1);
});

test('the USA benchmark appears only when selected', () => {
  assert.deepEqual(Array.from(scope.selected(['all', 'none', 'none'])), ['all']);
  assert.deepEqual(Array.from(scope.selected(['NL', 'DE', 'US'])), ['NL', 'DE', 'US']);
  assert.deepEqual(Array.from(scope.selected(['US', 'none', 'none'])), ['US']);
  assert.deepEqual(Array.from(scope.selected(['CA', 'CN', 'none'])), ['CA','CN']);
});

test('the shared launch date does not invent a USA share before its first official post', () => {
  const items=[
    {country_code:'NL',chartDate:'2026-10-04',published_date:'2026-10-04',classification_status:'provisional',topics:['cyber']},
    {country_code:'US',chartDate:'2026-10-05',published_date:'2026-10-05',classification_status:'provisional',topics:['cyber']},
  ];
  assert.equal(scope.firstPublished(items,'US'),'2026-10-05');
  assert.equal(scope.firstPublished(items,'NL'),'2026-10-04');
  const usa=scope.series('US',['cyber'],items,['2026-10-04','2026-10-05']);
  assert.equal(usa.series.get('cyber')[0],null);
  assert.equal(usa.series.get('cyber')[1],1);
});

test('government source and ticker labels identify the USA benchmark', () => {
  assert.equal(scope.countryLabel({country_code: 'US', country: 'United States'}), 'USA · BENCHMARK (White House)');
  assert.equal(scope.countryLabel({country_code: 'NL', country: 'Netherlands'}), 'Netherlands');
  assert.equal(scope.countryLabel({country_code: 'CA', country: 'Canada'}), 'Canada · BENCHMARK (federal releases)');
  assert.equal(scope.countryLabel({country_code: 'CN', country: 'China'}), 'China · BENCHMARK (government news)');
});

test('one AI series combines civilian and security evidence without double counting or filling gaps',()=>{
 const ai='artificial_intelligence',days=['a','b','c','d'];
 const rows=[
  {chartDate:'a',related:false,topics:[],is_ai_announcement:true},
  {chartDate:'a',related:true,topics:[ai,'cyber'],is_ai_announcement:true},
  {chartDate:'b',related:true,topics:[ai],is_ai_announcement:false},
  {chartDate:'d',related:true,topics:[ai]}
 ].map(x=>({...x,country_code:'GB',classification_status:'provisional'}));
 const items=rows.map(x=>({...x,chartTopics:scope.announcementTopics(x)}));
 const values=m=>Array.from(scope.series('GB',[ai],items,days,m).series.get(ai));
 assert.deepEqual(values(),[2,0,null,1]);
 assert.deepEqual(values('cumulative'),[2,2,null,3]);
 assert.deepEqual(values('share'),[100,200/3,null,75]);
 assert.deepEqual(rows[1].topics,[ai,'cyber']);
});
