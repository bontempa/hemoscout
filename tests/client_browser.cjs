// Invoked by client_browser_test.py against a disposable loopback server.
const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
const {bytes}=require('./client_fixture.cjs');
const {SCOUT_FIXTURE_URL:base,SCOUT_FIXTURE_TOKEN:token,SCOUT_FIXTURE_KEY:key,SCOUT_FIXTURE_APP:app}=process.env;
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM,args:['--disable-background-networking']});
  try{
    const page=await browser.newPage();
    page.setDefaultTimeout(7000);
    const errors=[],posts=[];
    page.on('pageerror',e=>errors.push(String(e)));
    page.on('request',r=>{if(r.method()==='POST')posts.push(new URL(r.url()).pathname)});
    await page.addInitScript(markers=>{
      const trace=window.scoutTrace={ops:[],leaks:[],boots:0};
      const encode=TextEncoder.prototype.encode;
      TextEncoder.prototype.encode=function(value){
        let op;try{op=JSON.parse(value).op}catch{}
        if(op){trace.ops.push(op);markers.forEach((m,i)=>{if(value.includes(m))trace.leaks.push([op,i])})}
        return encode.call(this,value);
      };
      const Instance=WebAssembly.Instance;
      WebAssembly.Instance=new Proxy(Instance,{construct(target,args){
        const instance=new target(...args);
        if(typeof instance.exports.scout_reduce==='function')trace.boots++;
        return instance;
      }});
    },[token,key,app]);
    const reply=await page.goto(base);
    const html=await reply.body();
    const blob=html.toString().match(/id="scout-wasm">([\s\S]*?)<\/script>/)?.[1];
    assert.ok(blob);assert.deepEqual(Buffer.from(blob,'base64'),bytes);
    const csp=reply.headers()['content-security-policy'];
    assert.ok(csp.includes("script-src 'unsafe-inline' 'wasm-unsafe-eval';"));
    assert.ok(!csp.includes("'unsafe-eval'"));
    const api=()=>page.request.get(base+'api/settings');
    const refused=await api();assert.equal(refused.status(),401);
    assert.ok(!refused.headers()['content-security-policy'].includes('wasm-unsafe-eval'));
    await page.locator('#secret:visible').fill(token);
    await page.locator('#auth button').click();
    await page.locator('#cards article').first().waitFor();
    const columns=page.locator('#chart .column');
    assert.ok(await columns.count()>0);
    assert.match(await columns.first().getAttribute('title'),/^\d{4}-\d\d-\d\d · radarr: /);
    await page.getByRole('link',{name:'Settings',exact:true}).click();
    await page.getByRole('button',{name:'Add app',exact:true}).click();
    const field=name=>page.locator(`#fields [name="${name}"]`);
    const button=name=>page.getByRole('button',{name,exact:true});
    await field('type').selectOption('sonarr');await field('name').fill('films');await field('url').fill(app);
    await button('Test connection').click();assert.deepEqual(posts,['/login']);
    await field('key').fill(key);
    const sent=async(path,status,action)=>{
      const pending=page.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname===path);
      await action();const response=await pending;
      assert.equal(response.status(),status,path);
      return response.request().postDataJSON();
    };
    assert.deepEqual(await sent('/api/settings/test',202,()=>button('Test connection').click()),
      {type:'sonarr',url:app,key,verify_tls:true});
    await page.locator('#commands button').first().waitFor();
    await page.waitForFunction(()=>!document.querySelector('#commands button').disabled);
    await page.getByText('More limits',{exact:true}).click();
    await field('missing_group').check();
    const save=await sent('/api/settings/apps',200,()=>button('Save app').click());
    assert.equal(save.url,app);assert.equal(save.key,key);assert.equal(save.live,false);assert.equal(save.missing_group,true);
    await button('Edit films').waitFor();
    const settings=await (await api()).json();assert.equal(settings.apps.find(x=>x.name==='films').missing_group,true);
    assert.ok(!JSON.stringify(settings).includes(key));
    assert.deepEqual(posts,['/login','/api/settings/test','/api/settings/apps']);
    const trace=await page.evaluate(()=>window.scoutTrace);
    assert.equal(trace.boots,1);
    for(const op of ['app-key-reason','editor-fields','editor-submit','dashboard-cards','chart-captions','queue-layout'])
      assert.ok(trace.ops.includes(op),op);
    assert.deepEqual(trace.leaks,[]);assert.deepEqual(errors,[]);
    // Negative control: the document must not silently fall back if Chromium cannot compile WASM.
    const blocked=await browser.newPage();
    await blocked.route(base,route=>route.fulfill({status:reply.status(),body:html,headers:{...reply.headers(),
      'content-security-policy':csp.replace(" 'wasm-unsafe-eval'",'')}}));
    await blocked.goto(base);
    await blocked.getByText('Cannot start the Scout dashboard. Reload to try again.').waitFor();
    assert.equal(await blocked.locator('#auth').isVisible(),false);
    console.log(`Native Chromium: exact embedded bytes; one instance; protected routes; draft privacy; exact test/save requests; no fallback (${html.length} raw bytes)`);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
