// Instantiate the shipped reducer through the real dashboard loader.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../script.blood'),'utf8');
const from=source.indexOf('function createReducer('),to=source.indexOf('let online=',from);
assert.ok(from>=0&&to>from);
const embed=fs.readFileSync(path.join(__dirname,'../client_wasm.blood'),'utf8');
const blob=embed.match(/id="scout-wasm">([\s\S]*?)<\/script>/)?.[1];
assert.ok(blob);
const embedded=Buffer.from(blob,'base64');
const bytes=process.env.SCOUT_POLICY_WASM ? fs.readFileSync(process.env.SCOUT_POLICY_WASM) : embedded;
assert.deepEqual(bytes,embedded);
const module_=new WebAssembly.Module(bytes);
assert.deepEqual(WebAssembly.Module.imports(module_),[{module:'env',name:'scout_output',kind:'function'}]);
const wasmExports=WebAssembly.Module.exports(module_);
for(const name of ['memory','blood_alloc','blood_free','scout_reduce'])
  assert.ok(wasmExports.some(x=>x.name===name&&x.kind===(name==='memory'?'memory':'function')),name);
exports.reducer=()=>vm.runInNewContext(source.slice(from,to)+'createReducer(bytes)',{bytes,TextDecoder,TextEncoder,JSON});
exports.bytes=bytes;
