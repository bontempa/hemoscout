// Exercise the served form handlers, with no browser packages or live services.
import { strict as assert } from 'node:assert';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import client from './client_fixture.cjs';
const source=readFileSync(new URL('../script.blood',import.meta.url),'utf8').split('<script>')[1].split('</script>')[0];
assert.doesNotMatch(source,/innerHTML|outerHTML|insertAdjacentHTML/);
class Node {
  children=[];dataset={};classList={toggle(){}};value='';textContent='';
  constructor(tag){this.tag=tag}
  append(n){this.children.push(n);n.parentNode=this}
  prepend(n){this.children=[n,...this.children.filter(x=>x!==n)]}
  replaceChildren(){this.children=[]}
  get tree(){return [this,...this.children.flatMap(n=>n.tree)]}
  get elements(){return this.tree.filter(n=>n.name)}
  get validity(){return {valid:!this.required||!!this.value}}
  add(o){if(!this.value)this.value=o.value}
  closest(){return this.hidden||this.parentNode?.closest()}
  setAttribute(){} reset(){} focus(){} scrollIntoView(){} showModal(){} close(){} reportValidity(){return !this.required||!!this.value}
}
const nodes=new Map();
function $(s){if(!nodes.has(s))nodes.set(s,new Node(s));return nodes.get(s)}
for(const id of ['#method','#secret','#repeat'])$('#auth').append($(id));
const editor=$('#editor');editor.append($('#fields'));editor.append($('#commands'));
const shared=readFileSync(new URL('../hemocore/ui.blood',import.meta.url),'utf8');
assert.doesNotMatch(shared,/innerHTML|outerHTML|insertAdjacentHTML/);
const helpers=shared.slice(shared.indexOf('function el('),shared.indexOf('function label('));
const questions=[],toasts=[],posts=[];let accept=true,session={setup:true,signed_in:false,methods:['password','token']};
let refreshed=0,status=200;
const reducer=client.reducer(),inputs=[];
const ctx={$,reduce:(op,args)=>{inputs.push([op,JSON.stringify(args)]);return reducer(op,args)},
  all:s=>s==='[data-for]'?editor.tree.filter(n=>n.dataset.for):[],document:{createElement:t=>new Node(t)},
  Option:class{constructor(label,value){this.value=value}},window:{},location:{pathname:'/nested/scout/'},AbortSignal,
  Hemo:{status(){},toast:msg=>toasts.push(msg),confirm:async options=>{questions.push(options);return accept}},setTimeout:cb=>cb(),clearPages(){},clearQueue(){},refresh(){refreshed++},online:false,serial:0,lastData:null,
  fetch:async(path,options)=>{
    assert.ok(!path.startsWith('/'));assert.equal(options.redirect,'error');
    if(options.body){assert.equal(options.headers['X-Hemoscout'],'1');posts.push([path,JSON.parse(options.body)])}
    const data=path==='api/session'?session:path==='api/settings/api-key'?{key:'one-time-demo'}:
      path==='api/settings/test'?{running:false,ok:true,message:'Demo answered'}:{};
    return {ok:status===200,status,text:async()=>JSON.stringify(data)};
  }};
const run=code=>vm.runInNewContext(code,ctx);
run(helpers+'Object.assign(Hemo,{put,el});');
run(source.slice(source.indexOf('const text='),source.indexOf('const keys='))+
    source.slice(source.indexOf('let session='),source.indexOf('const colours=')));
