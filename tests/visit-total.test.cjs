const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('supabase/functions/monitor-visit/index.ts','utf8');
function server(){
 let handler;const calls=[];
 vm.runInNewContext(source,{
  Deno:{serve:fn=>handler=fn,env:{get:key=>({SUPABASE_URL:'https://example.test',SUPABASE_SERVICE_ROLE_KEY:'server-secret'})[key]}},
  Response,console:{error(){}},
  fetch:async(url,options)=>{
   calls.push({url,options});
   return Response.json(url.endsWith('/monitor_visit_total')?273:268);
  }
 });
 return {calls,call:(method,origin='https://monitor.hamelberg-ai.com',body)=>handler(new Request('https://example.test/counter',{method,headers:{Origin:origin},...(body===undefined?{}:{body})}))};
}
test('total refresh is read-only and returns only the current aggregate',async()=>{
 const s=server();
 for(let i=0;i<3;i++){
  const r=await s.call('GET');
  assert.equal(r.status,200);
  assert.deepEqual(await r.json(),{total:273});
  assert.equal(r.headers.get('cache-control'),'no-store');
 }
 assert.equal(s.calls.length,3);
 assert.ok(s.calls.every(x=>x.url.endsWith('/monitor_visit_total')));
});
test('registration keeps the legacy session number separate from the current total',async()=>{
 const s=server();
 const r=await s.call('POST',undefined,JSON.stringify({token:'12345678-1234-4123-8123-123456789012'}));
 assert.equal(r.status,200);
 assert.deepEqual(await r.json(),{number:268,total:273});
 assert.deepEqual(s.calls.map(x=>new URL(x.url).pathname),['/rest/v1/rpc/monitor_register_visit','/rest/v1/rpc/monitor_visit_total']);
});
test('unapproved origins, methods and invalid visit tokens cannot register sessions',async()=>{
 const s=server();
 assert.equal((await s.call('GET','https://other.example')).status,403);
 assert.equal((await s.call('DELETE')).status,405);
 assert.equal((await s.call('POST',undefined,'{}')).status,400);
 assert.equal((await s.call('OPTIONS')).status,204);
 assert.equal(s.calls.length,0);
});
