// Run against a disposable demo server with all specialties enabled.
import assert from "node:assert/strict";
import { chromium } from "playwright-core";

const base = new URL(process.env.BASE).origin;
assert.equal(new URL(base).hostname, "127.0.0.1");
const nexent = process.env.TEST_NEXENT === "1";
const direct = nexent || process.env.TEST_SPARK === "1";
const provider = nexent ? "nexent" : direct ? "spark" : "simulator";
const source = nexent ? "Nexent 选取事实" : "星火直连选取事实";
assert.equal((await (await fetch(base + "/health")).json()).patient_adapter, provider);
assert.equal((await (await fetch(base + "/api/auth/config")).json()).mode, "demo");
const browser = await chromium.launch(process.env.CHROME ?
  { executablePath: process.env.CHROME } : { channel: "msedge" });
try {
  for (const width of direct ? [1366] : [1920, 1366, 1122, 768, 390, 320]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    page.setDefaultTimeout(direct ? 65000 : 20000);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(base);
    const owner = "demo-course-" + width;
    await page.getByLabel("演示身份").fill(owner);
    await page.getByRole("button", { name: "登录", exact: true }).click();
    await page.locator(".nav-user, .user-name").first().waitFor({ state: "attached" });
    const row = page.locator("tbody tr").filter({hasText:"SIM-0405"});
    await row.waitFor();
    assert.ok(await row.evaluate(el => el.closest(".table-wrap").scrollWidth <= el.closest(".table-wrap").clientWidth));
    const challenge = width === 320 || width === 1366;
    const heights = await page.locator(".library-filters :is(select,input)").evaluateAll(els => els.map(el => el.offsetHeight));
    assert.ok(heights.length >= 4 && heights.every(h => h >= 36 && h <= 48 && h === heights[0]));
    assert.equal(await page.locator(".library-actions button").count(), 137);
    const mode = challenge ? "深度情境" : width === 390 ? "进阶练习" : "基础训练";
    await page.getByRole("button", {name:mode, exact:true}).click();
    assert.equal(await page.locator(".library-actions button").count(), width === 390 ? 132 : 137);
    if (challenge) await row.getByText("v6", {exact:true}).waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    async function checkLayout() {
      if (width <= 1120) return;
      const [left, top, bottom] = await Promise.all([".dialog", ".exam-request", ".exam-results"].map(s => page.locator(s).boundingBox()));
      assert.ok(Math.abs(left.y - top.y) < 1 && Math.abs(left.y + left.height - bottom.y - bottom.height) < 1);
      assert.ok(bottom.height > 200 && top.y + top.height < bottom.y);
    }
    const creation = page.waitForResponse(r => r.request().method() === "POST" && r.url().includes("case_id=SIM-0405"));
    await row.getByRole("button", {name:"开始训练"}).click();
    const created = await (await creation).json();
    assert.equal(created.case.version, challenge ? 6 : width === 390 ? 4 : 5);
    const id = created.session_id;
    const click = text => page.getByText(text, { exact: true }).click();
    const report = value => page.locator("table[aria-label='血氧饱和度模拟报告']")
      .getByText(value, { exact: false }).waitFor();
    async function treat(name) {
      await page.getByRole("tab", { name: /处置与提交/ }).click();
      await page.getByRole("radio", { name }).check();
      await page.getByText(/确认执行所选处置/).click();
      const pending = page.waitForResponse(r => r.request().method() === "POST" && r.url().includes(id));
      await click("执行");
      assert.ok((await pending).ok());
      await page.getByText(/最近：/).first().waitFor();
      await page.getByRole("tab", { name: /问诊与检查/ }).click();
    }
    await page.getByRole("tab", {name:/处置与提交/}).click();
    assert.equal(await page.locator('input[name="tx"]:checked').count(), 0);
    await page.getByRole("radio", {name:/自拟处置/}).check();
    await page.getByLabel(/自拟处置、依据/).fill("结合影像，请专科评估后复查。");
    await click("仅记录计划");
    await page.getByText(/最近：.*请专科评估/).waitFor();
    await page.getByRole("tab", {name:/问诊与检查/}).click();
    await page.locator(".exam-results").waitFor();
    await checkLayout();
    const ask = page.waitForResponse(r=>r.url().endsWith("/ask"));
    await page.locator("#patient-question").fill("哪里不舒服");
    await page.locator("#patient-question").press("Enter");
    assert.ok((await ask).ok());
    if (direct) {
      await page.getByText(source, { exact: true }).waitFor();
      await page.locator("#patient-question").fill("具体是什么运动，喘不喘？");
      await page.locator("#patient-question").press("Enter");
      await page.locator(".turn.patient .text").filter({ hasText: "羽毛球" }).waitFor();
      assert.equal(await page.getByText(source, {exact:true}).count(), 2);
    }
    if (!direct && width === 1366) {
      // Hold the round-trip after saving. Enter must queue exactly once; an
      // edited draft must stay unsent. Count requests, not loading bubbles.
      const field = page.locator("#patient-question");
      await page.locator(".turn.patient .reply-source").first().waitFor();
      await page.locator(".sync-note").waitFor({state:"detached"});
      let posts = 0;
      page.on("request", r => { if (r.url().endsWith("/ask")) posts++; });
      for (const edit of [false, true]) {
        let resume;
        const barrier = new Promise(resolve => { resume = resolve; });
        const path = "**/api/sessions/" + id;
        const hold = async route => {
          if (route.request().method() === "GET") await barrier;
          await route.continue();
        };
        await page.route(path, hold);
        const heldResponse = page.waitForResponse(r => r.url().endsWith("/api/sessions/" + id) && r.request().method() === "GET");
        try {
          await field.fill("以前得过什么病？");
          await field.press("Enter");
          await page.locator(".sync-note").waitFor();
          await field.fill("有什么过敏吗？");
          await field.press("Enter");
          await page.getByRole("button", {name:"待发送", exact:true}).waitFor();
          if (edit) await field.fill("以前有哪些药物过敏？");
          assert.equal(posts, edit ? 3 : 1);
        } finally {
          resume();
          await heldResponse;
          await page.unroute(path, hold);
        }
        if (!edit) await page.locator(".turn.patient .reply-source").nth(2).waitFor();
        await page.locator(".sync-note").waitFor({state:"detached"});
        assert.equal(await field.inputValue(), edit ? "以前有哪些药物过敏？" : "");
        assert.equal(posts, edit ? 3 : 2);
      }
      await field.fill("");
    }
    const cue = await page.locator(".turn .patient-cue").first().innerText();
    assert.ok(cue.trim());
    await page.locator("#exam-search").fill("血氧饱和度");
    await click("开单");
    await report("98%");
    await page.getByLabel("等待分钟").selectOption("30");
    await click("推进时间");
    await click("病情变化后复查血氧饱和度");
    await report("88%");
    await treat(challenge ? /^启动急诊联合处置/ : /^紧急评估呼吸循环/);
    await click("病情变化后复查血氧饱和度");
    await report("94%");
    await checkLayout();
    await treat(/^补救后床旁/);
    await page.reload();
    assert.equal(await page.locator(".turn .patient-cue").first().innerText(), cue);
    for (const value of ["98%", "88%", "94%"]) await report(value);
    assert.equal(await page.getByText("病情变化后复查血氧饱和度").count(), 0);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.getByRole("tab", {name:/处置与提交/}).click();
    page.once("dialog", dialog=>dialog.accept());
    await click("提交并评分");
    await page.getByText("问诊沟通回顾").waitFor();
    await page.getByText(/相关事件：.*1/).first().waitFor();
    if (direct) {
      const response = page.waitForResponse(r => r.url().endsWith("/feedback") && r.request().method() === "POST");
      await click("生成反馈");
      const draft = await (await response).json();
      assert.equal(draft.source, provider);
      assert.deepEqual(draft.items, []);
      await page.getByText("模型反馈已生成，教师复核后可见。").waitFor();
      assert.ok(await page.getByRole("button", {name:"等待教师复核"}).isDisabled());
    }
    assert.deepEqual(errors, []);
    console.log(provider, width, "SIM-0405: 98% → 88% → 94%, reload OK");
    await page.close();
  }
} finally {
  await browser.close();
}
