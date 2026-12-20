"use strict";
const $ = (s) => document.querySelector(s),
  esc = (s) =>
    String(s ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
const human = (s) =>
    String(s ?? "")
      .replaceAll("_", " ")
      .replace(/^./, (c) => c.toUpperCase()),
  num = (v) =>
    v == null
      ? "Unavailable"
      : Number(v).toLocaleString(undefined, { maximumFractionDigits: 0 });
function batchOrder(a,b){
 const parse=id=>{const m=String(id||'').match(/^(\d{4})-W(\d{1,2})$/);return m?{year:Number(m[1]),week:Number(m[2])}:null;};
 const aa=parse(a?.id),bb=parse(b?.id);
 if(aa&&bb)return aa.year-bb.year||aa.week-bb.week;
 return String(a?.id||'').localeCompare(String(b?.id||''),undefined,{numeric:true});
}
function orderBatches(items){return [...(items||[])].sort(batchOrder);}
const MONITOR_START_DATE='2026-10-04', MONITOR_START_WEEK='2026-W40';
function weekSpan(items){
 const ordered=orderBatches(items),first=ordered[0]?.id,last=ordered.at(-1)?.id;
 return first?first===last?first:`${first}–${last}`:'none available';
}
function availableWeeks(batches,history){
 const detailed=new Set((batches||[]).map(b=>b.id));
 return orderBatches([...(batches||[]),...(history||[]).filter(b=>!detailed.has(b.id))]);
}
function renderBatchOptions(){
 data.batches=orderBatches(data.batches);
 const detailed=new Set(data.batches.map(b=>b.id));
 const allWeeks=availableWeeks(data.batches,data.history);
 for(const id of ['batch','archive-batch']){
  const select=$('#'+id),selected=select.value,options=id==='batch'?allWeeks:data.batches;
  select.querySelectorAll('option:not([value="all"])').forEach(option=>option.remove());
  select.insertAdjacentHTML('beforeend',options.map(b=>`<option value="${esc(b.id)}">${esc(b.id)}${!detailed.has(b.id)?' · weekly totals only':''}</option>`).join(''));
  select.value=options.some(b=>b.id===selected)?selected:'all';
 }
}
function collectionDate(value){
 if(!value)return '';
 const parts=Object.fromEntries(new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Amsterdam',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(value)).map(part=>[part.type,part.value]));
 return `${parts.year}-${parts.month}-${parts.day}`;
}
let feedQueue=[], feedIndex=0, feedPaused=matchMedia("(prefers-reduced-motion: reduce)").matches;
let data = {videos:[], inventory:[], batches:[], collection:{}}, governmentData={items:[]}, governmentSourceDirectory={sources:[]}, countries=[], inventory=[], zoom=1;
let activeTrendLine=null, trendAutoChoice=null;
let sceneIndex=0;
const roles=["readiness","projecting_power","under_pressure"], colors={coverage:"#b9ee74", related:"#b9ee74", readiness:"#61d7bc", projecting_power:"#efb85b", under_pressure:"#f17a69"}, icons={readiness:"🛡", projecting_power:"⚔", under_pressure:"🎯"};
function project(lon, lat) {
  const my = (v) => Math.log(Math.tan(Math.PI / 4 + (v * Math.PI) / 360));
  return [
    ((lon + 25) / 95) * 960,
    ((my(72) - my(Math.max(-85, Math.min(85, lat)))) / (my(72) - my(32))) * 650,
  ];
}
function geometry(g) {
  const ps =
    g.type === "Polygon"
      ? [g.coordinates]
      : g.type === "MultiPolygon"
        ? g.coordinates
        : [];
  return ps
    .flatMap((p) =>
      p.map(
        (r) =>
          r
            .map((v, i) => {
              const [x, y] = project(...v);
              return `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`;
            })
            .join("") + "Z",
      ),
    )
    .join("");
}

function rows(geo=true, all=false) {
  return (all ? inventory : data.videos).filter(v =>
    ($("#batch").value === "all" || v.batch === $("#batch").value) &&
    MonitorMap.inDateRange(v,$("#date-range").value,$("#date-from").value,$("#date-to").value,data.as_of) &&
    (!geo || $("#country").value === "all" || v.countries.includes($("#country").value)) &&
    ($("#topic").value === "all" || v.label?.topics?.includes($("#topic").value)));
}
function archivedWeek(){
 const selected=$('#batch').value;
 return selected!=='all'&&!data.batches.some(b=>b.id===selected)?(data.history||[]).find(b=>b.id===selected):null;
}
function renderArchivedWeek(week){
 const pending=week.sampled_videos>0&&week.classified_videos===0;
 const counts=[['Sampled videos',week.sampled_videos],['Classified videos',week.classified_videos],['Security-related videos',week.security_related_videos]];
 $('#stats').innerHTML=counts.map(([label,value],index)=>`<div class="stat"><span>${esc(label)}</span><b>${pending&&index>0?'Pending':num(value)}</b><small>${pending&&index>0?'English evidence unavailable at last retained snapshot':'Verified weekly total'} · ${esc(week.id)}</small></div>`).join('');
 $('#situation-brief').innerHTML=`<strong>${esc(week.id)} · ARCHIVED WEEK</strong><span>${pending?'Classification pending when source detail expired':`${num(week.security_related_videos)} security-related of ${num(week.classified_videos)} classified videos`}</span><span>${pending?'Do not interpret the missing classifications as zero related videos or comments.':'Only verified weekly totals remain.'}</span>`;
 $('#historical-week-summary').innerHTML=`<h2>${esc(week.id)} · weekly totals</h2><p>${pending?'Only the sampled-video count was verified before the 30-day source retention period ended. Classification and audience analysis remained pending.':'The three counts above were preserved before the 30-day source retention period ended.'} Video links, engagement, comments, country and topic breakdowns are unavailable for this week. Choose a detailed week for the map and source panels.</p>${(data.history_missing||[]).includes(MONITOR_START_WEEK)?`<p>Monitoring began 4 October 2026 (${MONITOR_START_WEEK}); that launch week's totals could not be verified after retention.</p>`:''}`;
 $('#historical-week-summary').hidden=false;
 $('#snapshot').textContent=`ARCHIVED WEEKLY TOTAL · ${week.id}`;
 renderGovernment();
}
function sum(v,k){const ns=v.map(x=>x.engagement?.[k]).filter(x=>x!=null);return {value:ns.length?ns.reduce((a,b)=>a+b,0):null,n:ns.length};}
function headlineEngagement(related,pending){
 if(pending)return {name:'security-related',count:0,views:{value:null,n:0},likes:{value:null,n:0}};
 return {name:'security-related',count:related.length,views:sum(related,'views'),likes:sum(related,'likes')};
}
function dateLabel(){
 const mode=$('#date-range').value;
 if(mode!=='custom')return $('#date-range').selectedOptions[0].textContent;
 const from=$('#date-from').value||'earliest',to=$('#date-to').value||'latest';
 return `${from} to ${to} UTC`;
}
function configureDateInputs(){
 const dates=inventory.map(v=>(v.published_at||'').slice(0,10)).filter(Boolean).sort();
 const min=dates[0]||'',max=(data.as_of||'').slice(0,10)||dates.at(-1)||'';
 for(const id of ['date-from','date-to']){$('#'+id).min=min;$('#'+id).max=max;}
 if(!$('#date-from').value)$('#date-from').value=min;
 if(!$('#date-to').value)$('#date-to').value=max;
}
function bar(name,n,d){return `<div class="bar-row"><span>${esc(name)}</span><div class="bar-track"><div class="bar-fill" style="width:${d?n/d*100:0}%"></div></div><span>${n}/${d}</span></div>`;}
function state(v){return v.classification_status==="human_reviewed"?"Human validated":v.label?"AI · provisional":v.caption_state==="saved"?"Awaiting AI coding":v.caption_state==="incomplete"?"English transcript incomplete":v.caption_state==="blocked"?"Captions · access blocked":v.caption_state==="unavailable"?"English captions unavailable":"Captions · unverified";}
function thumbnail(v){return `https://i.ytimg.com/vi/${encodeURIComponent(v.id)}/mqdefault.jpg`;}
function render(){
 const summary=archivedWeek();
 $('#stats').classList.toggle('historical-stats',Boolean(summary));
 for(const id of ['date-range','country','topic','date-from','date-to'])$('#'+id).disabled=Boolean(summary);
 for(const selector of ['.command-grid','.ranking-panel','.coverage-details','.bottom-strip'])$(selector).hidden=Boolean(summary);
 $('#historical-week-summary').hidden=!summary;
 if(summary){renderArchivedWeek(summary);return;}
 const v=MonitorMap.unique(rows()), all=MonitorMap.latest(rows(true,true)), coded=v.filter(x=>x.label), related=coded.filter(x=>x.label.relevance==="related"), c=data.collection;
 const selectedInventory=MonitorMap.latest(rows(true,true)), selectedSaved=selectedInventory.filter(x=>x.caption_state==="saved").length;
 const selectedCoverage={sampled:selectedInventory.length,classified:selectedInventory.filter(x=>x.label).length,saved:selectedSaved,reviewed:selectedInventory.filter(x=>x.classification_status==="human_reviewed").length};
 const selectedResponses=MonitorMap.responses(v);
 const pendingSelection=selectedCoverage.sampled>0 && selectedCoverage.classified===0;
 $("#edition").textContent=`VERIFIED ${weekSpan(data.history)} · DETAIL ${weekSpan(data.batches)}`;
 $("#snapshot").textContent=`SNAPSHOT ${new Date(data.as_of).toLocaleString()}`;
 // Repeated weekly observations of one video must not inflate cumulative views.
 const uniqueRelated=[...related.reduce((m,x)=>{const old=m.get(x.id);if(!old||(x.engagement?.captured_at||'')>(old.engagement?.captured_at||''))m.set(x.id,x);return m;},new Map()).values()];
 const headline=headlineEngagement(uniqueRelated,pendingSelection);
 $("#stats").innerHTML=`<div class="stat"><span>Sampled YouTube videos in selection</span><b>${num(selectedCoverage.sampled)}</b><small><a href="#evidence">Browse sampled videos ↗</a> · ${pendingSelection?"classification pending":`${num(selectedCoverage.classified)} classified · ${num(uniqueRelated.length)} security-related`}</small></div><div class="stat stat-hero"><span>Views on ${headline.name} videos</span><b>${pendingSelection?'Pending':num(headline.views.value)}</b><small>${pendingSelection?'Awaiting English evidence and classification; sampled-video lifetime views appear below':`Lifetime views · ${headline.views.n}/${headline.count} counters available · not unique viewers`}</small></div><div class="stat"><span>Likes on ${headline.name} videos</span><b>${pendingSelection?'Pending':num(headline.likes.value)}</b><small>${pendingSelection?'Awaiting classification':`${headline.likes.n}/${headline.count} counters available`}</small></div>`;
 const missingText=Math.max(0,selectedCoverage.sampled-selectedCoverage.saved), pendingCoding=Math.max(0,selectedCoverage.saved-selectedCoverage.classified);
 const reviewedAllWeeks=data.review_history?.reviewed_videos_since_launch;
 const reviewHistoryNote=Number.isInteger(reviewedAllWeeks)?` Across all monitoring weeks, ${reviewedAllWeeks} videos have been human reviewed, including archived weeks.`:'';
 $(".coverage-details summary").textContent=`Data coverage · ${selectedCoverage.classified} of ${selectedCoverage.sampled} sampled sources classified · ${uniqueRelated.length} security-related · ${missingText} need English text · ${pendingCoding} have text and await valid classification`;
 const country=countries.find(x=>x.iso2===$("#country").value)?.country_name || "Europe";
 $("#focus-title").textContent=country;$("#map-focus").textContent=country.toUpperCase();
 const topics=Object.entries(data.topic_labels||{}).map(([k,n])=>[k,n,related.filter(x=>x.label.topics.includes(k)).length]).filter(x=>x[2]).sort((a,b)=>b[2]-a[2]);
 $("#topics").innerHTML=topics.slice(0,7).map(([k,n,count])=>`<button class="topic-button" data-topic="${esc(k)}"><span>${esc(n)}</span><b>${count}</b></button>`).join("") || '<p class="small">No coded topics for these filters.</p>';
 const lead=topics[0];
 $('#situation-brief').innerHTML=`<strong>WEEK AT A GLANCE</strong><span>${pendingSelection?`Evidence pending for ${selectedCoverage.sampled} sampled sources; ${selectedCoverage.saved} have saved English text and await coding`:lead?`Most observed topic: <b>${esc(lead[1])}</b> · ${lead[2]} security-related sources`:'No classified topic for this selection'}</span><span>${pendingSelection?'Comment analysis will appear after valid classifications':`<b>${selectedResponses.total}</b> comments analysed for message alignment and sentiment · ${selectedResponses.human_reviewed} human reviewed`}</span>`;
 renderGovernment();
 const health={saved:selectedSaved,blocked:selectedInventory.filter(x=>x.caption_state==='blocked').length,unavailable:selectedInventory.filter(x=>x.caption_state==='unavailable').length,incomplete:selectedInventory.filter(x=>x.caption_state==='incomplete').length,unverified:selectedInventory.filter(x=>x.caption_state==='unverified').length}, saved=selectedSaved;
 const selectedComments=MonitorMap.latest(rows()).reduce((n,x)=>n+(x.retained_comments||0),0);
 const recovery=data.caption_recovery||[], audio=recovery.some(x=>x.audio_configured);
 const stopped=recovery.some(x=>x.audio_stopped==='audio_access_unavailable');
 const recoveryNote=stopped?'Public audio retrieval is also blocked. These sources remain unclassified until evidence can be retrieved.':audio?'Automatic audio transcription is enabled. Missing audio can be recovered in bounded Sunday runs on the configured Mac.':'Audio recovery has not run in this snapshot.';
 $("#quality").innerHTML=`<div class="pipeline-line"><span>Sources in selection</span><b>${selectedCoverage.sampled}</b></div><div class="pipeline-line"><span>English text saved</span><b>${saved}</b></div><div class="pipeline-meter"><span style="width:${selectedCoverage.sampled?saved/selectedCoverage.sampled*100:0}%"></span></div><div class="pipeline-line warn"><span>Retrieval blocked</span><b>${health.blocked||0}</b></div><div class="pipeline-line warn"><span>No English access found</span><b>${health.unavailable||0}</b></div><div class="pipeline-line warn"><span>English transcript incomplete</span><b>${health.incomplete||0}</b></div><div class="pipeline-line"><span>Access unverified</span><b>${health.unverified||0}</b></div><p class="small">SELECTED WINDOW · ${pendingSelection?'Comment collection and analysis pending; zero published comments does not mean the sampled videos have none.':`${selectedComments} comments retained and published.`}<br>Weekly collection: Sunday 00:37 Europe/Amsterdam.<br>Saved-text classification follows recovered evidence.<br>YouTube may block caption requests even when a video has subtitles.<br>${esc(recoveryNote)}<br>AI coding is automatic once English text is saved. Human review is a separate quality sample.</p>`;
 $("#roles").innerHTML=roles.map(r=>`<div class="role" style="color:${colors[r]}"><span class="icon" aria-hidden="true">${icons[r]}</span><div>${esc(data.role_labels?.[r]||human(r))}<small>Sources portraying this role</small></div><b>${related.filter(x=>x.label.roles.some(z=>z.role===r&&($("#country").value==="all"||z.entity_code===$("#country").value))).length}</b></div>`).join("");
 const ex={comparative:"Comparative",endorsement:"Expert / testimonial",entertainment:"Entertainment / storytelling",mnemonic_devices:"Mnemonic devices"};
 $("#execution").innerHTML=Object.entries(ex).map(([k,n])=>{
   const present=related.filter(x=>x.label.execution[k]==="present").length;
   const absent=related.filter(x=>x.label.execution[k]==="absent_after_watching").length;
   const notObserved=related.filter(x=>x.label.execution[k]==="not_observed_in_transcript").length;
   const unassessable=related.filter(x=>x.label.execution[k]==="not_observable").length;
   const pending=related.length-present-absent-notObserved-unassessable;
   return bar(n,present,related.length)+`<p class="execution-coverage small">${present} present · ${notObserved} not observed in text · ${unassessable} cannot assess${absent ? ` · ${absent} confirmed absent after viewing` : ""}${pending ? ` · ${pending} awaiting assessment` : ""}</p>`;
 }).join("")+`<p class="small">Bars show confirmed presence / ${related.length} security-related videos. Not observed in text does not mean absent from the video. Categories can overlap.</p>`;
 renderResponses(rows(),pendingSelection);
 $("#engagement").innerHTML=`<div class="metric-grid">${[["Lifetime views","views"],["Likes","likes"],["YouTube-reported comments","total_comments"]].map(([name,k])=>{const s=sum(all,k);return `<div><b>${num(s.value)}</b><small>${name} · ${s.n}/${all.length} counters</small></div>`}).join("")}</div><p class="small">Counters cover every sampled video in this selection, including those awaiting English evidence. Views accumulated over each video's lifetime, not during the selected week; they are not unique viewers. YouTube-reported comments are distinct from comments retained and analysed by the Monitor.</p>`;
 $("#data-status").textContent=`${selectedCoverage.classified} of ${selectedCoverage.sampled} sampled sources have usable English text and valid classifications, including ${selectedCoverage.reviewed} human-reviewed video labels in this retained selection.${reviewHistoryNote} Of those classified sources, ${uniqueRelated.length} are security-related and appear in the security totals above. ${missingText} still need English text; ${pendingCoding} have text but await a valid classification. ${selectedResponses.total} comments are classified, including ${selectedResponses.human_reviewed} human-reviewed comment labels in this retained selection. AI results publish provisionally only after evidence and classification checks pass. Human corrections take precedence. This sample does not establish country-level public opinion or a trend.`;
 renderMap();renderRanking();renderFeed();if(!$('#evidence').hidden)renderEvidence();
}
const responseStyles={
 supports:{color:'#ffee38',shape:'▲'},opposes:{color:'#ff8c32',shape:'▼'},
 positive:{color:'#3ce7ef',shape:'◆'},negative:{color:'#ff69ad',shape:'✕'},
 mixed:{color:'#c58aff',shape:'■'},neutral:{color:'#f5f5ea',shape:'◇'},
 no_position:{color:'#c4cad4',shape:'□'},unrelated:{color:'#98a8bb',shape:'+'},unclear:{color:'#a6b6b1',shape:'?'}
};
function responseLegend(r){
 return [['alignment','Alignment with main message'],['sentiment','Comment sentiment']].map(([k,title])=>`<div class="response-title">${title}</div><div class="response-legend">${Object.entries(r[k]).map(([key,n])=>{const style=responseStyles[key]||responseStyles.unclear;return `<span><span class="response-symbol" style="color:${style.color}">${style.shape}</span> ${esc(human(key))} <b>${num(n)}</b></span>`}).join('')||'No classified comments'}</div>`).join('');
}
function renderResponses(v,pendingSelection=false){
 const r=MonitorMap.responses(v);
 const retained=MonitorMap.latest(v).reduce((n,x)=>n+(x.retained_comments||0),0);
 $('#response-count').textContent=pendingSelection?'COMMENTS PENDING':`${num(r.total)} COMMENTS`;
 $('#responses').innerHTML=pendingSelection?'<p class="small">This selection has no classified videos yet. YouTube’s public comment counters may be available below, but comments cannot be analysed for agreement or sentiment until complete English video evidence is recovered and the comment collection runs.</p>':responseLegend(r)+`<p class="small">${r.human_reviewed} human-reviewed · ${r.total-r.human_reviewed} AI-only. ${Math.max(0,retained-r.total)} retained comments in this selection await classification. Latest saved comments per unique video. Praise of presentation is separate from agreement with the main message. Counts describe retained comments, not population opinion.</p>`;
}
function renderMap(){
 const all=rows(), layer=$('#metric').value, field=$('#response-metric').value;
 const points=layer==='government'?[]:countries.map(c=>({...c,...MonitorMap.aggregate(all,c.iso2)})).filter(c=>c.count&&($('#country').value==='all'||$('#country').value===c.iso2));
 const max=Math.max(1,...points.map(c=>c.views.value||0));
 const responseMax=Math.max(1,...points.flatMap(c=>MonitorMap.mapCategories[field].map(k=>c.responses[field][k]||0)));
 $('#markers').innerHTML=points.map(c=>{
   const [x,y]=project(c.longitude,c.latitude), radius=c.views.value?Math.max(3,32*Math.sqrt(c.views.value/max)):3;
   const selected=$('#country').value===c.iso2?'selected':'';
   const attrs=`data-country="${c.iso2}" tabindex="0" role="button"`;
   const video=layer==='comments'?'':`<g class="marker video-marker ${selected}" ${attrs} data-measure="views" aria-label="${esc(c.country_name)}: ${num(c.views.value)} views, ${c.count} classified videos"><title>${esc(c.country_name)} · ${num(c.views.value)} views · ${c.count} classified videos</title><circle class="orbit" r="${radius+5}"/><circle r="${radius}"/><circle class="core" r="2"/></g>`;
   const values=Object.entries(c.responses[field]).filter(([key,n])=>n>0&&MonitorMap.mapCategories[field].includes(key));
   const symbols=layer==='videos'?'':values.map(([key,n],i)=>{
     const style=responseStyles[key]||responseStyles.unclear, size=MonitorMap.markerSize(n,responseMax);
     const dx=layer==='comments'?0:radius+size+9,dy=(i-(values.length-1)/2)*40;
     return `<g class="response-marker ${selected}" ${attrs} data-count="${n}" data-size="${size}" data-measure="${field}|${key}" transform="translate(${dx},${dy})" aria-label="${esc(c.country_name)}: ${n} ${esc(human(key))} comments"><title>${esc(c.country_name)} · ${esc(human(key))} · ${n} comments</title><rect x="${-size-2}" y="${-size-2}" width="${size*2+4}" height="${size*2+4}" fill="#070c0e" fill-opacity=".8"/><text class="response-glyph" text-anchor="middle" dominant-baseline="central" style="fill:${style.color};font-size:${size*2}px">${style.shape}</text></g>`;
   }).join('');
   if(!video&&!symbols)return '';
   return `<g transform="translate(${x},${y})">${video}${symbols}<text class="country-code" x="-7" y="${radius+16}">${c.iso2}</text></g>`;
 }).join('');
 const r=MonitorMap.responses(rows());
 $('#map-key').innerHTML=(!['comments','government'].includes(layer)?'<span class="video-key">● Classified videos · size follows views</span>':'')+(!['videos','government'].includes(layer)?Object.entries(r[field]).filter(([key,n])=>n>0&&MonitorMap.mapCategories[field].includes(key)).map(([key,n])=>{const style=responseStyles[key]||responseStyles.unclear;return `<span><b style="color:${style.color}">${style.shape}</b> ${esc(human(key))} ${num(n)}</span>`}).join(''):'');
 const govVisible=layer==='both'||layer==='government';
 const govByCountry=new Map();for(const item of governmentData.items||[]){if(['provisional','human_reviewed'].includes(item.classification_status)&&item.related===true)govByCountry.set(item.country_code,(govByCountry.get(item.country_code)||0)+1);}
 const maxGov=Math.max(1,...govByCountry.values());
 $('#government-markers').innerHTML=govVisible?countries.filter(c=>govByCountry.has(c.iso2)&&($('#country').value==='all'||$('#country').value===c.iso2)).map(c=>{const [x,y]=project(c.longitude,c.latitude),n=govByCountry.get(c.iso2),size=Math.round(13+14*Math.sqrt(n/maxGov));return `<g class="government-marker" transform="translate(${x},${y})" aria-label="${esc(c.country_name)}: ${n} related government communications"><title>${esc(c.country_name)} · ${n} related government communications</title><text x="9" y="-8" style="font-size:${size}px">★</text></g>`}).join(''):'';
 if(govVisible)$('#map-key').insertAdjacentHTML('beforeend',`<span><b class="gov-star">★</b> Related government communications · size follows count · ${num([...govByCountry.values()].reduce((a,b)=>a+b,0))}</span>`);
 $('#response-metric').disabled=layer==='videos'||layer==='government';
}
function scenePercent(count,total){return total?`${(100*count/total).toFixed(1)}%`:'—';}
function sceneTopTopics(items,denominator){
 const counts=new Map();
 for(const item of items)for(const topic of item.topics||[])counts.set(topic,(counts.get(topic)||0)+1);
 const leaders=[...counts].sort((a,b)=>b[1]-a[1]||(data.topic_labels?.[a[0]]||a[0]).localeCompare(data.topic_labels?.[b[0]]||b[0])).slice(0,3);
 return leaders.length?leaders.map(([topic,count],i)=>`<div class="scene-rank"><span class="scene-rank-number">0${i+1}</span><span class="scene-rank-name">${esc(data.topic_labels?.[topic]||human(topic))}</span><div class="scene-rank-track" aria-hidden="true"><span style="width:${denominator?Math.min(100,100*count/denominator):0}%"></span></div><b>${scenePercent(count,denominator)}</b></div>`).join(''):'<p class="scene-empty">No related narratives classified yet.</p>';
}
function showSceneSlide(){
 const host=$('#scene-slides');if(!host)return;
 [...host.children].forEach((slide,i)=>slide.hidden=i!==sceneIndex);
 [...$('#scene-dots').children].forEach((button,i)=>{button.setAttribute('aria-current',i===sceneIndex?'true':'false');button.setAttribute('aria-label',`${['Creator narratives','Audience response','Government narratives'][i]}${i===sceneIndex?' (current)':''}`);});
}
function renderSceneCarousel(){
 const relatedVideos=MonitorMap.unique(data.videos||[]).filter(v=>v.label?.relevance==='related');
 const videoTopics=relatedVideos.map(v=>({topics:[...new Set(v.label?.topics||[])]}));
 const responses=MonitorMap.responses(relatedVideos),alignment=responses.alignment||{};
 const alignedTotal=Object.values(alignment).reduce((sum,count)=>sum+(Number(count)||0),0);
 const supports=alignment.supports||0,opposes=alignment.opposes||0,other=Math.max(0,alignedTotal-supports-opposes);
 const governmentItems=(governmentData.items||[]).filter(x=>x.related===true&&['provisional','human_reviewed'].includes(x.classification_status));
 const governmentTopics=governmentItems.map(x=>({topics:governmentTopicCodes(x)}));
 const governmentLabels=governmentTopics.reduce((sum,x)=>sum+x.topics.length,0);
 $('#scene-slides').innerHTML=`<article class="scene-slide" role="group" aria-roledescription="slide" aria-label="1 of 3, creator narratives"><div class="scene-head"><span>01 / VIDEO CREATORS</span><strong>Top security narratives</strong></div><div class="scene-ranks">${sceneTopTopics(videoTopics,relatedVideos.length)}</div><p>${num(relatedVideos.length)} unique related videos · share of related videos; topics can overlap.</p></article>`+
 `<article class="scene-slide" role="group" aria-roledescription="slide" aria-label="2 of 3, audience response"><div class="scene-head"><span>02 / AUDIENCE RESPONSE</span><strong>Support and opposition</strong></div><div class="scene-response"><div><span>Supports message</span><b>${scenePercent(supports,alignedTotal)}</b><small>${num(supports)} comments</small></div><div><span>Opposes message</span><b>${scenePercent(opposes,alignedTotal)}</b><small>${num(opposes)} comments</small></div><div><span>Other / unclear</span><b>${scenePercent(other,alignedTotal)}</b><small>${num(other)} comments</small></div></div><p>${num(alignedTotal)} classified comments on related videos · retained audience sample, not a population poll.</p></article>`+
 `<article class="scene-slide" role="group" aria-roledescription="slide" aria-label="3 of 3, government narratives"><div class="scene-head"><span>03 / GOVERNMENT SOURCES</span><strong>Top official narratives</strong></div><div class="scene-ranks">${sceneTopTopics(governmentTopics,governmentLabels)}</div><p>${num(governmentItems.length)} related communications · share of ${num(governmentLabels)} related topic labels.</p></article>`;
 $('#scene-dots').innerHTML=['Creator narratives','Audience response','Government narratives'].map((name,i)=>`<button type="button" data-scene="${i}" aria-label="${name}">${i+1}</button>`).join('');
 showSceneSlide();
}
function governmentTopicCodes(item){
 return [...new Set((item.topics?.length?item.topics:[item.primary_narrative,...(item.secondary_narratives||[])]).filter(Boolean))];
}
function updateTrendCountries(){
 const available=new Set((governmentData.items||[]).map(x=>x.country_code));
 const options=countries.filter(c=>available.has(c.iso2)).sort((a,b)=>a.country_name.localeCompare(b.country_name));
 options.unshift({iso2:'US',country_name:'USA · benchmark (White House)'},{iso2:'CA',country_name:'Canada · benchmark (federal releases)'},{iso2:'CN',country_name:'China · benchmark (government news)'});
 for(const id of ['trend-country-1','trend-country-2','trend-country-3']){
  const select=$('#'+id),previous=select.value,initial=id==='trend-country-1'?'<option value="all">Europe · all countries</option>':'<option value="none">No comparison</option>';
  select.innerHTML=initial+options.map(c=>`<option value="${esc(c.iso2)}">${esc(c.country_name)}</option>`).join('');
  if([...select.options].some(o=>o.value===previous))select.value=previous;
 }
}
function trendTopicName(t){
 return t==='artificial_intelligence'?'Artificial intelligence':data.topic_labels?.[t]||human(t);
}
function updateTrendTopics(){
 const select=$('#trend-topic'),previous=select.value;
 const codes=[...new Set(['artificial_intelligence',...(governmentData.items||[]).filter(x=>x.related===true).flatMap(governmentTopicCodes)])].sort((a,b)=>trendTopicName(a).localeCompare(trendTopicName(b)));
 select.innerHTML='<option value="top">Main narratives</option><option value="all">All active narratives</option>'+codes.map(code=>`<option value="${esc(code)}">${esc(trendTopicName(code))}</option>`).join('');
 if([...select.options].some(o=>o.value===previous))select.value=previous;
}
function firstPublishedDate(items,code){
 const dates=(items||[]).filter(item=>item.country_code===code)
  .map(governmentPublicationDay).filter(date=>/^\d{4}-\d{2}-\d{2}$/.test(date)&&date>=governmentCoverageStart(code)).sort();
 return dates[0]||null;
}
function governmentPublicationDay(item){
 if(item.published_date)return item.published_date.slice(0,10);
 // Older signed Austrian rows retain local midnight as a UTC instant.
 const stamp=item.published_at||'';
 if(item.country_code==='AT'&&Number.isFinite(Date.parse(stamp))){
  return new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Vienna',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(stamp));
 }
 return stamp.slice(0,10);
}
function governmentCoverageStart(){return '2026-10-01';}
function trendCountrySeries(code,topics,items,days,measure='daily'){
 const daily=new Map(days.map(day=>[day,{records:0,counts:new Map()}]));
 let records=0;
 const counts=new Map(),series=new Map(topics.map(t=>[t,[]]));
 for(const item of items){
  if(code==='all'?['US','CA','CN'].includes(item.country_code):item.country_code!==code)continue;
  const bucket=daily.get(item.chartDate);
  if(!bucket)continue;
  bucket.records++;
  const codes=item.chartTopics??governmentTopicCodes(item);
  for(const topic of codes)bucket.counts.set(topic,(bucket.counts.get(topic)||0)+1);
 }
 for(const day of days){
  const bucket=daily.get(day);
  records+=bucket.records;
  for(const topic of topics){
   const n=bucket.counts.get(topic)||0,sum=(counts.get(topic)||0)+n;
   counts.set(topic,sum);
   const v=measure==='daily'?n:measure==='cumulative'?sum:records?100*sum/records:null;
   series.get(topic).push(bucket.records?v:null);
  }
 }
 return {code,items:records,counts,series,daily};
}
function trendSelectedCountries(chosen){
 return [...new Set(chosen.filter(code=>code&&code!=='none'))];
}
function announcementTopics(x){
 const topics=x.related===true&&['provisional','human_reviewed'].includes(x.classification_status)?governmentTopicCodes(x):[];
 // An explicit civilian or security AI decision overrides the legacy topic.
 // Only the chart changes. The research labels remain untouched.
 if(x.is_ai_announcement===false)return topics.filter(t=>t!=='artificial_intelligence');
 if(x.is_ai_announcement===true&&!topics.includes('artificial_intelligence'))topics.push('artificial_intelligence');
 return topics;
}
function renderGovernmentTrends(){
 const measure=$('#trend-measure').value,percent=measure==='share';
 const dated=(governmentData.items||[]).map(x=>({country_code:x.country_code,chartDate:governmentPublicationDay(x),chartTopics:announcementTopics(x)}))
  .filter(x=>/^\d{4}-\d{2}-\d{2}$/.test(x.chartDate)&&x.chartDate>=governmentCoverageStart(x.country_code));
 const chartHost=$('#government-trend-charts'),legend=$('#government-trend-legend');
 if(!dated.length){chartHost.innerHTML='<p class="empty">Narrative dynamics will appear when related government communications are classified.</p>';legend.innerHTML='';return;}
 const selectedCountries=trendSelectedCountries(['trend-country-1','trend-country-2','trend-country-3'].map(id=>$('#'+id).value));
 const allDates=dated.map(x=>x.chartDate).sort(),first=selectedCountries.map(governmentCoverageStart).sort()[0]||MONITOR_START_DATE,last=allDates.at(-1),range=$('#trend-range').value;
 let from=first,to=last;
 if(range==='7'||range==='30')from=new Date(Date.parse(last+'T00:00:00Z')-(Number(range)-1)*86400000).toISOString().slice(0,10);
 if(range==='custom'){from=$('#trend-from').value||first;to=$('#trend-to').value||last;}
 from=from<first?first:from;to=to>last?last:to;
 if(from>to){chartHost.innerHTML='<p class="empty">Choose a start date on or before the end date.</p>';legend.innerHTML='';return;}
 const days=[];for(let d=Date.parse(from+'T00:00:00Z'),end=Date.parse(to+'T00:00:00Z');d<=end;d+=86400000)days.push(new Date(d).toISOString().slice(0,10));
 const selected=dated.filter(x=>x.chartDate>=from&&x.chartDate<=to),topics=[...new Set(dated.flatMap(x=>x.chartTopics))].sort();
 if(!topics.includes('artificial_intelligence'))topics.push('artificial_intelligence');
 const colorFor=(topic)=>{const index=Object.keys(data.topic_labels||{}).sort().indexOf(topic);return `hsl(${Math.round(((index<0?topic.split('').reduce((n,c)=>n+c.charCodeAt(0),0):index)*137.508)%360)} 78% 68%)`;};
 const countryName=code=>code==='all'?'Europe · all collected countries':({US:'USA · BENCHMARK (White House)',CA:'Canada · BENCHMARK (federal releases)',CN:'China · BENCHMARK (government news)'})[code]||countries.find(c=>c.iso2===code)?.country_name||code;
 const comparison=selectedCountries.length>1,cohorts=selectedCountries.map(code=>trendCountrySeries(code,topics,selected,days,measure));
 const cohortItems=selected.filter(item=>selectedCountries.some(code=>code==='all'?!['US','CA','CN'].includes(item.country_code):item.country_code===code));
 const frequency=new Map(topics.map(t=>[t,cohortItems.reduce((n,item)=>n+Number(item.chartTopics.includes(t)),0)]));
 const ranked=topics.filter(t=>frequency.get(t)>0).sort((a,b)=>frequency.get(b)-frequency.get(a)||(data.topic_labels?.[a]||a).localeCompare(data.topic_labels?.[b]||b));
 const comparedRanked=ranked.filter(t=>cohorts.some(c=>(c.counts.get(t)||0)>0)).sort((a,b)=>cohorts.filter(c=>(c.counts.get(b)||0)>0).length-cohorts.filter(c=>(c.counts.get(a)||0)>0).length||cohorts.reduce((n,c)=>n+(c.counts.get(b)||0)-(c.counts.get(a)||0),0));
 let choice=$('#trend-topic').value;
 if(comparison&&(choice==='top'||choice==='all')&&comparedRanked.length){trendAutoChoice=choice;choice=comparedRanked[0];$('#trend-topic').value=choice;activeTrendLine=null;}
 const measureName={daily:'Daily volume',cumulative:'Cumulative volume',share:'Relative share'}[measure];
 const unit='announcements';
 $('#government-trends-description').textContent=({daily:'Each point counts matching announcements published that day.',cumulative:'Each point totals matching announcements since the selected start date.',share:'Matching announcements as a percentage of all collected communications since the selected start date.'})[measure]+(choice==='artificial_intelligence'?' Includes civilian and security uses of AI.':'')+' Gaps mean no records collected. Zero means no identified matches.';
 const visibleTopics=choice==='top'?ranked.slice(0,8):choice==='all'?ranked:topics.includes(choice)?[choice]:[];
 const countryColors=['#86dafa','#cc9df3','#80b9db'];
 const cohortColor=(cohort,i)=>({US:'#ffce62',CA:'#bd9cff',CN:'#eea6a1'})[cohort.code]||countryColors[i%countryColors.length];
 const seriesDefs=comparison?cohorts.map((cohort,i)=>({key:`${choice}|${cohort.code}`,topic:choice,code:cohort.code,label:countryName(cohort.code),color:cohortColor(cohort,i),dash:({US:'',CA:'8 5',CN:'2 5'})[cohort.code]??['8 5','2 5','12 4'][i%3],benchmark:['US','CA','CN'].includes(cohort.code),cohort,count:cohort.counts.get(choice)||0,values:cohort.series.get(choice)||[]})).filter(s=>s.values.some(v=>v!==null)):visibleTopics.map(topic=>({key:`${topic}|${cohorts[0].code}`,topic,code:cohorts[0].code,label:trendTopicName(topic),color:colorFor(topic),dash:'',cohort:cohorts[0],count:cohorts[0].counts.get(topic)||0,values:cohorts[0].series.get(topic)||[]})).filter(s=>s.values.some(v=>v!==null));
 const maxValue=Math.max(0,...seriesDefs.flatMap(s=>s.values.filter(v=>v!==null)));
 const stepBase=10**Math.floor(Math.log10(Math.max(1,maxValue/5)));
 const tickStep=percent&&maxValue<=2?0.5:stepBase*[1,2,5,10].find(n=>n*stepBase>=maxValue/5);
 const axisMax=Math.max(2*tickStep,Math.ceil(maxValue/tickStep)*tickStep);
 const w=1000,h=300,left=55,right=25,top=26,bottom=48,plotW=w-left-right,plotH=h-top-bottom;
 const x=i=>left+(days.length===1?plotW/2:i*plotW/(days.length-1)),y=value=>top+plotH*(1-value/axisMax);
 const fmt=v=>v==null?'—':percent?v.toFixed(1)+'%':num(v);
 const period=s=>percent?100*s.count/(s.cohort.items):s.count;
 const grid=Array.from({length:Math.floor(axisMax/tickStep)+1},(_,i)=>i*tickStep).map(v=>`<line x1="${left}" y1="${y(v)}" x2="${w-right}" y2="${y(v)}" class="trend-grid"/><text x="${left-10}" y="${y(v)+4}" text-anchor="end" class="trend-axis">${fmt(v)}</text>`).join('');
 const intervals=Math.min(5,days.length-1),tickIndexes=intervals?[...new Set(Array.from({length:intervals+1},(_,i)=>Math.round(i*(days.length-1)/intervals)))]:[0];
 const ticks=tickIndexes.map(i=>`<text x="${x(i)}" y="${h-14}" text-anchor="${i===0?'start':i===days.length-1?'end':'middle'}" class="trend-axis">${esc(new Intl.DateTimeFormat('en-GB',{day:'2-digit',month:'short',timeZone:'UTC'}).format(new Date(days[i]+'T12:00:00Z')))}</text>`).join('');
 const paths=seriesDefs.map(s=>{
  const active=activeTrendLine===s.key,points=s.values.map((v,i)=>v===null?null:[i,v]).filter(Boolean);
  const path=points.map(([i,v])=>`${s.values[i-1]==null?'M':'L'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
  const dots=points.map(([i,v])=>`<circle cx="${x(i)}" cy="${y(v)}" r="${active?4:3}" fill="${s.color}" data-trend-key="${esc(s.key)}"><title>${days[i]} · ${esc(s.label)} · ${fmt(v)} · ${s.cohort.daily.get(days[i]).records} collected that day</title></circle>`).join('');
  return `<g opacity="${active||!activeTrendLine?'1':'.25'}"><path d="${path}" fill="none" stroke="${s.color}" stroke-width="${active?4:2.5}" stroke-dasharray="${s.dash}" stroke-linecap="round" stroke-linejoin="round"/><path d="${path}" class="trend-hit" data-trend-key="${esc(s.key)}" tabindex="0" role="button" aria-label="${esc(s.label)} · period ${fmt(period(s))}"/>${dots}</g>`;
 }).join('');
 const active=seriesDefs.find(s=>s.key===activeTrendLine);
 const focus=active?`<div class="trend-focus" role="status"><strong>${esc(active.label)}</strong><b>${fmt(period(active))}</b><span>${active.count} of ${active.cohort.items} ${unit} in this period</span></div>`:'<p class="trend-hint">Select a series to highlight it. Legend values cover the full selected period.</p>';
 const valueFor=c=>{const n=c.items;return n?(c.counts.get(choice)||0)*(percent?100/n:1):null;};
 const barMax=Math.max(1,...cohorts.map(c=>valueFor(c)||0));
 const bars=comparison?`<div class="trend-compare-bars"><h3>${percent?'Period share':'Period total'} · ${esc(trendTopicName(choice))}</h3>${cohorts.map((c,i)=>{const v=valueFor(c);return `<div class="trend-bar-row"><span>${esc(countryName(c.code))}</span><div class="trend-bar-track"><i style="width:${100*(v||0)/barMax}%;background:${cohortColor(c,i)}"></i></div><b>${fmt(v)}</b><small>${c.counts.get(choice)||0} / ${c.items}</small></div>`;}).join('')}<p>Matching / total ${unit} · Bars scale to the highest value.</p></div>`:'';
 const title=comparison?trendTopicName(choice):countryName(cohorts[0].code);
 const table=seriesDefs.length?`<details><summary>Daily data · ${esc(measureName)}</summary><div style="overflow:auto;max-height:22rem"><table><thead><tr><th>Date</th>${seriesDefs.map(s=>`<th scope="col">${esc(s.label)}</th>`).join('')}</tr></thead><tbody>${days.map((day,i)=>`<tr><th scope="row">${day}</th>${seriesDefs.map(s=>`<td>${fmt(s.values[i])}</td>`).join('')}</tr>`).join('')}</tbody></table></div></details>`:'';
 chartHost.innerHTML=`<div class="trend-panel"><div class="trend-panel-title"><strong>${esc(title)} · ${measureName}</strong></div>${seriesDefs.length?`<svg viewBox="0 0 ${w} ${h}" role="group" aria-label="${measureName}, ${esc(from)} to ${esc(to)}">${grid}${ticks}${paths}</svg>${focus}${bars}${table}`:'<p class="empty">No usable observations for this selection.</p>'}</div>`;
 legend.innerHTML=seriesDefs.map(s=>`<button type="button" class="${s.benchmark?'trend-benchmark':''}" data-trend-key="${esc(s.key)}" aria-pressed="${activeTrendLine===s.key}"><i style="background:${s.color}"></i><span>${esc(s.label)}</span><b>${fmt(period(s))}</b></button>`).join('')+cohorts.filter(c=>!(c.items)).map(c=>`<span class="trend-benchmark-pending">${esc(countryName(c.code))} · No ${unit} collected</span>`).join('');
}
// Pick each country's newest related story from today or yesterday in Amsterdam.
// Recency, citizen-facing security topics and explicit European scope guide placement;
// these are display preferences, never changes to the research classification.
function buildGovernmentHighlights(items, previous=[], random=Math.random, now=Date.now()){
 const today=collectionDate(now);
 const yesterday=new Date(Date.parse(today+'T12:00:00Z')-86400000).toISOString().slice(0,10);
 const publishedDay=item=>{
  if(item.published_date)return /^\d{4}-\d{2}-\d{2}$/.test(item.published_date)?item.published_date:'';
  const date=Date.parse(item.published_at||'');
  return Number.isFinite(date)?collectionDate(date):'';
 };
 const citizenTopics=new Set(['water','energy','food_security','critical_infrastructure','health_biosecurity','economic_financial_security','cyber','civil_protection','armed_conflict','military_defence','nuclear_cbrn','terrorism_organised_crime']);
 const seen=new Set(), groups=new Map();
 const weight=item=>{
  const date=Date.parse(item.published_at||item.published_date||'');
  const age=Number.isFinite(date)?Math.max(0,(now-date)/86400000):30;
  const citizen=governmentTopicCodes(item).some(topic=>citizenTopics.has(topic));
  const european=/\b(europe(?:an)?|eu|nato|cross.border|ukraine)\b/i.test([item.ticker_message,item.english_summary].filter(Boolean).join(' '));
  return (1+4*Math.exp(-age/4))*(citizen?1.8:1)*(european?1.4:1);
 };
 const rank=item=>-Math.log(Math.max(Number.MIN_VALUE,random()))/weight(item);
 for(const item of items){
  if(item.related!==true||!['provisional','human_reviewed'].includes(item.classification_status)||!item.url||!item.country_code||seen.has(item.url))continue;
  const day=publishedDay(item);
  if(day!==today&&day!==yesterday)continue;
  const timestamp=Date.parse(item.published_at||'');
  if(item.publication_precision!=='day'&&Number.isFinite(timestamp)&&timestamp>now)continue;
  seen.add(item.url);
  if(!groups.has(item.country_code))groups.set(item.country_code,[]);
  groups.get(item.country_code).push(item);
 }
 const picks=[...groups.values()].map(group=>{
  const newestDay=group.map(publishedDay).sort().at(-1);
  const latest=group.filter(item=>publishedDay(item)===newestDay);
  const fresh=latest.filter(item=>!previous.includes(item.url));
  return (fresh.length?fresh:latest).map(item=>({item,rank:rank(item)})).sort((a,b)=>a.rank-b.rank)[0].item;
 }).map(item=>({item,rank:rank(item)})).sort((a,b)=>a.rank-b.rank).map(x=>x.item);
 // Avoid repeating the previous opening stories where alternatives exist.
 const fresh=picks.filter(item=>!previous.includes(item.url));
 const repeated=picks.filter(item=>previous.includes(item.url));
 return [...fresh.slice(0,3),...fresh.slice(3),...repeated];
}
let governmentWatchSource=null, governmentWatchDay='', governmentWatchHighlights=[];
const governmentCountryLabel=item=>({US:'USA · BENCHMARK (White House)',CA:'Canada · BENCHMARK (federal releases)',CN:'China · BENCHMARK (government news)'})[item.country_code]||item.country;
function getGovernmentHighlights(items, now=Date.now()){
 const day=collectionDate(now);
 if(governmentWatchSource===items&&governmentWatchDay===day)return governmentWatchHighlights;
 let previous=[];
 try{const saved=JSON.parse(localStorage.getItem('esm-government-watch-opening')||'[]');if(Array.isArray(saved))previous=saved;}catch{}
 governmentWatchHighlights=buildGovernmentHighlights(items,previous,Math.random,now);
 governmentWatchSource=items;
 governmentWatchDay=day;
 try{localStorage.setItem('esm-government-watch-opening',JSON.stringify(governmentWatchHighlights.slice(0,3).map(x=>x.url)));}catch{}
 return governmentWatchHighlights;
}

function updateGovernmentTickerSpeed(){
 const track=$('#government-ticker .ticker-track');
 // Hidden routes have no measurable width. Measure again after Situation Room is shown.
 if(!track||$('#monitor').hidden||!track.scrollWidth)return;
 track.style.animationDuration=Math.max(120,Math.ceil(track.scrollWidth/2/28))+'s';
}

const GOVERNMENT_PAGE_SIZE=50, EVIDENCE_PAGE_SIZE=48;
let governmentPage=0, evidencePage=0, governmentFilterKey='', evidenceFilterKey='', governmentRecordLocated=false;
function pageWindow(items,page,size){
 const index=Math.max(0,Math.min(page,Math.max(0,Math.ceil(items.length/size)-1)));
 return {index,start:index*size,items:items.slice(index*size,(index+1)*size)};
}
function pageControls(kind,page,total,size){
 return '<nav class="result-pages" aria-label="'+kind+' pages"><button type="button" data-page="'+kind+'" data-step="-1" '+(page===0?'disabled':'')+'>Previous</button><span role="status">'+(total?page*size+1:0)+'–'+Math.min(total,(page+1)*size)+' of '+num(total)+'</span><button type="button" data-page="'+kind+'" data-step="1" '+((page+1)*size>=total?'disabled':'')+'>Next</button></nav>';
}
function renderGovernment(){
 if(!governmentDataLoaded){$('#government-source-list').textContent='Loading government communications…';$('#government-ticker').textContent='GOVERNMENT WATCH · Loading communications…';return;}
 if(!$('#government').hidden){updateTrendCountries();updateTrendTopics();renderGovernmentTrends();}
 const items=(governmentData.items||[]).filter(x=>['provisional','human_reviewed'].includes(x.classification_status)), related=items.filter(x=>x.related===true);
 const pendingSources=(governmentSourceDirectory.sources||[]).filter(x=>x.collection_status==='pending');
 $('#government-pending').innerHTML=pendingSources.length?'<button type="button" id="government-pending-open" aria-haspopup="dialog" aria-controls="government-pending-dialog"><span>Pending collection <b>'+pendingSources.length+' countries</b></span><span>View sources ↗</span></button>':'';
 $('#government-pending-list').innerHTML=pendingSources.map(x=>'<a href="'+esc(x.url)+'" target="_blank" rel="noopener"><b>'+esc(x.name)+'</b><span>Pending ↗</span></a>').join('');
 if(pendingSources.length)$('#government-pending-open').onclick=()=>$('#government-pending-dialog').showModal();
 const highlights=getGovernmentHighlights(governmentData.items||[]);
 $('#government-ticker').innerHTML=highlights.length?'<span class="ticker-label"><span>GOVERNMENT WATCH<br>'+highlights.length+' '+(highlights.length===1?'COUNTRY':'COUNTRIES')+'</span></span><div class="ticker-window"><div class="ticker-track">'+[...highlights,...highlights].map(x=>'<a href="'+esc(x.url)+'" target="_blank" rel="noopener" title="'+esc(governmentCountryLabel(x))+' · '+esc(x.title)+'"><b>'+esc(governmentCountryLabel(x))+'</b> '+esc(x.ticker_message||x.english_summary||x.title)+'</a>').join('')+'</div></div>':'<span class="ticker-label">GOVERNMENT WATCH</span><span class="ticker-empty">No classified related announcements published today or yesterday (Amsterdam).</span>';
 updateGovernmentTickerSpeed();
 if($('#government').hidden){renderSceneCarousel();return;}
 const country=$('#government-country')?.value||'all', narrative=$('#government-narrative')?.value||'all', review=$('#government-review')?.value||'all';
 const filtered=items.filter(x=>(country==='all'||x.country_code===country)&&(narrative==='all'||[x.primary_narrative,...(x.secondary_narratives||[])].includes(narrative))&&(review==='all'||x.classification_status===review));
 const filterKey=[country,narrative,review].join('|');if(filterKey!==governmentFilterKey){governmentPage=0;governmentFilterKey=filterKey;}
 const requested=new URLSearchParams(location.search).get('record');
 if(requested&&location.hash==='#government'&&!governmentRecordLocated){const index=filtered.findIndex(x=>x.id===requested);if(index>=0){governmentPage=Math.floor(index/GOVERNMENT_PAGE_SIZE);governmentRecordLocated=true;}}
 const page=pageWindow(filtered,governmentPage,GOVERNMENT_PAGE_SIZE);governmentPage=page.index;
 const dates=filtered.map(governmentPublicationDay).filter(x=>/^\d{4}-\d{2}-\d{2}$/.test(x)).sort();
 const publishedRange=dates.length?dates[0]+' to '+dates.at(-1):'no dated records';
 const latestSourceCutoff=governmentData.latest_source_collection_cutoff;
 const collectionNote=latestSourceCutoff?' · latest successful source check: '+new Date(latestSourceCutoff).toLocaleString('en-GB',{timeZone:'Europe/Amsterdam'})+' Amsterdam (source cutoffs vary)':'';
 if($('#government-source-list'))$('#government-source-list').innerHTML='<p class="panel-note">'+filtered.length+' official communications · '+filtered.filter(x=>x.related===true).length+' marked related · published '+esc(publishedRange)+esc(collectionNote)+' · routine human audit sample: 3%.</p>'+page.items.map(x=>'<article class="government-item" id="release-'+esc(x.id)+'" tabindex="-1"><div class="government-item-head"><span>'+esc(governmentCountryLabel(x))+' · '+esc(governmentPublicationDay(x)||'date unavailable')+(x.publication_precision==='day'?' · date only':'')+'</span><span class="source-state '+(x.classification_status==='human_reviewed'?'':'pending')+'">'+esc(human(x.classification_status||'unclassified'))+'</span></div><h2><a href="'+esc(x.url)+'" target="_blank" rel="noopener">'+esc(x.ticker_message||x.english_summary||x.title)+' ↗</a></h2><p>'+esc(x.english_summary||x.ticker_message||(x.source_revision_pending?'Source review pending.':'Awaiting English translation and classification.'))+'</p>'+(x.primary_narrative?'<div class="government-label"><b>'+esc(human(x.primary_narrative))+'</b>'+(x.secondary_narratives||[]).map(n=>'<span>'+esc(human(n))+'</span>').join('')+'<small>'+(x.source_reviewed?'Source checked':Number.isFinite(x.confidence)?Math.round(x.confidence*100)+'% confidence':'Provisional')+' · '+esc(x.short_rationale||'')+'</small></div>':'')+'<details><summary>Classification rationale and source</summary><p>'+esc(x.short_rationale||'Translation is applied before classification; the source translation is not republished.')+'</p><p class="small">Original title: '+esc(x.title)+'<br>Official source: <a href="'+esc(x.url)+'" target="_blank" rel="noopener">'+esc(x.url)+'</a>'+(x.full_source_url&&/^https:\/\//.test(x.full_source_url)?'<br>Full official document: <a href="'+esc(x.full_source_url)+'" target="_blank" rel="noopener">'+esc(x.full_source_url)+'</a>':'')+'</p></details></article>').join('')+pageControls('government',governmentPage,filtered.length,GOVERNMENT_PAGE_SIZE);
 renderSceneCarousel();
}
function renderRanking(){
 const alignment=$('#rank-alignment').value, sentiment=$('#rank-sentiment').value;
 const result=MonitorMap.ranking(rows(false),countries,alignment,sentiment);
 const period=`${$('#batch').selectedOptions[0].textContent} · ${dateLabel()}`,topic=$('#topic').selectedOptions[0].textContent;
 $('#ranking-total').textContent=result.available?`${num(result.total)} MATCHING COMMENTS`:'JOINT COUNTS UNAVAILABLE';
 $('#ranking-context').textContent=`${period} · ${topic}. All countries are ranked, independently of the country selector above. Both filters apply to the same comment.`;
 if(!result.available){$('#ranking-denominator').textContent='';$('#country-ranking').innerHTML='<p class="small">Combined filters need the updated public snapshot. No intersection is inferred from separate alignment and sentiment totals.</p>';return;}
 $('#ranking-denominator').textContent=result.total?`Percentage = comments linked to this country ÷ ${num(result.total)} matching comments in this window. A video may substantively cover several countries, so shares overlap and need not sum to 100%. Country tags are not audience locations.`:'No comments match these filters. Percentages are unavailable, not zero evidence of a response.';
 $('#country-ranking').innerHTML=result.rows.map((c,i)=>`<div class="ranking-row ${$('#country').value===c.iso2?'rank-selected':''}"><span class="rank-position">${i+1}</span><span class="rank-name">${esc(c.country_name)}</span><div class="ranking-track" aria-hidden="true"><span style="width:${c.percentage||0}%"></span></div><b>${c.percentage===null?'—':c.percentage.toFixed(1)+'%'}</b><span class="rank-count">${num(c.count)} comments</span></div>`).join('');
}
function showCountry(code,measure){
 const country=countries.find(c=>c.iso2===code);if(!country)return;
 const result=MonitorMap.aggregate(rows(false),code), r=result.responses;
 const period=`${$('#batch').selectedOptions[0].textContent} · ${dateLabel()}`, topic=$('#topic').selectedOptions[0].textContent;
 const focus=measure==='views'?`${num(result.views.value)} lifetime views`: (()=>{const [field,key]=(measure||'').split('|');return `${num(r[field]?.[key]||0)} comments · ${human(key)}`;})();
 $('#country-detail').innerHTML=`<span class="eyebrow">${esc(code)} / ${esc(period)} / ${esc(topic)}</span><h2 id="country-title">${esc(country.country_name)}</h2><p class="country-highlight">${esc(focus)}</p><div class="country-metrics"><div><b>${num(result.count)}</b><small>Unique classified videos</small></div><div><b>${num(result.related)}</b><small>Security-related videos</small></div><div><b>${num(result.views.value)}</b><small>Lifetime views · ${result.views.n}/${result.count} counters</small></div><div><b>${num(result.likes.value)}</b><small>Likes · ${result.likes.n}/${result.count} counters</small></div><div><b>${num(r.total)}</b><small>Classified comments</small></div><div><b>${num(r.human_reviewed)}</b><small>Human-reviewed comments</small></div></div>${responseLegend(r)}<p class="small">Countries addressed in the selected content, not audience location. A video may cover several countries, so country totals overlap. All retained weeks use one latest snapshot per video. Lifetime views are not unique people or views gained during this window. Data are retained for 30 days.</p>`;
 $('#country-dialog').showModal();
}
function renderFeed(){const mode=$("#feed-mode").value;
 const sorted=rows(true,true).filter(x=>mode==='all'||(mode==='coded'?x.label:!x.label)).sort((a,b)=>Number(!!b.label)-Number(!!a.label)||(b.engagement?.views||0)-(a.engagement?.views||0));
 // Round-robin countries so the cycle does not stay on one country's sources.
 const buckets=new Map();for(const v of sorted){const key=v.countries[0]||'other';if(!buckets.has(key))buckets.set(key,[]);buckets.get(key).push(v);}
 feedQueue=[];while([...buckets.values()].some(x=>x.length))for(const bucket of buckets.values())if(bucket.length)feedQueue.push(bucket.shift());
 feedIndex=0;drawFeed();
}
function drawFeed(){
 $('#feed-count').textContent=feedQueue.length+' SOURCES';
 $('#cycle-position').textContent=feedQueue.length?`${feedIndex+1} / ${feedQueue.length}`:'0';
 $('#feed-pause').textContent=feedPaused?'Resume cycle':'Pause cycle';$('#feed-pause').setAttribute('aria-pressed',String(feedPaused));
 const v=Array.from({length:Math.min(3,feedQueue.length)},(_,i)=>feedQueue[(feedIndex+i)%feedQueue.length]);
 $('#source-feed').innerHTML=v.map(x=>`<button class="feed-item" data-source="${esc(x.batch+'|'+x.id)}"><img src="${thumbnail(x)}" loading="lazy" alt=""><span><span class="source-state ${x.label?'':'pending'}">${esc(state(x))}</span><b>${esc(x.title)}</b><small>${esc(x.countries.join(' / '))} · ${esc(x.batch)} · ${num(x.engagement?.views)} views</small></span></button>`).join('')||'<p class="empty">No sources match these filters.</p>';
}
setInterval(()=>{const feed=$('.feed-panel');if(!feedPaused&&!document.hidden&&!$('#monitor').hidden&&!$('#source-dialog').open&&!feed.matches(':hover')&&!feed.contains(document.activeElement)&&feedQueue.length>3){feedIndex=(feedIndex+1)%feedQueue.length;drawFeed();}},8000);
function renderEvidence(){const q=$("#search").value.toLowerCase(),batch=$("#archive-batch").value,country=$("#archive-country").value;
 const v=inventory.filter(x=>(batch==="all"||x.batch===batch)&&(country==="all"||x.countries.includes(country))&&`${x.title} ${x.channel}`.toLowerCase().includes(q));
 const filterKey=[q,batch,country].join('|');if(filterKey!==evidenceFilterKey){evidencePage=0;evidenceFilterKey=filterKey;}
 const page=pageWindow(v,evidencePage,EVIDENCE_PAGE_SIZE);evidencePage=page.index;
 $("#evidence-table").innerHTML=`<p class="small">${v.length} sampled sources · country tags follow the video subject in its title, lead description, or saved English transcript; they do not indicate filming or audience location. No English text means no content classification.</p><div class="evidence-grid">${page.items.map(x=>`<article class="case"><img src="${thumbnail(x)}" loading="lazy" alt="Video cover"><span class="source-state ${x.label?'':'pending'}">${esc(state(x))}</span><h2>${esc(x.title)}</h2><p>${esc(x.channel)} · ${esc(x.countries.join(' / '))} · ${esc(x.batch)}</p><p>Original language: ${esc(x.original_language||'und')} · ${num(x.engagement?.views)} views</p>${x.label?`<p>${esc(human(x.label.relevance))} · ${esc(x.label.topics.map(t=>data.topic_labels?.[t]||human(t)).join(' / '))}</p>`:''}<button data-source="${esc(x.batch+'|'+x.id)}">Inspect source ↗</button></article>`).join('')}</div>`+pageControls('evidence',evidencePage,v.length,EVIDENCE_PAGE_SIZE);
}
function showSource(key){const v=inventory.find(x=>x.batch+'|'+x.id===key);if(!v)return;
 $("#source-detail").innerHTML=`<span class="source-state">${esc(state(v))}</span><h2>${esc(v.title)}</h2><iframe title="${esc(v.title)}" src="https://www.youtube-nocookie.com/embed/${encodeURIComponent(v.id)}" allow="encrypted-media; picture-in-picture" allowfullscreen></iframe><p class="small">${esc(v.channel)} · ${esc(v.countries.join(' / '))} · original language: ${esc(v.original_language||'und')}</p>${v.transcript_method==='faster-whisper'?'<p class="small">Evidence was automatically transcribed from public audio using Whisper. Translation and speech recognition can contain errors.</p>':''}${v.label?`<p>${esc(human(v.label.relevance))} · ${esc(v.label.topics.map(t=>data.topic_labels?.[t]||human(t)).join(' / '))}</p>${v.label.roles.map(r=>`<span class="tag">${icons[r.role]||''} ${esc(r.entity)} · ${esc(data.role_labels?.[r.role]||human(r.role))}</span>`).join('')}`:'<p class="small">Content labels require a successfully saved English transcript. This source is visible as part of the sampled inventory.</p>'}<p><a href="https://www.youtube.com/watch?v=${encodeURIComponent(v.id)}" target="_blank" rel="noopener">Open original video ↗</a></p>`;
 if (v.video_synopsis) {
   const paragraph = document.createElement('p');
   paragraph.textContent = v.video_synopsis;
   $("#source-detail").append(paragraph);
 }
 if (v.responses?.total) {
   const breakdown = Object.entries(v.responses.alignment || {}).map(([label, n]) => esc(human(label)) + ': ' + esc(n)).join(' · ');
   $("#source-detail").insertAdjacentHTML('beforeend', '<p>Sampled comment alignment (' + esc(v.responses.total) + ' classified): ' + breakdown + '</p>');
 }
 $("#source-dialog").showModal();
}
function route(){const r=['evidence','government','methodology'].includes(location.hash.slice(1))?location.hash.slice(1):'monitor',returningToMap=r==='monitor'&&$('#monitor').hidden;for(const id of ['monitor','evidence','government','methodology'])$('#'+id).hidden=id!==r;document.querySelectorAll('header nav a').forEach(a=>a.setAttribute('aria-current',a.hash==='#'+r?'page':'false'));if(r==='monitor')updateGovernmentTickerSpeed();if(window.monitorDataReady===true){if(returningToMap)renderMap();if(r==='government')requestAnimationFrame(()=>{if(!$('#government').hidden)renderGovernment();});if(r==='evidence')renderEvidence();}}
let snapshotReady=false, refreshInFlight=false, lastRefreshAt=0;
let governmentLoadPromise=null,governmentDataLoaded=false;
async function snapshotResponse(path){
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),30000);
 try{const response=await fetch(path,{signal:controller.signal,cache:'no-cache'});if(!response.ok)throw Error('Snapshot unavailable');return path.split('?')[0].endsWith('.html')?await response.text():await response.json();}finally{clearTimeout(timer);}
}
function navigateRoute(){
 route();window.scrollTo(0,0);
 const id=['evidence','government','methodology'].includes(location.hash.slice(1))?location.hash.slice(1):'monitor';
 const title=$('#'+id+' h1');if(title){title.setAttribute('tabindex','-1');title.focus({preventScroll:true});}
}
route();
async function init(){try{
 const rev=document.documentElement.dataset.build||Date.now();const result=await Promise.all(['data.json','countries.json','assets/world.json','methodology.html','government-sources.json'].map(async p=>{return snapshotResponse(`${p}?v=${rev}`)}));
 data=result[0];countries=result[1];governmentSourceDirectory=result[4];countries=countries.countries||countries;
 const coded=new Map(data.videos.map(v=>[v.batch+'|'+v.id,v]));inventory=(data.inventory||data.videos).map(v=>({...v,...coded.get(v.batch+'|'+v.id)}));
 $('#methodology').innerHTML=result[3];$('#geography').innerHTML=result[2].features.map(f=>`<path d="${geometry(f.geometry)}"/>`).join('');
 $('#country').insertAdjacentHTML('beforeend',countries.map(c=>`<option value="${esc(c.iso2)}">${esc(c.country_name)}</option>`).join(''));
 $('#archive-country').insertAdjacentHTML('beforeend',countries.map(c=>`<option value="${esc(c.iso2)}">${esc(c.country_name)}</option>`).join(''));
 renderBatchOptions();
 $('#topic').insertAdjacentHTML('beforeend',Object.entries(data.topic_labels||{}).sort(([,a],[,b])=>a.localeCompare(b,'en',{sensitivity:'base'})).map(([c,n])=>`<option value="${esc(c)}">${esc(n)}</option>`).join(''));
 $('#government-country').insertAdjacentHTML('beforeend',countries.map(c=>`<option value="${esc(c.iso2)}">${esc(c.country_name)}</option>`).join('')+'<option value="US">USA · benchmark (White House)</option><option value="CA">Canada · benchmark (federal releases)</option><option value="CN">China · benchmark (government news)</option>');

 configureDateInputs();
 render();snapshotReady=true;window.monitorDataReady=true;route();$('#snapshot-status').hidden=true;
 void loadGovernmentSnapshot(rev);
 const sourceParams = new URLSearchParams(location.search);
 const record = sourceParams.get('record');
 if (record && location.hash === '#evidence') {
   showSource(sourceParams.get('week') + '|' + record);
 }
 }catch(e){$('#data-status').textContent='Snapshot unavailable. Please try loading again.';console.error(e);$('#snapshot-status').textContent='Source data could not load. Navigation is still available.';const retry=$('#snapshot-retry');if(retry)retry.hidden=false;}}
async function loadGovernmentSnapshot(rev){
 if(governmentLoadPromise)return governmentLoadPromise;
 governmentLoadPromise=(async()=>{
  const latest=await snapshotResponse(`government-display.json?v=${rev}`);
  if(!Array.isArray(latest.items))throw Error('Government display unavailable');
  governmentData=latest;governmentDataLoaded=true;
 const governmentLabels=[...new Set((governmentData.items||[]).flatMap(x=>[x.primary_narrative,...(x.secondary_narratives||[])].filter(Boolean)))].sort((a,b)=>human(a).localeCompare(human(b),'en',{sensitivity:'base'}));$('#government-narrative').insertAdjacentHTML('beforeend',governmentLabels.map(n=>`<option value="${esc(n)}">${esc(human(n))}</option>`).join(''));
  renderGovernment();if(!$('#monitor').hidden)renderMap();
  const record=new URLSearchParams(location.search).get('record');
  if(record&&location.hash==='#government'){const release=document.getElementById('release-'+record);if(release){release.focus();release.scrollIntoView({block:'center'});}}
 })().catch(error=>{console.error(error);$('#government-source-list').textContent='Government sources could not load. Use Load again to retry.';$('#snapshot-retry').hidden=false;}).finally(()=>{governmentLoadPromise=null;});
 return governmentLoadPromise;
}
for(const id of ['country','topic','metric','response-metric'])$('#'+id).onchange=render;
$('#batch').onchange=()=>{$('#archive-batch').value=data.batches.some(b=>b.id===$('#batch').value)?$('#batch').value:'all';render();};
 for(const id of ['government-country','government-narrative','government-review'])$('#'+id).onchange=renderGovernment;
 $('#trend-range').onchange=()=>{document.querySelectorAll('.trend-custom-date').forEach(el=>el.hidden=$('#trend-range').value!=='custom');activeTrendLine=null;renderGovernmentTrends();};
 $('#trend-measure').onchange=()=>{activeTrendLine=null;renderGovernmentTrends();};
 $('#trend-topic').onchange=()=>{trendAutoChoice=null;activeTrendLine=null;renderGovernmentTrends();};
 for(const id of ['trend-from','trend-to'])$('#'+id).onchange=()=>{activeTrendLine=null;renderGovernmentTrends();};
 for(const id of ['trend-country-1','trend-country-2','trend-country-3'])$('#'+id).onchange=()=>{
  if(trendAutoChoice&&trendSelectedCountries(['trend-country-1','trend-country-2','trend-country-3'].map(key=>$('#'+key).value)).length===1){$('#trend-topic').value=trendAutoChoice;trendAutoChoice=null;}
  activeTrendLine=null;renderGovernmentTrends();
 };
 const focusTrend=e=>{const target=e.target.closest('[data-trend-key]');if(!target)return;activeTrendLine=target.dataset.trendKey;renderGovernmentTrends();if(e.type==='keydown'){[...$('#government-trend-legend').querySelectorAll('[data-trend-key]')].find(el=>el.dataset.trendKey===activeTrendLine)?.focus();}};
 $('#government-trend-charts').onclick=focusTrend;
 $('#government-trend-charts').onkeydown=e=>{if((e.key==='Enter'||e.key===' ')&&e.target.closest('[data-trend-key]')){e.preventDefault();focusTrend(e);}};
 $('#government-trend-legend').onclick=focusTrend;
$('#date-range').onchange=()=>{$('#custom-dates').hidden=$('#date-range').value!=='custom';if($('#date-range').value==='custom')configureDateInputs();render();};
for(const id of ['date-from','date-to'])$('#'+id).onchange=render;
for(const id of ['rank-alignment','rank-sentiment'])$('#'+id).onchange=renderRanking;
$('#rank-reset').onclick=()=>{$('#rank-alignment').value='all';$('#rank-sentiment').value='all';renderRanking();};
$('#feed-pause').onclick=()=>{feedPaused=!feedPaused;drawFeed();};
$('#scene-prev').onclick=()=>{sceneIndex=(sceneIndex+2)%3;showSceneSlide();};
$('#scene-next').onclick=()=>{sceneIndex=(sceneIndex+1)%3;showSceneSlide();};
$('#scene-dots').onclick=e=>{const button=e.target.closest('[data-scene]');if(button){sceneIndex=Number(button.dataset.scene);showSceneSlide();}};
setInterval(()=>{const carousel=$('#scene-carousel');if(!carousel||document.hidden||$('#monitor').hidden||matchMedia('(prefers-reduced-motion: reduce)').matches||carousel.matches(':hover')||carousel.contains(document.activeElement))return;sceneIndex=(sceneIndex+1)%3;showSceneSlide();},10000);
$('#feed-mode').onchange=renderFeed;$('#search').oninput=renderEvidence;
for(const id of ['archive-batch','archive-country'])$('#'+id).onchange=renderEvidence;
$('#reset').onclick=()=>{for(const id of ['batch','date-range','country','topic'])$('#'+id).value='all';for(const id of ['date-from','date-to'])$('#'+id).value='';$('#custom-dates').hidden=true;$('#metric').value='both';$('#response-metric').value='alignment';$('#rank-alignment').value='all';$('#rank-sentiment').value='all';zoom=1;setZoom();render();};
$('#topics').onclick=e=>{const b=e.target.closest('[data-topic]');if(b){$('#topic').value=b.dataset.topic;render();}};
$('#markers').onclick=e=>{const el=e.target.closest('[data-country]');if(el){showCountry(el.dataset.country,el.dataset.measure);}};
$('#markers').onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();e.target.dispatchEvent(new MouseEvent('click',{bubbles:true}));}};
for(const id of ['source-feed','evidence-table'])$('#'+id).onclick=e=>{const b=e.target.closest('[data-source]');if(b)showSource(b.dataset.source);};
$('#close-country').onclick=()=>$('#country-dialog').close();
$('#government-pending-close').onclick=()=>$('#government-pending-dialog').close();
$('#close-source').onclick=()=>$('#source-dialog').close();$('#source-dialog').addEventListener('close',()=>$('#source-detail').innerHTML='');
function setZoom(){const w=960/zoom,h=650/zoom;$('#map').setAttribute('viewBox',`${(960-w)/2} ${(650-h)/2} ${w} ${h}`);}
$('#zoom-in').onclick=()=>{zoom=Math.min(3,zoom+.25);setZoom();};$('#zoom-out').onclick=()=>{zoom=Math.max(1,zoom-.25);setZoom();};$('#zoom-reset').onclick=()=>{zoom=1;setZoom();};
document.addEventListener('click',event=>{
 const link=event.target.closest('header nav a[href^="#"]');
 if(link&&!event.metaKey&&!event.ctrlKey&&!event.shiftKey&&!event.altKey&&location.hash===link.hash){event.preventDefault();navigateRoute();return;}
 const button=event.target.closest('button[data-page]');if(!button)return;
 if(button.dataset.page==='government'){governmentPage+=Number(button.dataset.step);renderGovernment();$('#government-source-list').scrollIntoView({block:'start'});}
 else{evidencePage+=Number(button.dataset.step);renderEvidence();$('#evidence-table').scrollIntoView({block:'start'});}
 const next=document.querySelector('button[data-page="'+button.dataset.page+'"][data-step="'+button.dataset.step+'"]');next?.focus({preventScroll:true});
});
$('#snapshot-retry').onclick=()=>location.reload();
window.addEventListener('hashchange',navigateRoute);init();
// Pick up new published batches/results without requiring an unattended screen to reload.
async function refreshSnapshot(){
  if(!snapshotReady||governmentLoadPromise||refreshInFlight||Date.now()-lastRefreshAt<60000||document.hidden||$('#source-dialog').open||$('#country-dialog').open||$('#camera-list-dialog').open)return;
  refreshInFlight=true;lastRefreshAt=Date.now();
  try{
    if(governmentWatchDay!==collectionDate(Date.now()))renderGovernment();
    const latestGovernment=await snapshotResponse(`government-display.json?refresh=${Date.now()}`);
    if(Array.isArray(latestGovernment.items)&&latestGovernment.as_of&&latestGovernment.as_of!==governmentData.as_of){governmentData=latestGovernment;governmentDataLoaded=true;renderGovernment();renderMap();}
    const updated=await snapshotResponse(`data.json?refresh=${Date.now()}`);
    if(!Array.isArray(updated.videos)||!Array.isArray(updated.batches))return;
    const oldBatchOrder=orderBatches([...(data.batches||[]),...(data.history||[])]).map(b=>b.id).join('|');
    const newBatchOrder=orderBatches([...(updated.batches||[]),...(updated.history||[])]).map(b=>b.id).join('|');
    const snapshotAdvanced=Date.parse(updated.as_of||'')>Date.parse(data.as_of||'');
    if(!snapshotAdvanced&&oldBatchOrder===newBatchOrder)return;
    data=updated;
    renderBatchOptions();
    const coded=new Map(data.videos.map(v=>[v.batch+'|'+v.id,v]));
    inventory=(data.inventory||data.videos).map(v=>({...v,...coded.get(v.batch+'|'+v.id)}));
    configureDateInputs();
    render();
  }catch{/* Retain the last successfully loaded snapshot during network failures. */}finally{refreshInFlight=false;}
}
setInterval(refreshSnapshot,300000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshSnapshot();});
window.addEventListener('focus',refreshSnapshot);

// Animate a focus reticle between actual country markers, never invented events.
let scanIndex=0;
setInterval(()=>{if(document.hidden||matchMedia('(prefers-reduced-motion: reduce)').matches||$('#monitor').hidden)return;const markers=[...document.querySelectorAll('#markers .marker')];if(!markers.length)return;markers.forEach(m=>m.classList.remove('scan-focus'));markers[scanIndex++%markers.length].classList.add('scan-focus');},2200);