const field=name=>editor.elements.find(n=>n.name===name);
const command=label=>$('#commands').children.find(n=>n.textContent===label);
const submit={preventDefault(){}};
const tick=()=>new Promise(done=>setImmediate(done));
await ctx.discover();assert.equal($('#secret').minLength,10);
$('#secret').value='fiction only';await $('#auth').onsubmit(submit);assert.equal(posts.length,0);
$('#repeat').value='fiction only';await $('#auth').onsubmit(submit);
assert.deepEqual(posts.pop(),['setup',{password:'fiction only'}]);
session.setup=false;await ctx.discover();
for(const method of session.methods){
  $('#method').value=method;ctx.credential();$('#secret').value='  fictional value  ';
  await $('#auth').onsubmit(submit);
  assert.deepEqual(posts.pop(),['login',{[method]:method==='token'?'fictional value':'  fictional value  '}]);
}
status=429;await $('#auth').onsubmit(submit);assert.match($('#error').textContent,/15 minutes/);status=200;posts.length=0;
run('settings={apps:[],editable:true}');
const original={name:'series',type:'sonarr',url:'http://series:8989',has_key:true,live:false,only_tags:['tv','new']};
ctx.appEditor();assert.equal(field('key').required,true);assert.equal(field('live').checked,true);
assert.equal(field('missing_batch').placeholder,'2');assert.equal(field('cutoff_days').placeholder,'21');
field('name').value='cinema';field('url').value='http://cinema:7878';field('key').value='fictional-demo-key';
editor.onsubmit(submit);await tick();let [path,body]=posts.pop();assert.equal(path,'api/settings/apps');
assert.equal(body.live,false);assert.equal(body.key,'fictional-demo-key');assert.equal(body.missing,true);
assert.ok(!('missing_group' in body));assert.equal(editor.elements.length,0);
ctx.appEditor(original);assert.equal(field('key').value,'');assert.equal(field('key').required,false);
command('Test connection').onclick();await tick();
assert.deepEqual(posts.pop(),['api/settings/test',{name:'series',type:'sonarr',url:original.url,verify_tls:true}]);
assert.equal(toasts.pop(),'Demo answered');
field('url').value+='2';field('url').oninput();assert.equal(field('key').required,true);
command('Test connection').onclick();assert.equal(posts.length,0);
assert.match(field('key').placeholder,/address/);
editor.onsubmit(submit);assert.equal(posts.length,0);
field('url').value=original.url+'/';field('url').oninput();assert.equal(field('key').required,false);
field('url').value='\u00a0'+original.url+'/\u00a0';field('url').oninput();assert.equal(field('key').required,false);
field('url').value=original.url+'//';field('url').oninput();assert.equal(field('key').required,true);
field('url').value=original.url;
field('type').value='radarr';field('type').onchange();assert.equal(field('key').required,true);
assert.match(field('key').placeholder,/type/);
command('Test connection').onclick();editor.onsubmit(submit);assert.equal(posts.length,0);
field('type').value=original.type;field('type').onchange();assert.equal(field('key').required,false);
field('verify_tls').checked=false;field('verify_tls').onchange();assert.equal(field('key').required,true);
assert.match(field('key').placeholder,/TLS/);
command('Test connection').onclick();editor.onsubmit(submit);assert.equal(posts.length,0);
field('verify_tls').checked=true;field('verify_tls').onchange();assert.equal(field('key').required,false);
field('url').value=original.url;field('url').oninput();field('missing_batch').value='8';field('missing_group').checked=true;
editor.elements.find(n=>n.name==='live'&&n.value==='true').checked=true;
editor.onsubmit(submit);await tick();body=posts.pop()[1];assert.equal(body.live,true);assert.equal(body.missing_batch,8);
assert.deepEqual([...body.only_tags],['tv','new']);assert.equal(body.missing_group,true);assert.ok(!('key' in body));
for(const kind of ['lidarr','readarr','whisparr','whisparr3']){
  ctx.appEditor({...original,type:kind});const payload=ctx.appBody(editor.elements);
  assert.equal('missing_group' in payload,kind!=='whisparr3');assert.ok(!('upgrade' in payload));assert.ok(!('adaptive' in payload));
}
ctx.appEditor({...original,verify_tls:false});
field('verify_tls').checked=true;field('verify_tls').onchange();assert.equal(field('key').required,false);
ctx.appEditor({...original,type:'lidarr',hours:'01:00-02:00',outcomes:false,every_minutes:47});
field('hours').value='';field('only_tags').value='';field('every_minutes').value='';
body=ctx.appBody(editor.elements);assert.ok(!('outcomes' in body));
assert.equal(body.hours,'');assert.equal(body.only_tags.length,0);
assert.equal(body.every_minutes,30);
editor.oninput();accept=false;await ctx.cancel();assert.ok(field('url'));
assert.equal(questions.pop().accept,'Discard');
await command('Delete').onclick();assert.equal(posts.length,0);
const question=questions.pop();assert.match(question.title,/series/);assert.equal(question.accept,'Delete');assert.equal(question.danger,true);
accept=true;command('Delete').onclick();command('Delete').onclick();await tick();assert.equal(posts.length,1);assert.equal(posts.pop()[0],'api/settings/apps/series/delete');
ctx.notifyEditor({kind:'ntfy',has_url:true,on:['review'],managed:'page'});
assert.equal(field('url').value,'');command('Send test').onclick();await tick();
assert.deepEqual(posts.pop(),['api/settings/notify/test',{kind:'ntfy',on:['review']}]);
field('import').checked=true;editor.onsubmit(submit);await tick();
assert.deepEqual(posts.pop(),['api/settings/notify',{kind:'ntfy',on:['review','import']}]);
ctx.notifyEditor({kind:'discord',has_url:false,on:[],managed:'none'});
assert.equal(field('url').required,true);field('url').value='https://example.invalid/demo';
field('problem').checked=false;editor.onsubmit(submit);assert.equal(posts.length,0);
field('review').checked=true;editor.onsubmit(submit);await tick();
assert.deepEqual(posts.pop(),['api/settings/notify',{kind:'discord',url:'https://example.invalid/demo',on:['review']}]);
ctx.notifyEditor({kind:'discord',has_url:true,on:['review'],managed:'page'});
command('Delete').onclick();await tick();assert.equal(posts.pop()[0],'api/settings/notify/delete');
ctx.passwordEditor();field('old').value='previous demo';field('new').value='new demo password';
editor.onsubmit(submit);assert.equal(posts.length,0);field('repeat').value=field('new').value;editor.onsubmit(submit);await tick();
assert.deepEqual(posts.pop(),['api/settings/password',{old:'previous demo',new:'new demo password'}]);
assert.ok(inputs.some(([op,args])=>op==='editor-submit'&&args.includes('"mismatch":true')));
for(const [,args] of inputs)for(const marker of ['previous demo','new demo password','fictional-demo-key','http://series:8989'])
  assert.ok(!args.includes(marker));
ctx.widget('create');await tick();assert.equal(field('widget').value,'one-time-demo');assert.ok(command('Copy key'));
ctx.closeEditor();assert.equal(field('widget'),undefined);ctx.widget('delete');await tick();assert.equal(questions.at(-1).accept,'Revoke');assert.equal(questions.at(-1).danger,true);
assert.deepEqual(posts.pop(),['api/settings/api-key',{action:'delete'}]);
ctx.location.pathname='/nested/scout';await ctx.api('login',{});assert.equal(posts.pop()[0],'scout/login');
assert.ok(refreshed>0);
ctx.stable=(node,data,render)=>{node.replaceChildren();render(node)};
for(const editable of [true,false]){
  run(`settings={editable:${editable},apps:[],notify:{managed:'file',has_url:true,kind:'ntfy',on:['review']},setup:{api_key:false,password:false}};account()`);
  assert.equal($('#new').hidden,!editable);
  assert.equal($('#account').tree.filter(x=>x.tag==='button').length,0);
}
status=403;assert.equal((await ctx.api('api/settings')).editable,false);
console.log('Setup, sign-in, limits, mode, keys, test jobs, notifications, password and URL base: OK');
