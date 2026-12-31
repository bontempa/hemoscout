// Run the actual dashboard rendering functions offline against a tiny DOM.
import { readFileSync } from 'node:fs';
import { strict as assert } from 'node:assert';
import vm from 'node:vm';
import client from './client_fixture.cjs';
const js=readFileSync(new URL('../script.blood',import.meta.url),'utf8').split('<script>')[1].split('</script>')[0];
new vm.Script(js);
class Element {
  children=[];
  textContent='';
  append(child){this.children.push(child)}
  get text(){return [this.textContent,...this.children.map(x=>x.text)].join(' ')}
}
const shared=readFileSync(new URL('../hemocore/ui.blood',import.meta.url),'utf8');
const helpers=shared.slice(shared.indexOf('function el('),shared.indexOf('function label('));
const fixture={reduce:client.reducer(),document:{createElement:()=>new Element()}};
vm.runInNewContext(helpers+'const Hemo={put,el};'+js.slice(js.indexOf('const fmt='),js.indexOf('const keys='))+
  js.slice(js.indexOf('function ranking('),js.indexOf('function summary(')),fixture);
const root=new Element();
const row={name:'A',searches:10,grabs:4,downloads:3,imports:2,verified:1,failures:1,errors:0};
fixture.insights(root,{app:'demo',checked:123456,coverage:[{kind:'missing',unit:'items',total:200,inspected:50,
  unevaluated:150,cooldown:6,eligible:130000,estimate:3600}],results:{enabled:true,adaptive:true,repeats:2,saved:1,
  types:[{...row,name:'missing'}],indexers:[{...row,name:'Z'},row,{...row,name:'B',verified:2}],samples:[{tracks:['eng 5.1','fra 2ch'],surround:'yes'}]}});
for(const text of ['50 / 200 items inspected','150 unevaluated','6 on cooldown','Next timed eligibility:',
  '2 releases failed across indexers','≈1 search requests saved','4 grabs (40%)','1 verified imports · 10%',
  '1. B · 4 grabs','2. A · 4 grabs','3. Z · 4 grabs','2 verified imports · 50%','eng 5.1 · fra 2ch — 5.1 / 7.1: yes'])assert.ok(root.text.includes(text),text);
assert.equal(root.children[0].className,'hc-card');
const old=new Element();fixture.insights(old,{app:'legacy'});assert.ok(old.text.includes('No pass evaluated'));
console.log('Overview coverage, ranking, denominators, audio, legacy status: OK');

// Commit a title filter and follow the continuation link in the real Activity code.
const controls={'#title':{value:'m + r'},'#events':{replaceChildren(){}},'#more':{}};
for(const id of ['app','kind','action','activity-status','clear-filters','which']) controls['#'+id]={id,value:''};
const requests=[];
const activity={URLSearchParams,reduce:client.reducer(),$:k=>controls[k]||{value:''},online:true,paging:0,keys:new Map(),
  lastPage:null,num:String,text(el,value){el.textContent=value},entries(){},refresh(){activity.pending=activity.activity()},
  api:async path=>{requests.push(path);return {events:[{at:30}],more:true}}};
function section(start,end){
  const from=js.indexOf(start),to=js.indexOf(end,from);
  assert.ok(from>=0&&to>from,`Missing Activity section: ${start} … ${end}`);
  return js.slice(from,to);
}
vm.runInNewContext(section('const activityFilters=', 'function navigate(')+
  section('function applyTitle(', 'window.onhashchange='),activity);
controls['#title'].onchange();await activity.pending;await activity.activity(true);
assert.equal(requests.length,2);
for(const path of requests)assert.ok(path.includes('title=m%20%2B%20r'),path);
assert.ok(requests[1].includes('before=31&skip=1'));
assert.equal(controls['#activity-status'].textContent,'2 events shown');
console.log('Activity title encoding and pagination: OK');