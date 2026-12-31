const {test}=require('node:test');
const assert=require('node:assert/strict');
const {reducer}=require('./client_fixture.cjs');
const reduce=reducer();

test('field visibility and credential re-entry use only browser facts',()=>{
  assert.deepEqual(reduce('editor-fields',{selector:'sonarr',rows:['sonarr lidarr','radarr','whisparr3']}),
    {show:[true,false,false]});
  assert.equal(reduce('app-key-reason',{type_equal:false,tls_downgrade:true}),'address');
  assert.equal(reduce('app-key-reason',{address_equal:true,tls_downgrade:true}),'type');
  assert.equal(reduce('app-key-reason',{address_equal:true,type_equal:true,tls_downgrade:true}),'TLS protection');
  assert.equal(reduce('app-key-reason',{address_equal:true,type_equal:true}),'');
});

test('test/save exclude hidden fields and surface the first refusal',()=>{
  const controls=[{name:'name',valid:false},{name:'url',valid:true},{name:'hidden',disabled:true},
    {name:'live',kind:'radio',valid:true,checked:false},{name:'live',kind:'radio',valid:true,checked:true},
    {name:'verify_tls',kind:'checkbox',valid:true}];
  assert.deepEqual(reduce('editor-submit',{mode:'test',allowed:'url verify_tls',controls}),
    {action:'test',index:0,inputs:[{index:1,name:'url',checked:false},{index:5,name:'verify_tls',checked:true}]});
  const save=()=>reduce('editor-submit',{mode:'save',submit:true,controls});
  assert.deepEqual(save(),{action:'invalid',index:0,inputs:[]});
  controls[0].valid=true;controls[1].mismatch=true;
  assert.deepEqual(save(),{action:'mismatch',index:1,inputs:[]});
  controls[1].mismatch=false;
  assert.deepEqual(save().inputs.map(x=>x.index),[0,1,4,5]);
});

test('chart captions, rank ties and card matches keep their input indices',()=>{
  const rows=[{group:'1',order:4},{group:'1',order:2},{group:'3',order:1},{group:'3',order:0},
    {},{group:'3',order:3}];
  assert.deepEqual(reduce('rank-groups',{rows}),[
    {end:2,rows:[{index:1,rank:1},{index:0,rank:2}]},
    {end:4,rows:[{index:3,rank:3},{index:2,rank:4}]}]);
  assert.deepEqual(reduce('dashboard-cards',{cards:['managed','editable','missing'],apps:[{name:'editable',editable:true},{name:'managed'}]}),
    [{config:1,edit:false,managed:true},{config:0,edit:true,managed:false},{config:null,edit:false,managed:true}]);
  assert.deepEqual(reduce('chart-captions',{columns:[{iso:'2026-04-12T00:00:00.000Z',day:12,names:['cine','série'],counts:['1\u202f234','5']}]}),
    [{title:'2026-04-12 · cine: 1\u202f234, série: 5',day:12}]);
});

test('queue focus/disclosure and Activity request parameters survive redispatch',()=>{
  assert.deepEqual(reduce('queue-layout',{keys:['new','retained'],opened:['retained','gone'],active:'retained'}),
    {open:[false,true],restore:true,focus:1});
  assert.deepEqual(reduce('queue-layout',{keys:[],active:'gone'}),{open:[],restore:true,focus:null});
  const params=[{key:'title',label:'Tied results'}],cursor={before:99,skip:2,limit:0};
  assert.deepEqual(reduce('activity-params',{params,cursor}),[...params,{key:'before',label:'99'},{key:'skip',label:'2'}]);
  assert.deepEqual(reduce('activity-params',{params,cursor:{...cursor,limit:200}}),[...params,{key:'before',label:'99'},{key:'skip',label:'2'},{key:'limit',label:'200'}]);
  assert.deepEqual(reduce('activity-reset'),{app:'',kind:'',action:'',title:''});
  assert.equal(reduce('activity-submit-key',{key:'Enter',composing:true}),false);
  assert.equal(reduce('activity-submit-key',{key:'Enter',composing:false}),true);
});
