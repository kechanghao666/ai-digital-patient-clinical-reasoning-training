// Use only a disposable simulator instance and a Mandarin WAV followed by 2s of silence.
import { chromium } from "playwright-core";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import assert from "node:assert/strict";

const base = process.env.VOICE_TEST_URL || "http://127.0.0.1:8173";
const path = resolve(process.argv[2]);
assert.equal((await (await fetch(base + "/health")).json()).patient_adapter, "simulator");
const ownerId = "demo-voice-" + Date.now();
const headers = { "X-Owner-Id": ownerId };
const sid = (await (await fetch(base + "/api/sessions?case_id=CASE-001", { method: "POST", headers })).json()).session_id;
assert(sid);
const events = async () => (await (await fetch(base + "/api/sessions/" + sid, { headers })).json()).state.events;
const out = process.argv[3];
if (out) mkdirSync(out);
const browser = await chromium.launch({
  channel: process.env.VOICE_BROWSER || "msedge",
  args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--use-file-for-fake-audio-capture=" + path],
});
try {
  const page = await browser.newPage({ viewport: {width: 390,height: 840} });
  page.setDefaultTimeout(30000);
  const errors = [];
  page.on("pageerror", e => errors.push(String(e)));
  page.on("response", res => { if (res.url().includes("/voice/")) console.log(res.status(), res.headers()["content-type"]); });
  await page.addInitScript(ownerId => {
    sessionStorage.setItem("clinic.identity", JSON.stringify({
      mode: "demo", ownerId, user: { id: ownerId, username: "demo", display_name: "合成学生", role: "student" },
    }));
    const open = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    window.tracks = [];
    navigator.mediaDevices.getUserMedia = async (...args) => {
      const stream = await open(...args);
      window.tracks.push(...stream.getTracks());
      return stream;
    };
  }, ownerId);
  const shot = async name => {
    if (out) await page.screenshot({path: resolve(out, name + ".png")});
  };
  const button = name => page.getByRole("button", { name, exact: true });
  const draft = page.getByLabel("问诊内容");
  const recorded = () => page.waitForFunction(() => document.querySelector('[aria-label="问诊内容"]')?.value.length > 0);
  const playing = () => page.getByText("患者正在回答", { exact:true }).waitFor();
  const released = async () => assert(await page.evaluate(() => window.tracks.every(t => t.readyState === "ended")));
  await page.route("**/voice", route => route.fulfill({status:503,json:{detail:"offline"}}), {times:1});
  await page.goto(base + "/#/training/" + sid);
  try {
    await button("重新连接语音").click();
    await page.route("**/voice/transcribe", route => route.fulfill({json:{text:"有教物过敏吗，服用华法灵吗"}}), {times:1});
    await button("连续对话").click();
    await recorded();
    await page.waitForTimeout(3300);
    assert.equal((await events()).length, 0);
    assert.equal(await draft.inputValue(), "有教物过敏吗，服用华法灵吗");
    await button("回听本段录音").click();
    await page.getByText("正在回听本段录音").waitFor();
    await page.getByText("已暂停自动发送，请确认后手动发送").waitFor();
    assert.equal((await events()).length, 0);
    await button("将“华法灵”改为“华法林”").click();
    assert.equal(await draft.inputValue(), "有教物过敏吗，服用华法林吗");
    await button("将“教物过敏”改为“药物过敏”").click();
    assert.equal(await draft.inputValue(), "有药物过敏吗，服用华法林吗");
    await button("恢复转写原文").click();
    assert.equal(await draft.inputValue(), "有教物过敏吗，服用华法灵吗");
    await button("撤销本段转写").click();
    assert.equal(await draft.inputValue(), "");
    assert.equal(await button("回听本段录音").count(), 0);
    await draft.fill("胸闷吗");
    await page.route("**/voice/transcribe", route => route.fulfill({json:{text:"之前有没有出现过心机"}}), {times:1});
    await button("语音输入").click();
    await button("将“出现过心机”改为“出现过心悸”").click();
    assert.equal(await draft.inputValue(), "胸闷吗，之前有没有出现过心悸");
    await button("恢复转写原文").click();
    await button("撤销本段转写").click();
    assert.equal(await draft.inputValue(), "胸闷吗");
    assert.equal((await events()).length, 0);
    await released();
    await draft.fill("");
    await page.route("**/voice/transcribe", route => route.fulfill({
      json: {text:"昨天没打胰岛素，今天用了12单位吗"},
    }), {times: 1});
    await button("连续对话").click();
    await page.getByText(/含数字、否定或用药信息/).waitFor();
    await page.waitForTimeout(3200);
    assert.equal(await draft.inputValue(), "昨天没打胰岛素，今天用了12单位吗");
    assert.equal((await events()).length, 0);
    await released();
    await draft.fill("");
    await page.route("**/voice/transcribe", route => route.fulfill({json:{text:"您说的是时好客吗"}}), {times:1});
    await button("连续对话").click();
    await page.getByText(/部分转写无法确认/).waitFor();
    await page.waitForTimeout(3200);
    assert.equal(await draft.inputValue(), "您说的是时好客吗");
    assert.equal((await events()).length, 0);
    await released();
    await draft.fill("");
    await page.route("**/voice/transcribe", route => route.fulfill({json:{text:"沙丁暗醇还在用吗"}}), {times:1});
    await button("连续对话").click();
    await button("将“沙丁暗醇”改为“沙丁胺醇”").click();
    assert.equal(await draft.inputValue(), "沙丁胺醇还在用吗");
    await button("恢复转写原文").click();
    assert.equal(await draft.inputValue(), "沙丁暗醇还在用吗");
    assert.equal((await events()).length, 0);
    await released();
    for (const text of ["是几 mL 呢", "之前用过青霉素吗", "今天是半支吗", "每天打几个单位", "隔日服还是每天服", "停针多久了", "之前是 BID 吗"]) {
      await draft.fill("");
      await page.route("**/voice/transcribe", route => route.fulfill({json:{text}}), {times:1});
      await button("连续对话").click();
      await page.getByText(/含数字、否定或用药信息/).waitFor();
      assert.equal(await draft.inputValue(), text);
      assert.equal((await events()).length, 0);
      await released();
    }
    await page.route("**/voice/transcribe", route => route.fulfill({
      status: 503, contentType: "application/json", body: JSON.stringify({detail:"语音处理失败，可继续文字问诊"}),
    }), {times: 1});
    await draft.fill("保留草稿");
    await button("语音输入").click();
    await page.getByText(/语音处理失败/).waitFor();
    await released();
    assert.equal(await draft.inputValue(), "保留草稿");
    assert.equal((await events()).length, 0);
    await draft.fill("");
    await button("语音输入").click();
    await recorded();
    await released();
    console.log("transcript", await draft.inputValue());
    assert.match(await draft.inputValue(), /不舒服|持续多久/);
    assert.equal((await events()).length, 0);
    await shot("transcript");
    await draft.fill("您胸痛多久了？");
    await shot("corrected");
    await button("发送").click();
    await playing();
    await shot("playing");
    assert.equal((await events())[0].intent, "您胸痛多久了？");
    await button("停止播放").click();
    await button("连续对话").click();
    await recorded();
    await shot("countdown");
    await draft.fill("手动修订");
    await page.waitForTimeout(3300);
    assert.equal((await events()).length, 1);
    await draft.fill("");
    await button("连续对话").click();
    await recorded();
    await playing();
    await button("结束录音").waitFor();
    await button("结束对话").click();
    await released();
    assert.equal((await events()).length, 2);
    await page.getByRole("tab", {name:/评分与复盘/}).click();
    await page.getByRole("button", {name:/重听第/}).first().click();
    await playing();
    await button("停止播放").click();
    assert.equal((await events()).length, 2);
    await page.getByRole("tab", {name:/问诊与检查/}).click();
    await button("语音输入").click();
    await button("结束录音").waitFor();
    await page.getByRole("tab", {name:/病历与诊断/}).click();
    await released();
    await page.evaluate(() => {
      navigator.mediaDevices.getUserMedia = async () => { throw new DOMException("blocked", "NotAllowedError"); };
    });
    await page.getByRole("tab", {name:/问诊与检查/}).click();
    await button("语音输入").click();
    await page.getByText(/麦克风权限未开启/).waitFor();
    await draft.fill("可以继续文字问诊");
    assert(await button("发送").isEnabled());
    assert.equal((await events()).length, 2);
    assert.deepEqual(errors, []);
    console.log("PASS voice draft, manual correction, auto-send cancellation, auto-resume, stop, replay, exit");
  } catch (e) {
    console.log(errors, await page.locator(".voice-row").allTextContents());
    throw e;
  }
} finally {
  await browser.close();
}
