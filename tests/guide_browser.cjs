// After make guide, run with Playwright installed. All interactions stay on a local file.
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const assert = require("node:assert/strict");

async function main(edition) {
  const steam=edition==="bazzite";
  const location = pathToFileURL(path.resolve(__dirname, "../output", steam?"bazzite":".","html/index.html")).href;
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    page.on("request", req => { if(req.url()!==location) errors.push(req.url()); });
    await page.goto(location);
    assert.equal(await page.locator("html").getAttribute("data-controller"), steam?"steam":"gamecube");
    assert.equal(await page.locator("svg [data-key=Z]").getAttribute("aria-label"), steam?"View":"Z");
    assert.equal(await page.locator("svg [data-key=Start]").getAttribute("aria-label"), steam?"Menu":"Start");
    assert.equal(await page.locator("svg [data-key=L]").getAttribute("aria-label"), steam?"L1":"L");
    assert.equal(await page.locator("svg [data-key=R]").getAttribute("aria-label"), steam?"R1":"R");
    async function check(label) {
      const problems=await page.evaluate(()=>{
        const bad = [];
        if (document.body.scrollWidth>innerWidth+1) bad.push("viewport overflow");
        for(const node of document.querySelectorAll("button,.ticket,.entry code,.entry small,h2,h3,.seq")) {
          if(node.clientWidth && node.scrollWidth>node.clientWidth+2) bad.push(node.textContent.slice(0,50));
          const r=node.getBoundingClientRect();
          if(r.width>0&&(r.left< -1 || r.right>innerWidth+1)) bad.push("element outside viewport");
        }
        return bad;
      });
      if (process.env.STEAN_SCREENSHOTS) {
        fs.mkdirSync(process.env.STEAN_SCREENSHOTS,{recursive:true});
        await page.screenshot({path:path.join(process.env.STEAN_SCREENSHOTS,(steam?"bazzite-":"")+"guide-"+label+".png"),fullPage:true});
      }
      assert.deepEqual(problems,[],label+" layout "+problems[0]);
    }
    for (const [width,height] of [[1232,868],[944,760],[624,538],[460,760],[339,540]]) {
      await page.setViewportSize({width,height});
      await page.keyboard.press("Escape");
      assert.equal(await page.locator("#grid .entry").count(),16);
      await check("home-"+width);
      for(const key of ["ArrowLeft","x","a","a"]) await page.keyboard.press(key);
      assert.equal(await page.locator("#prompt").textContent(),".js orchard");
      assert.equal(await page.locator("#edition").getAttribute("href"),"https://newdarwindev.github.io/stean-deck-platform/"+(steam?"":"bazzite/")+"#fixture/js/orchard");
      assert.equal(await page.evaluate(()=>location.hash),"#fixture/js/orchard");
      await page.keyboard.press("r");
      assert.equal(await page.locator(".chooser [aria-pressed=true]").textContent(),steam?"R1 · Right":"R · Right");
      await check("pick-"+width);
      await page.keyboard.press("Backspace");
      assert.equal(await page.locator("#grid .entry").count(),5);
      await page.keyboard.press("Escape");
      await page.locator("#search").fill("greenhouse");
      await check("find-"+width);
      await page.locator("#search").fill(".tts lj");
      await page.locator("#grid .entry").first().click();
      const message="I am testing the guest guide.";
      await page.locator("#say").fill(message);
      assert.equal(await page.locator("#prompt").textContent(),".tts lj "+message);
      assert.equal(await page.evaluate(()=>location.hash),"#fixture/tts/lj");
      await check("speak-"+width);
      await page.locator("#search").fill(".tts music-flex");
      await page.locator("#grid .entry").first().click();
      assert.equal(await page.locator("#say").getAttribute("aria-label"),"Describe the music");
      await page.locator("#say").fill("Harp and bass");
      assert.equal(await page.locator("#prompt").textContent(),".tts music-flex Harp and bass");
      assert.equal(await page.evaluate(()=>location.hash),"#fixture/tts/music-flex");
      await check("music-"+width);
    }
    await page.setViewportSize({width:944,height:760});
    for(const key of ["Start","↑","A","Z"]) await page.locator('svg [data-key="'+key+'"]').click();
    assert.equal(await page.locator("#prompt").textContent(),".dash list");
    for(const key of ["Start","Z","↑"])await page.locator('svg [data-key="'+key+'"]').click();
    assert.equal(await page.locator("#prompt").textContent(),"...");
    await page.evaluate(()=>{location.hash="fixture/js/orchard"});
    await page.waitForFunction(()=>document.querySelector("#prompt")?.textContent===".js orchard");
    await page.evaluate(()=>{location.hash="fixture/removed"});
    await page.waitForFunction(()=>!document.querySelector("#prompt"));
    await page.evaluate(()=>choose(routes.get("#fixture/js/odd")));
    await page.locator(".sample img").evaluate(image=>image.decode());
    assert.equal(await page.locator(".sample img").evaluate(image=>image.naturalWidth),944);
    await page.locator(".sample").click();
    assert.equal(await page.locator("#zoom[open]").count(),1);
    await page.keyboard.press("Escape");
    await page.waitForFunction(()=>!document.querySelector("#zoom").open);
    assert.equal(await page.locator("#prompt").textContent(),".js odd");
    const count=await page.evaluate(()=>{
      // Do not flood the browser's URL bar while traversing the entire tree.
      remember=()=>{};
      speechText="Hello"; musicText="Warm jazz";
      const seen=new Set();
      for(const record of all) {
        press("Start");
        for(const symbol of record.buttons) press(symbol);
        if(!document.querySelector("#prompt") || document.querySelector("#prompt").textContent!==record.cmd) throw new Error("unreachable "+record.cmd);
        seen.add(record.cmd);
      }
      return [all.length,seen.size];
    });
    assert.equal(count[0],count[1]);
    assert.deepEqual(errors,[]);
    console.log(edition+" "+count[0]+" sequences, five widths, both focus markers, search, speech and music passed with no outside requests");
  } finally {
    await browser.close();
  }
}
main("strix").then(()=>main("bazzite")).catch(e=>{console.error(e);process.exitCode=1;});
