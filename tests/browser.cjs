const {chromium} = require('playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const origin='http://127.0.0.1:8338';
const password=fs.readFileSync('.env','utf8').match(/^INDEX_PASSWORD=(\S+)/m)[1];
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  const context=await browser.newContext({httpCredentials:{username:'reader',password,origin},
    viewport:{width:1200,height:840},deviceScaleFactor:1.35});
  const page=await context.newPage();
  const api=context.request;
  page.setDefaultTimeout(35000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  async function get(path){
    const res=await api.get(origin+path);
    assert.ok(res.ok(),String(res.status()));
    return res.json();
  }
  async function set(profile){
    const res=await api.put(origin+'/profiles/personal',{data:profile});
    assert.ok(res.ok(),String(res.status()));
  }
  const shot=name=>page.screenshot({path:'docs/'+name+'.png'});
  const tab=name=>page.click('[data-view="'+name+'"]');
  async function change(action){
    const [response]=await Promise.all([page.waitForResponse(r=>r.url().includes('/recommendations/personal')),action()]);
    assert.ok(response.ok());
    await response.finished();
    await page.waitForTimeout(300);
    await page.waitForSelector('#profile:enabled');
    await page.waitForLoadState('networkidle');
  }
  const first=action=>page.locator('article [data-action="'+action+'"]').first().click();
  let original;
  try {
    original=await get('/profiles/personal');
    await set({weights:{},ratings:{},saved:[],mode:'mix'});
    const report={health:await get('/health')};
    await page.goto(origin,{waitUntil:'networkidle'});
    await page.locator('#count').filter({hasText:'144'}).waitFor();
    await page.selectOption('#profile','science');
    await page.waitForSelector('#profile:enabled');
    await page.waitForLoadState('networkidle');
    await shot('profile');
    await page.selectOption('#profile','personal');
    await page.waitForSelector('#profile:enabled');
    await page.waitForLoadState('networkidle');
    await tab('all');
    await page.fill('#query','Википедии');
    await page.selectOption('#topic','nlp');
    await shot('search');
    await change(()=>page.click('[data-id="785d127f3f5be332"][data-action="like"]'));
    await tab('feed');
    await shot('before');
    const take=async()=> (await get('/recommendations/personal')).slice(0,5).map(
      ({p,score,positive,penalty,bonus})=>({id:p.id,title:p.title,topic:p.topic,score,positive,penalty,bonus}));
    report.before=await take();
    await change(()=>first('dislike'));
    await change(()=>page.fill('#nlp','2'));
    report.after=await take();
    await shot('feed');
    await first('open');
    await shot('detail');
    await change(()=>page.click('dialog [data-action="save"]'));
    await page.reload({waitUntil:'networkidle'});
    await tab('history');
    assert.equal(await page.locator('article').count(),2);
    await shot('history');
    await tab('saved');
    assert.equal(await page.locator('article').count(),1);
    const [download]=await Promise.all([page.waitForEvent('download'),page.click('#export')]);
    assert.ok(fs.readFileSync(await download.path(),'utf8').includes(report.after[0].title));
    await shot('saved');
    await tab('ask');
    const query=require('../data/evaluation.json')[0].question;
    await page.fill('#question',query);
    await page.click('#askform button[type=submit]');
    await page.locator('#answer article').first().waitFor({timeout:110000});
    report.answer=await page.locator('#answer h3').first().innerText();
    console.log(report.answer);
    await shot('answer');
    await page.selectOption('#profile','math');
    await page.waitForSelector('#profile:enabled');
    await page.waitForLoadState('networkidle');
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await shot('mobile');
    await page.setViewportSize({width:1260,height:925});
    await page.goto(origin+'/docs',{waitUntil:'networkidle'});
    await page.locator('.opblock').first().waitFor();
    await shot('swagger');
    assert.deepEqual(errors,[]);
    fs.writeFileSync('results/browser.json',JSON.stringify(report,null,2)+'\n');
    console.log(report.before[0],report.after[0],report.answer);
  } catch(e) {
    console.error(errors,await page.locator('body').innerText().then(s=>s.slice(0,450)));
    throw e;
  } finally {
    if(original) await set(original);
    await browser.close();
  }
})().catch(err=>{console.error(err);process.exitCode=1;});
