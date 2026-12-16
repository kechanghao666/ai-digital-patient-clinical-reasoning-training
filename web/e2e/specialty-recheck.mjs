// Run against a disposable demo server with all specialties enabled.
import assert from "node:assert/strict";
import { chromium } from "playwright-core";

const base = new URL(process.env.BASE).origin;
assert.equal(new URL(base).hostname, "127.0.0.1");
assert.equal((await (await fetch(base + "/health")).json()).patient_adapter, "simulator");
assert.equal((await (await fetch(base + "/api/auth/config")).json()).mode, "demo");
const browser = await chromium.launch(process.env.CHROME ?
  { executablePath: process.env.CHROME } : { channel: "msedge" });
try {
  for (const width of [1366, 768, 390, 320]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    page.setDefaultTimeout(8000);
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
    const creation = page.waitForResponse(r => r.request().method() === "POST" && r.url().includes("case_id=SIM-0405"));
    await row.getByRole("button", {name:width === 390 ? "进阶练习" : "开始训练"}).click();
    const created = await (await creation).json();
    assert.equal(created.case.version, width === 390 ? 4 : 5);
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
    const ask = page.waitForResponse(r=>r.url().endsWith("/ask"));
    await page.locator("#patient-question").fill("哪里不舒服");
    await page.locator("#patient-question").press("Enter");
    assert.ok((await ask).ok());
    const cue = await page.locator(".turn .patient-cue").innerText();
    assert.ok(cue.trim());
    await page.locator("#exam-search").fill("血氧饱和度");
    await click("开单");
    await report("98%");
    await page.getByLabel("等待分钟").selectOption("30");
    await click("推进时间");
    await click("病情变化后复查血氧饱和度");
    await report("88%");
    await treat(/^紧急评估呼吸循环/);
    await click("病情变化后复查血氧饱和度");
    await report("94%");
    await treat(/^补救后床旁/);
    await page.reload();
    assert.equal(await page.locator(".turn .patient-cue").innerText(), cue);
    for (const value of ["98%", "88%", "94%"]) await report(value);
    assert.equal(await page.getByText("病情变化后复查血氧饱和度").count(), 0);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.getByRole("tab", {name:/处置与提交/}).click();
    page.once("dialog", dialog=>dialog.accept());
    await click("提交并评分");
    await page.getByText("问诊沟通回顾").waitFor();
    await page.getByText(/相关事件：.*1/).first().waitFor();
    assert.deepEqual(errors, []);
    console.log(width, "SIM-0405: 98% → 88% → 94%, reload OK");
    await page.close();
  }
} finally {
  await browser.close();
}
