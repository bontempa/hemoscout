// Run against docs/preview.py --base /nested/scout --port 19187 (fictional data).
const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
const base='http://127.0.0.1:19187/nested/scout/';
const fields=['app','kind','action','title'];
const events=url=>new URL(url).pathname===new URL('api/events',base).pathname;
const next=(page,expected,cursor=false)=>page.waitForResponse(r=>{
  if(!events(r.url())||r.request().method()!=='GET'||!r.ok())return false;
  const q=new URL(r.url()).searchParams;
  return q.has('before')===cursor&&q.has('skip')===cursor&&fields.every(k=>(q.get(k)||'')===(expected[k]||''));
});

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM,args:['--force-renderer-accessibility=complete']});
  try{
    for(const [width,colorScheme] of [[320,'dark'],[1440,'light']]){
      const page=await browser.newPage({viewport:{width,height:900},colorScheme,reducedMotion:'reduce'});
      page.setDefaultTimeout(5000);
      const errors=[],writes=[];
      page.on('pageerror',e=>errors.push(String(e)));
      page.on('request',r=>{if(r.method()!=='GET')writes.push(r.method())});
      await page.route('**/*',route=>{
        if(new URL(route.request().url()).origin===new URL(base).origin)return route.continue();
        errors.push('Request left the local preview');
        return route.abort();
      });
      const scope=page.locator('[data-tab=activity]'),status=scope.getByRole('status');
      const box=scope.locator('#events'),action=scope.getByRole('combobox',{name:'Filter by action'});
      const app=scope.getByRole('combobox',{name:'Filter by app'}),kind=scope.getByRole('combobox',{name:'Filter by kind'});
      const title=scope.getByRole('searchbox',{name:'Filter by title'});
      const clear=scope.getByRole('button',{name:'Clear filters'}),more=scope.getByRole('button',{name:'Load more'});
      const shown=value=>status.getByText(value,{exact:true}).waitFor();
      const change=async (run,filters,cursor=false)=>{
        const reply=next(page,filters,cursor);await run();await reply;
      };
      await page.goto(base);
      const activityLink=page.getByRole('link',{name:'Activity'});
      await change(()=>activityLink.click(),{});
      await shown('50 events shown');
      await activityLink.press('/');
      assert.ok(await title.evaluate(el=>el===document.activeElement));
      assert.equal(await clear.isEnabled(),false);
      const newest=await box.locator('.entry').first().textContent();
      const fit=()=>page.evaluate(()=>{
        const right=document.documentElement.clientWidth;
        return [...document.querySelectorAll('[data-tab=activity] .filters :is(select,label,button)')]
          .every(n=>{const r=n.getBoundingClientRect();return r.width>0&&r.left>=0&&r.right<=right});
      });
      assert.ok(await fit());

      await change(()=>action.selectOption({label:'Errors'}),{action:'error'});
      await shown('2 events shown');
      assert.deepEqual(await box.locator('.entry > :last-child').allTextContents(),['Search command timed out','Queue could not be read']);
      await change(()=>kind.selectOption('queue'),{kind:'queue',action:'error'});
      await shown('1 event shown');
      await box.getByText('Housekeeping',{exact:true}).waitFor();
      await change(()=>kind.selectOption('missing'),{kind:'missing',action:'error'});
      await change(()=>app.selectOption('series'),{app:'series',kind:'missing',action:'error'});
      await title.fill('No such title');
      await change(()=>title.press('Enter'),{app:'series',kind:'missing',action:'error',title:'No such title'});
      await shown('No matches');
      await box.getByText('No matching activity. Change or clear your filters.').waitFor();
      assert.ok(await fit());
      await change(()=>clear.press('Enter'),{});
      await shown('50 events shown');
      for(const control of [app,kind,action,title])assert.equal(await control.inputValue(),'');
      assert.ok(await title.evaluate(el=>el===document.activeElement));
      assert.equal(await clear.isEnabled(),false);
      assert.equal(await box.locator('.entry').first().textContent(),newest);

      await change(()=>action.selectOption({label:'Search sent'}),{action:'searched'});
      await shown('50 events shown');
      await change(()=>more.click(),{action:'searched'},true);
      await more.waitFor({state:'hidden'});
      assert.ok(await box.locator('.entry').count()>50);
      await change(()=>clear.click(),{});
      await shown('50 events shown');
      await more.waitFor();
      assert.equal(await box.locator('.entry').first().textContent(),newest);
      assert.deepEqual(errors,[]);assert.deepEqual(writes,[]);
      console.log(`${width}px ${colorScheme}: error filters, empty results, keyboard reset, pagination reset; 0 writes`);
      await page.close();
    }
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
