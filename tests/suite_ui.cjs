// Only against docs/preview.py --base /nested/scout --port 19187 (fictional data).
const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
const base='http://127.0.0.1:19187/nested/scout/';
const views={overview:'#cards article',activity:'#events .entry',waiting:'#wait .entry',review:'#items .queue-issue',settings:'#limits article'};
const pending={app:'series',key:'series:demo',downloadId:'demo',qid:7,title:'Cloudwell <Special> '+ 'LongRelease'.repeat(14),first_seen:100,status:'pending',messages:['Episode match missing','Download folder unavailable']};
const handled={app:'cinema',key:'cinema:finished',downloadId:'finished',qid:8,title:'Quiet Ferry',first_seen:200,status:'handled',messages:['Download folder unavailable'],note:'Checked by operator'};
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM,args:['--force-renderer-accessibility=complete']});
  const errors=[];
  try{
    for(const theme of ['dark','light'])for(const width of [390,1440,320,540,541,800,801,1000]){
      const page=await browser.newPage({viewport:{width,height:width<500?844:960},reducedMotion:'reduce'});
      page.setDefaultTimeout(5000);
      const ax=await page.context().newCDPSession(page);await ax.send('Accessibility.enable');
      page.on('pageerror',e=>errors.push(String(e)));
      page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
      let deletes=0, edits=0, writes=0;
      page.on('request',r=>{
        if(r.method()!=='POST')return;
        writes++;
        if(r.url()===base+'api/settings/apps/sample/delete')deletes++;
        if([base+'api/settings/apps',base+'api/settings/test'].includes(r.url()))edits++;
      });
      const el=s=>page.locator(s), click=s=>el(s).click(), visible=s=>el(s).first().waitFor();
      const fit=async()=>assert.deepEqual(await page.evaluate(()=>[document.documentElement,...document.querySelectorAll('dialog[open],.hc-top>.hc-wrap,.hc-nav')].filter(n=>n.scrollWidth>n.clientWidth).map(n=>[n.className,n.scrollWidth,n.clientWidth])),[],theme+width+page.url());
      await page.goto(base);await visible('#cards article');
      assert.equal(await el('#views > a:visible').count(),5);
      const reviewLink='#views > a[href="#review"]';
      await click(reviewLink);await visible('#items .hc-empty');
      assert.match(await el('#items').innerText(),/No queue issues have been saved/);
      await click('#views > a[href="#overview"]');
      await click('#theme');if(theme==='light')await click('#theme');
      let reviews=[pending,handled],queueWarning=true;
      await page.route(base+'api/review',route=>route.fulfill({json:reviews}));
      await page.route(base+'api/overview',async route=>{
        const response=await route.fetch();const json=await response.json();
        json.tidy=queueWarning?[{job:'queue',checked:100,ok:false,live:false,summary:'Queue unavailable for one source'}]:[];
        await route.fulfill({response,json});
      });
      await page.reload();await visible('#queue-link');
      assert.equal(await el('html').getAttribute('data-theme'),theme);
      assert.equal(await el('#verdict').innerText(),'Check the last run');
      assert.match(await el('#jobs').innerText(),/Queue unavailable/);
      assert.equal(await el('#queue-link').innerText(),'1 download needs a decision');
      assert.equal(await el(reviewLink+' small:visible').textContent(),'1');
      await el('#queue-link').press('Enter');await visible('#queue-heading:focus');
      const queueTitles=()=>el('#items .queue-title').allTextContents();
      assert.equal(await el('#queue-status').inputValue(),'open');
      assert.deepEqual(await queueTitles(),[pending.title]);
      assert.equal(await el('#count').innerText(),'1 of 2 issues');
      const item=el('#items .queue-issue').first(),summary=item.locator('summary');
      assert.equal(await item.locator('.queue-number').innerText(),'2 reasons');
      assert.equal(await item.locator('.queue-meta').isVisible(),false);
      if(width<=540){
        const [title,badge,app]=await summary.evaluate(n=>['.queue-title','.hc-badge','.queue-app'].map(s=>{
          const {top,bottom}=n.querySelector(s).getBoundingClientRect();return {top,bottom};
        }));
        assert.ok(title.bottom<=badge.top&&title.bottom<=app.top,'Release title comes before metadata on phones');
      }
      await summary.press('Enter');await visible('#items details[open] .queue-meta');
      assert.deepEqual(await item.locator('.queue-reasons li > span').allTextContents(),pending.messages);
      assert.match(await item.innerText(),/Open the queue in series/);
      await fit();
      await page.getByRole('button',{name:'Filter by reason: '+pending.messages[1],exact:true}).press('Enter');
      await visible('#queue-reason:focus');
      assert.equal(await el('#queue-reason option:checked').textContent(),pending.messages[1]);
      await el('#queue-status').selectOption('');
      assert.deepEqual(await queueTitles(),[pending.title,handled.title]);
      await el('#queue-app').selectOption('cinema');
      assert.deepEqual(await queueTitles(),[handled.title]);
      await el('#queue-reason').selectOption({label:pending.messages[0]});
      assert.match(await el('#items').innerText(),/No matching queue issues/);
      await el('#queue-clear').press('Enter');await visible('#queue-app:focus');
      assert.deepEqual(await queueTitles(),[pending.title,handled.title]);
      await el('#queue-status').selectOption('handled');
      await summary.press('Space');
      assert.match(await item.innerText(),/Operator note: Checked by operator/);
      assert.equal(writes,0,'Queue triage must not write');
      reviews=[handled];
      await click('#views > a[href="#overview"]');
      await el(reviewLink+' small:visible').waitFor({state:'hidden'});
      assert.equal(await el('#queue-link').isVisible(),false);
      assert.equal(await el('#verdict').innerText(),'Check the last run');
      queueWarning=false;
      await click(reviewLink);await visible(reviewLink+'[aria-current=page]');
      for(const [view,target] of Object.entries(views)){
        const link=`#views > a[href="#${view}"]`;
        await click(link);await visible(link+'[aria-current=page]');await visible(target);
        await visible(`[data-tab="${view}"] h1`);await fit();
        if(view==='overview'){
          await el('#jobs').waitFor({state:'hidden'});
          assert.doesNotMatch(await el('#verdict').innerText(),/queue|decision/i);
        }
        if(process.env.SHOTS&&[390,1440].includes(width)&&['overview','activity','settings'].includes(view))
          await page.screenshot({path:`${process.env.SHOTS}/${view}-${theme}-${width}.png`});
        if(view==='activity'){await page.keyboard.press('/');assert.ok(await el('#title').evaluate(n=>document.activeElement===n))}
      }
      const edit=name=>page.getByRole('button',{name:'Edit '+name,exact:true}).click();
      const ask='dialog[open]:not(.editor)';
      await edit('cinema');await fit();
      const key=el('#fields [name=key]'),type=el('#fields [name=type]'),tls=el('#fields [name=verify_tls]');
      await type.selectOption('sonarr');assert.match(await key.getAttribute('placeholder'),/type/);
      await page.getByRole('button',{name:'Test connection'}).click();
      await click('#commands .hc-primary');assert.equal(edits,0);
      await type.selectOption('radarr');assert.equal(await key.getAttribute('placeholder'),'Keep saved key');
      await tls.uncheck();assert.match(await key.getAttribute('placeholder'),/TLS/);
      await page.getByRole('button',{name:'Test connection'}).click();
      await click('#commands .hc-primary');assert.equal(edits,0);
      await tls.check();assert.equal(await key.getAttribute('placeholder'),'Keep saved key');
      await el('#fields [name=url]').fill('http://example.invalid');
      await page.keyboard.press('Escape');await visible(ask);await fit();await page.keyboard.press('Escape');
      await el(ask).waitFor({state:'detached'});assert.equal(await el('#fields [name=url]').inputValue(),'http://example.invalid');
      await click('#cancel');await click(ask+' .hc-primary');await el('.editor').waitFor({state:'hidden'});
      await edit('cinema');assert.equal(await el('#fields [name=url]').inputValue(),'http://cinema:7878');await click('#cancel');
      await click('#new');await el('#fields [name=name]').fill('sample');await el('#fields [name=url]').fill('http://sample:7878');
      await el('#fields [name=key]').fill('fictional');await click('#commands .hc-primary');await edit('sample');
      await click('#commands .hc-danger');await click(ask+' button:first-child');assert.equal(deletes,0);
      // close() removes [open] before the close event releases the confirmation guard.
      await el('dialog:not(.editor)').waitFor({state:'detached'});
      await el('#commands .hc-danger').evaluate(b=>{b.click();b.click()});
      assert.equal(await el(ask).count(),1);await el(ask+' .hc-danger').evaluate(b=>{b.click();b.click()});
      await page.getByRole('button',{name:'Edit sample'}).waitFor({state:'detached'});
      await click('#out');await page.getByRole('heading',{name:'Sign in',exact:true}).waitFor();
      await visible('#secret');await fit();await el('#secret').fill('only fictional');await click('#auth button');
      await visible('#limits article');assert.equal(deletes,1);assert.deepEqual(errors,[]);
      console.log(theme,width,'OK');await page.close();
    }
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
