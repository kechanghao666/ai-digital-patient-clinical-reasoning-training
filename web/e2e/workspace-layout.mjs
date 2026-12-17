// Read-only browser checks for the all-specialty demo instance.
import assert from "node:assert/strict";
import { chromium } from "playwright-core";

const base = new URL(process.env.BASE).origin;
assert.equal(new URL(base).hostname, "127.0.0.1");
assert.equal((await (await fetch(base + "/api/auth/config")).json()).mode, "demo");
const browser = await chromium.launch(process.env.CHROME ?
  { executablePath: process.env.CHROME } : { channel: "msedge" });
const errors = [];
try {
  const page = await browser.newPage({ viewport: {width:2520,height:1270}, reducedMotion:"no-preference" });
  page.on("pageerror", e => errors.push(e.message));
  const shot = async name => {
    if (!process.env.OUT) return;
    await page.mouse.move(0,0);
    await page.screenshot({path:process.env.OUT + "/" + name + ".png"});
  };
  const button = name => page.getByRole("button",{name,exact:true});
  async function widths(name) {
    for (const width of [2520,1440,1024,870,768,390,320]) {
      await page.setViewportSize({width,height:width===2520 ? 1270 : 900});
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth),0,name + " " + width);
      if (width===2520 || width===390 || width===1440) await shot(name + width);
    }
    await page.setViewportSize({width:2520,height:1270});
    console.log(name, "7 widths OK");
  }
  await page.goto(base);
  await page.getByLabel("演示身份").waitFor();
  const genome = page.locator(".genome");
  assert.ok(await page.locator(".scene-wrap").evaluate(el => el.clientHeight >= innerHeight && el.clientWidth === innerWidth));
  assert.equal(await genome.evaluate(el => getComputedStyle(el).animationPlayState),"running");
  await page.emulateMedia({reducedMotion:"reduce"});
  assert.equal(await genome.evaluate(el => getComputedStyle(el).animationName),"none");
  await page.emulateMedia({reducedMotion:"no-preference"});
  await widths("login");
  await page.emulateMedia({reducedMotion:"reduce"});
  await button("教师").click();
  await button("登录").click();
  await page.locator(".resource-totals").waitFor();
  await page.locator(".brief-stats").waitFor();
  await widths("overview");
  await page.locator(".dept-rank").first().click();
  await page.locator(".case-preview").waitFor();
  const selected = new URLSearchParams(page.url().split("?")[1]).get("dept");
  assert.ok(selected);
  assert.equal(await page.getByLabel("按科室筛选").inputValue(), selected);
  await page.getByLabel("按科室筛选").selectOption("");
  await page.locator("#case-manager-search").fill("no-such-case-xyz");
  await button("清除筛选").click();
  await page.locator(".case-preview ol").waitFor();
  const count = await page.locator(".case-index .list-item").count();
  const versions = page.getByLabel("显示所有版本");
  await versions.check();
  assert.ok((await page.locator(".case-index .list-item").count()) > count);
  await versions.uncheck();
  assert.equal(await page.locator(".case-index .list-item").count(), count);
  await page.locator(".case-preview ol").waitFor();
  const desk = page.locator(".case-desk");
  const checkDesk = async () => {
    const [left,right] = await desk.evaluate(el => [...el.children].map(c => [c.offsetTop,c.offsetHeight]));
    assert.deepEqual(left,right);
    assert.ok(left[1] > 420);
  };
  await checkDesk();
  await widths("cases");
  await button("打开此版本").click();
  await page.getByLabel("病例标题",{exact:true}).waitFor({state:"attached"});
  await checkDesk();
  await shot("editor");
  await page.locator(".editor-jumps").getByText("检查与回报").click();
  assert.ok(await page.locator(".case-exams").evaluate(el => el.getBoundingClientRect().top < innerHeight));
  await page.locator(".editor-jumps").getByText("基本资料").click();
  const offsets = () => page.evaluate(() => [scrollY,document.querySelector(".case-scroll").scrollTop,document.querySelector(".case-editor").scrollTop]);
  const start = await offsets();
  await page.locator(".case-scroll").evaluate(el => el.scrollTop=300);
  assert.deepEqual(await offsets(),[start[0],300,start[2]]);
  await page.locator(".case-editor").evaluate(el => el.scrollTop=400);
  assert.deepEqual(await offsets(),[start[0],300,400]);
  await page.locator(".list-item").nth(2).click();
  await page.waitForFunction(() => document.querySelectorAll(".case-index .list-item")[2]?.getAttribute("aria-current") === "true");
  assert.equal((await offsets())[2],0);
  await widths("editing");
  for (const sub of ["scores","feedback","dashboard"]) {
    await page.goto(base + "/#/teacher/" + sub);
    await page.locator(sub === "dashboard" ? ".dashboard-queue" : ".ready-records").waitFor();
    await widths(sub);
  }
  await page.getByRole("button",{name:"退出登录",exact:true}).click();
  await button("登录").click();
  await page.locator(".library-actions").first().waitFor();
  await widths("library");
  await page.goto(base + "/#/trainings");
  await page.locator(".compact-list,.empty-action").first().waitFor();
  await widths("trainings");
  assert.deepEqual(errors,[]);
} finally { await browser.close(); }
