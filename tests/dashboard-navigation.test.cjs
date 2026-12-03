const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('apps/dashboard/app.js','utf8');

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
 const scope={$,governmentData:{items},governmentSourceDirectory:{sources:[]},getGovernmentHighlights:()=>[],governmentCountryLabel:()=> 'USA',
  updateTrendCountries:noop,updateTrendTopics:noop,renderGovernmentTrends:noop,updateGovernmentTickerSpeed:noop,renderSceneCarousel:noop,
  location:{search:'',hash:'#government'},URLSearchParams,esc:String,human:String,num:String};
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
 vm.runInNewContext('let snapshotReady=true,refreshInFlight=false,lastRefreshAt=0;let governmentData={items:[],as_of:"2026-12-03T08:00:00Z"};let data={videos:[],batches:[],as_of:"2026-12-03T08:00:00Z"};function orderBatches(x){return x;}'+source.slice(start,end)+';this.refresh=refreshSnapshot;this.getGovernment=()=>governmentData;',scope);
 const pending=scope.refresh();await Promise.all(Array.from({length:12},()=>scope.refresh()));
 assert.equal(requests.length,1);
 resolveFirst({items:[],as_of:'2026-12-03T08:00:00Z'});await pending;
 assert.equal(requests.length,2);await scope.refresh();assert.equal(requests.length,2);
 now+=60001;scope.snapshotResponse=async()=>{throw Error('offline');};await scope.refresh();
 assert.equal(scope.getGovernment().as_of,'2026-12-03T08:00:00Z');
 now+=60001;scope.snapshotResponse=async()=>null;await scope.refresh();
 assert.equal(scope.getGovernment().as_of,'2026-12-03T08:00:00Z');
});
