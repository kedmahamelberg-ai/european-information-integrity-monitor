const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('apps/dashboard/app.js','utf8');

test('security-related headline does not switch to whole-sample views while coding waits',()=>{
 const start=source.indexOf('function sum('),end=source.indexOf('function dateLabel(',start);
 const scope={};vm.runInNewContext(source.slice(start,end)+';this.headline=headlineEngagement;',scope);
 const sampled=[{engagement:{views:100,likes:10}},{engagement:{views:200,likes:null}}];
 const pending=scope.headline([],true);
 assert.equal(pending.name,'security-related');assert.equal(pending.views.value,null);
 assert.equal(pending.likes.value,null);
 const coded=scope.headline([sampled[0]],false);
 assert.equal(coded.name,'security-related');assert.equal(coded.views.value,100);
});

test('comment analysis stays pending when English text exists but classification has not finished',()=>{
 const start=source.indexOf('function renderResponses('),end=source.indexOf('function renderMap(',start);
 const nodes=new Map();const $=selector=>{if(!nodes.has(selector))nodes.set(selector,{textContent:'',innerHTML:''});return nodes.get(selector);};
 const scope={$,MonitorMap:{responses:()=>({total:0}),latest:rows=>rows},num:String};
 vm.runInNewContext(source.slice(start,end)+';this.renderResponses=renderResponses;',scope);
 scope.renderResponses([{retained_comments:0,label:null}],true);
 assert.equal(nodes.get('#response-count').textContent,'COMMENTS PENDING');
 assert.match(nodes.get('#responses').innerHTML,/public comment counters/);
});

test('archived zero classifications are reported as pending rather than verified zero',()=>{
 const start=source.indexOf('function renderArchivedWeek('),end=source.indexOf('function sum(',start);
 const nodes=new Map();const $=selector=>{if(!nodes.has(selector))nodes.set(selector,{innerHTML:'',textContent:'',hidden:true});return nodes.get(selector);};
 const scope={$,data:{history_missing:[]},MONITOR_START_WEEK:'2026-W40',renderGovernment:()=>{},esc:String,num:String};
 vm.runInNewContext(source.slice(start,end)+';this.renderArchivedWeek=renderArchivedWeek;',scope);
 scope.renderArchivedWeek({id:'2026-W51',sampled_videos:375,classified_videos:0,security_related_videos:0});
 assert.match(nodes.get('#stats').innerHTML,/Classified videos<\/span><b>Pending/);
 assert.match(nodes.get('#situation-brief').innerHTML,/Do not interpret the missing classifications as zero/);
});

test('pagination reaches every saved record exactly once without an unbounded page',()=>{
 const start=source.indexOf('function pageWindow('),end=source.indexOf('function pageControls(',start);
 const scope={};vm.runInNewContext(source.slice(start,end)+';this.pageWindow=pageWindow;',scope);
 const rows=Array.from({length:5847},(_,id)=>({id})),seen=[];
 for(let page=0;page<Math.ceil(rows.length/50);page++){
  const result=scope.pageWindow(rows,page,50);assert.ok(result.items.length<=50);seen.push(...result.items.map(x=>x.id));
 }
 assert.deepEqual(seen,rows.map(x=>x.id));
 assert.equal(scope.pageWindow(rows,999,50).index,116);
 assert.equal(scope.pageWindow([],0,50).items.length,0);
});

test('government renderer limits actual article cards while retaining the complete filtered count',()=>{
 const nodes=new Map();const $=selector=>{if(!nodes.has(selector))nodes.set(selector,{value:'all',innerHTML:''});return nodes.get(selector);};
 const items=Array.from({length:6001},(_,id)=>({id:String(id),classification_status:'provisional',country_code:'US',related:true,published_date:'2026-12-03',url:'https://example.test/'+id}));
 const noop=()=>{};
 const scope={$,governmentDataLoaded:true,governmentData:{items},governmentSourceDirectory:{sources:[]},getGovernmentHighlights:()=>[],governmentCountryLabel:()=> 'USA',
  updateTrendCountries:noop,updateTrendTopics:noop,renderGovernmentTrends:noop,updateGovernmentTickerSpeed:noop,renderSceneCarousel:noop,
  location:{search:'',hash:'#government'},URLSearchParams,esc:String,human:String,num:String};
 vm.runInNewContext(source.slice(source.indexOf('function governmentPublicationDay('),source.indexOf('function governmentCoverageStart(')),scope);
 const start=source.indexOf('const GOVERNMENT_PAGE_SIZE='),end=source.indexOf('function renderRanking()',start);
 vm.runInNewContext(source.slice(start,end)+';this.render=renderGovernment;this.next=()=>governmentPage++;',scope);
 scope.render();
 assert.equal(($.call(null,'#government-source-list').innerHTML.match(/class="government-item"/g)||[]).length,50);
 assert.match($('#government-source-list').innerHTML,/6001 official communications/);
 scope.next();scope.render();assert.match($('#government-source-list').innerHTML,/id="release-50"/);
 $('#government-country').value='CA';scope.render();
 assert.equal(($('#government-source-list').innerHTML.match(/class="government-item"/g)||[]).length,0);
 assert.equal(items.length,6001);
});

