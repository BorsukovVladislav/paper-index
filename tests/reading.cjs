const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const origin = 'http://127.0.0.1:8338';
(async()=>{
  const browser = await chromium.launch({channel:'chrome',headless:true});
  try {
    const page = await browser.newPage({viewport:{width:1280,height:940}});
    const errors=[];
    page.on('pageerror',err=>errors.push(err.message));
    await page.goto(origin,{waitUntil:'networkidle'});
    await page.click('[data-view="all"]');
    await page.check('#only-pdf');
    assert.match(await page.innerText('#count'),/Найдено: 36 /);
    await page.fill('#query','Алгоритм выбора структурных параметров');
    const card = page.locator('#list article');
    assert.equal(await card.count(),1);
    assert.equal(await card.locator('a.read-original').getAttribute('href'),'https://crm.ics.org.ru/journal/article/2260/');
    await card.locator('[data-action="open"]').click();
    const [res] = await Promise.all([
      page.waitForResponse(r=>r.url().endsWith('/04c330b620b6811b/pdf')),
      page.click('#detail [data-action="pdf"]')]);
    assert.equal(res.status(),200);
    assert.equal((await res.body()).subarray(0,5).toString(),'%PDF-');
    await page.waitForSelector('#pdf-frame:visible');
    await page.waitForTimeout(3000);
    await page.screenshot({path:'docs/reader.png'});
    await page.click('#reader button');
    assert.ok(await page.isVisible('#detail'));
    await page.click('#detail form button');
    await page.route('**/papers/*/pdf',r=>r.fulfill({status:502,body:'Unavailable'}));
    await card.locator('[data-action="pdf"]').click();
    await page.getByText('Не удалось показать PDF',{exact:false}).waitFor();
    assert.ok(await page.isVisible('#pdf-tab'));
    await page.keyboard.press('Escape');
    await page.uncheck('#only-pdf');
    await page.fill('#query','Фильтрация помех и анализ характеристик');
    assert.equal(await card.locator('a.read-original').innerText(),'Найти статью');
    assert.equal(await card.locator('[data-action="pdf"]').count(),0);
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.deepEqual(errors,[]);
    console.log('Publisher link, PDF preview, return to card, fallback and mobile layout OK');
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