test('focus and visibility refresh bursts share one request chain, then preserve data on failure',async()=>{
 const start=source.indexOf('async function refreshSnapshot(){'),end=source.indexOf('setInterval(refreshSnapshot',start);
 let now=100000,resolveFirst;const requests=[],rendered=[];
 class Clock extends Date{static now(){return now;}}
 const scope={Date:Clock,document:{hidden:false},$:()=>({open:false}),collectionDate:()=>'',governmentWatchDay:'',
  renderGovernment:()=>rendered.push('government'),renderMap:()=>{},snapshotResponse:path=>{
   requests.push(path);return requests.length===1?new Promise(resolve=>{resolveFirst=resolve;}):Promise.resolve({videos:[],batches:[],as_of:'2026-12-03T08:00:00Z'});
  }};
 vm.runInNewContext('let snapshotReady=true,refreshInFlight=false,lastRefreshAt=0,governmentLoadPromise=null;let governmentData={items:[],as_of:"2026-12-03T08:00:00Z"};let data={videos:[],batches:[],as_of:"2026-12-03T08:00:00Z"};function orderBatches(x){return x;}'+source.slice(start,end)+';this.refresh=refreshSnapshot;this.getGovernment=()=>governmentData;',scope);
 const pending=scope.refresh();await Promise.all(Array.from({length:12},()=>scope.refresh()));
 assert.equal(requests.length,1);
 resolveFirst({items:[],as_of:'2026-12-03T08:00:00Z'});await pending;
 assert.equal(requests.length,2);await scope.refresh();assert.equal(requests.length,2);
 now+=60001;scope.snapshotResponse=async()=>{throw Error('offline');};await scope.refresh();
 assert.equal(scope.getGovernment().as_of,'2026-12-03T08:00:00Z');
 now+=60001;scope.snapshotResponse=async()=>null;await scope.refresh();
 assert.equal(scope.getGovernment().as_of,'2026-12-03T08:00:00Z');
});

test('core navigation becomes ready while government data is still loading',async()=>{
 const nodes=new Map(),requests=[];const $=key=>{if(!nodes.has(key))nodes.set(key,{innerHTML:'',hidden:false,insertAdjacentHTML(){}});return nodes.get(key);};
 let governmentStarted=false;
 const scope={$,document:{documentElement:{dataset:{build:'test'}}},window:{},location:{hash:'#monitor',search:''},URLSearchParams,console,
  snapshotResponse:async path=>{requests.push(path);return path.startsWith('data.json')?{videos:[],inventory:[],batches:[],topic_labels:{}}:path.startsWith('countries')?[]:path.startsWith('assets/')?{features:[]}:path.startsWith('government-sources')?{sources:[]}:'';},
  renderBatchOptions(){},configureDateInputs(){},render(){},route(){},geometry(){},esc:String,human:String,
  loadGovernmentSnapshot(){governmentStarted=true;return new Promise(()=>{});}
 };
 const start=source.indexOf('async function init(){'),end=source.indexOf('async function loadGovernmentSnapshot(',start);
 vm.runInNewContext('let data,countries,governmentSourceDirectory,inventory,snapshotReady=false;'+source.slice(start,end)+';this.init=init;',scope);
 await scope.init();
 assert.equal(scope.window.monitorDataReady,true);assert.equal(governmentStarted,true);
 assert.equal(requests.some(p=>p.startsWith('government-data')||p.startsWith('government-display')),false);
 assert.equal($('#snapshot-status').hidden,true);
});

test('hidden government panels do not build trends or article cards',()=>{
 const nodes=new Map();const $=key=>{if(!nodes.has(key))nodes.set(key,{hidden:key==='#government',innerHTML:''});return nodes.get(key);};
 let trends=0;const noop=()=>{};
 const scope={$,governmentDataLoaded:true,governmentData:{items:[]},governmentSourceDirectory:{sources:[]},getGovernmentHighlights:()=>[],
 updateTrendCountries:()=>{trends++},updateTrendTopics:noop,renderGovernmentTrends:()=>{trends++},updateGovernmentTickerSpeed:noop,renderSceneCarousel:noop,
 location:{search:'',hash:'#monitor'},URLSearchParams,esc:String,human:String,num:String};
 const start=source.indexOf('const GOVERNMENT_PAGE_SIZE='),end=source.indexOf('function renderRanking()',start);
 vm.runInNewContext(source.slice(start,end)+';this.render=renderGovernment;',scope);scope.render();
 assert.equal(trends,0);assert.equal($('#government-source-list').innerHTML,'');
});

test('benchmark chart dates include October 1 without inventing a first record',()=>{
 const start=source.indexOf('function firstPublishedDate('),end=source.indexOf('function trendCountrySeries(',start),scope={MONITOR_START_DATE:'2026-10-04'};
 vm.runInNewContext(source.slice(start,end)+';this.first=firstPublishedDate;this.start=governmentCoverageStart;',scope);
 assert.equal(scope.start('CN'),'2026-10-01');assert.equal(scope.start('CA'),'2026-10-01');for(const code of ['all','US','AT','CH'])assert.equal(scope.start(code),'2026-10-01');
 assert.equal(scope.first([{country_code:'AT',published_at:'2026-09-30T22:00:00+00:00',human_reviewed:true}],'AT'),'2026-10-01');
 assert.equal(scope.first([{country_code:'AT',published_at:'2026-09-30T22:00:00+00:00',published_date:'2026-10-03'}],'AT'),'2026-10-03');
 assert.equal(scope.first([{country_code:'US',published_date:'2026-10-01'}],'US'),'2026-10-01');
 assert.equal(scope.first([{country_code:'CN',published_date:'2026-10-05'}],'CN'),'2026-10-05');
 assert.equal(scope.first([],'CN'),null);
});
