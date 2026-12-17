import { chromium } from "playwright-core";
import { randomBytes } from "node:crypto";
import { existsSync, mkdirSync, mkdtempSync, rmSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

for (const key of ["BASE", "STUDENT", "STUDENT_PW", "CHROME", "OUT"]) {
  if (!process.env[key]) throw new Error(`Missing ${key}; use python web/e2e/student_keyboard.py`);
}
if (!existsSync(process.env.CHROME)) throw new Error("CHROME must identify an installed browser");
const BASE = process.env.BASE;
const OUT = process.env.OUT;
const STUDENT = process.env.STUDENT;
const TEMP_PW = process.env.STUDENT_PW;
const NEW_PW = randomBytes(24).toString("base64url");
const ZOOM = process.env.ZOOM_MODE || "100";
const VIEWPORT_MODE = process.env.VIEWPORT_MODE || "desktop";
const scale = Number(ZOOM) / 100;
const publicCase = process.env.DEMO_CASE || "CASE-004";
const VIEWPORTS = {
  desktop: { width: 1440, height: 900, deviceScaleFactor: 1, isMobile: false, hasTouch: false },
  tablet: { width: 820, height: 1180, deviceScaleFactor: 2, isMobile: true, hasTouch: true },
  mobile390: { width: 390, height: 844, deviceScaleFactor: 2, isMobile: true, hasTouch: true },
  mobile320: { width: 320, height: 568, deviceScaleFactor: 2, isMobile: true, hasTouch: true },
};
if (!VIEWPORTS[VIEWPORT_MODE]) throw new Error(`Unknown viewport mode: ${VIEWPORT_MODE}`);
mkdirSync(OUT, { recursive: true });
const traceFile = new URL(`../../docs/evidence/comprehensive-review-20261127/SIM-0${publicCase.at(-1)}-trace.json`, import.meta.url);
const trace = JSON.parse(readFileSync(traceFile, "utf8"));
const scenario = trace.result.state;
const questions = scenario.events.filter(e => e.action === "ask").map(e => e.intent);
const examNames = scenario.orders.map(o => o.exam_name);
const waitMinutes = scenario.events.find(e => e.action === "wait").result.advanced_minutes;

const evidence = {
  mode: "simulator", auth: "local", public_case: publicCase, real_model_calls: 0,
  zoom: ZOOM === "native200"
    ? { requested: "200%", method: "native browser page zoom via isolated tabs.setZoom", native_control_note: "measured before/after DPR and CSS viewport" }
    : scale > 1
    ? { requested: ZOOM + "%", method: "Chromium equivalent CSS viewport and DPR", native_control_note: "emulation mode" }
    : { requested: "100%", method: VIEWPORT_MODE === "desktop" ? "Chromium desktop baseline" : "Chromium simulated mobile viewport", native_control_note: "emulation mode" },
  viewport_mode: VIEWPORT_MODE,
  viewport: VIEWPORTS[VIEWPORT_MODE],
  viewport_samples: [],
  checks: [], focus_log: [], page_errors: [], console_errors: [], session: {},
};
const check = (name, ok, detail = "") => {
  evidence.checks.push({ name, ok: !!ok, detail });
  console.log(`${ok ? "✓" : "✗"} ${name}${detail ? `  ${detail}` : ""}`);
  return !!ok;
};
const settle = () => page.waitForTimeout(250);
let browser;
let context;
let page;
if (ZOOM === "native200") {
  // Native page zoom, isolated profile, no desktop keystrokes.
  const extension = mkdtempSync(path.join(tmpdir(), "patient-zoom-extension-"));
  writeFileSync(path.join(extension, "manifest.json"), JSON.stringify({
    manifest_version:3, name:"Isolated zoom test", version:"1.0", permissions:["tabs"],
    background:{service_worker:"worker.js"},
  }));
  writeFileSync(path.join(extension, "worker.js"), "chrome.runtime.onInstalled.addListener(()=>{});");
  try {
    context = await chromium.launchPersistentContext("", {
      executablePath:process.env.CHROME, viewport:null, headless:false,
      args:["--window-size=1440,900", "--disable-extensions-except="+extension, "--load-extension="+extension],
    });
    page = context.pages()[0] || await context.newPage();
    await page.goto(BASE+"/");
    await page.getByRole("heading",{name:"登录"}).waitFor();
    const metrics = () => page.evaluate(()=>({ dpr:devicePixelRatio,innerWidth,innerHeight }));
    const before = await metrics();
    const worker = context.serviceWorkers()[0] || await context.waitForEvent("serviceworker",{timeout:10000});
    const factor = await worker.evaluate(async origin => {
      const tab = (await chrome.tabs.query({})).find(t=>t.url?.startsWith(origin+"/"));
      if (!tab) throw Error("Test tab missing");
      await chrome.tabs.setZoom(tab.id, 2);
      return chrome.tabs.getZoom(tab.id);
    }, BASE);
    await page.waitForFunction(dpr=>devicePixelRatio >= dpr * 1.95, before.dpr, {timeout:10000});
    if (Math.abs(factor-2) > 0.01) throw Error("Native zoom failed");
    evidence.zoom.native = {before, after:await metrics(), factor};
    browser = {close:async()=>rmSync(extension,{recursive:true,force:true})};
  } catch (error) {
    await context?.close();
    rmSync(extension,{recursive:true,force:true});
    throw error;
  }
} else {
  browser = await chromium.launch({ executablePath: process.env.CHROME, args: ["--no-sandbox"] });
  const viewport = VIEWPORT_MODE === "desktop"
    ? (scale > 1
      ? { width: Math.round(1440 / scale), height: Math.round(900 / scale), deviceScaleFactor: scale, isMobile: false, hasTouch: false }
      : VIEWPORTS.desktop)
    : VIEWPORTS[VIEWPORT_MODE];
  context = await browser.newContext({
    viewport: { width: viewport.width, height: viewport.height },
    deviceScaleFactor: viewport.deviceScaleFactor,
    isMobile: viewport.isMobile,
    hasTouch: viewport.hasTouch,
    locale: "zh-CN",
  });
  page = await context.newPage();
  await page.goto(BASE + "/");
}
page.setDefaultTimeout(20000);
evidence.viewport = await page.evaluate(() => ({
  inner_width: innerWidth,
  inner_height: innerHeight,
  device_scale_factor: devicePixelRatio,
  touch_emulated: "ontouchstart" in window,
}));
page.on("console", (message) => {
  if (message.type() === "error" && !/status of 404/.test(message.text())) evidence.console_errors.push(message.text());
});
page.on("pageerror", (error) => evidence.page_errors.push(String(error)));
page.on("dialog", (dialog) => dialog.accept());

const activeInfo = () => page.evaluate(() => {
  const element = document.activeElement;
  const rect = element?.getBoundingClientRect();
  return {
    tag: element?.tagName || null,
    aria: element?.getAttribute("aria-label") || null,
    text: (element?.innerText || "").trim().slice(0, 60),
    visible: !!rect && rect.bottom > 0 && rect.top < innerHeight && rect.right > 0 && rect.left < innerWidth,
    focus_visible: !!element && element.matches(":focus-visible"),
    dpr: devicePixelRatio, inner_width: innerWidth, inner_height: innerHeight,
  };
});
async function checkMobileViewport(stage) {
  if (!VIEWPORT_MODE.startsWith("mobile")) return;
  const expectedWidth = VIEWPORTS[VIEWPORT_MODE].width;
  const actual = await page.evaluate((expected) => {
    const overflowing = [...document.querySelectorAll("body *")]
      .map((element) => {
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return {
          tag: element.tagName.toLowerCase(),
          class_name: typeof element.className === "string" ? element.className : "",
          text: (element.textContent || "").trim().slice(0, 60),
          left: Math.round(rect.left), right: Math.round(rect.right), width: Math.round(rect.width),
          min_width: style.minWidth, overflow_x: style.overflowX,
          scroll_width: element.scrollWidth, client_width: element.clientWidth,
        };
      })
      .filter((element) => element.right > expected + 1)
      .sort((a, b) => b.right - a.right)
      .slice(0, 8);
    return {
      inner_width: innerWidth, inner_height: innerHeight, screen_width: screen.width,
      document_width: document.documentElement.scrollWidth, overflowing,
    };
  }, expectedWidth);
  evidence.viewport_samples.push({ stage, ...actual });
  check(`${stage}保持移动端页面宽度`, Math.abs(actual.inner_width - expectedWidth) <= 1
      && actual.document_width <= expectedWidth + 1,
    JSON.stringify(actual));
}
const focused = async (locator) => {
  try { return await locator.evaluate((element) => element === document.activeElement); }
  catch { return false; }
};
async function tabTo(locator, { max = 400, back = false, label = "" } = {}) {
  for (let count = 0; count <= max; count++) {
    if (await focused(locator)) {
      evidence.focus_log.push({ target: label, tabs: count, direction: back ? "shift-tab" : "tab", active: await activeInfo() });
      return count;
    }
    await page.keyboard.press(back ? "Shift+Tab" : "Tab");
  }
  throw new Error(`键盘焦点未到达 ${label || "目标元素"}`);
}
async function recordFocus(name, locator) {
  const info = await activeInfo();
  check(name, await focused(locator), JSON.stringify(info));
}
async function waitSendEnabled() {
  await page.waitForFunction(() => {
    const button = [...document.querySelectorAll("button")].find((item) => item.textContent.trim() === "发送");
    return !!button && !button.disabled;
  });
}
async function waitAskIdle() {
  await page.waitForFunction(() => {
    const input = document.querySelector('[aria-label="问诊内容"]');
    const button = [...document.querySelectorAll("button")].find((item) => item.textContent.trim() === "发送");
    return !!input && !!button && (button.disabled === (input.value.trim() === "" || input.disabled));
  });
}
async function sessionState(sid) {
  const responses = await page.evaluate(async (path) => {
    const identity = JSON.parse(sessionStorage.getItem("clinic.identity"));
    const headers = { Authorization: `Bearer ${identity.token}` };
    const read = async (url) => {
      const response = await fetch(url, { headers });
      const text = await response.text();
      let body = null;
      try { body = text ? JSON.parse(text) : null; } catch { body = text; }
      return { status: response.status, body };
    };
    return Promise.all([read(path), read(`${path}/score`), read(`${path}/feedback`)]);
  }, `/api/sessions/${sid}`);
  return { state: responses[0], score: responses[1], feedback: responses[2] };
}

try {
  await page.goto(BASE + "/");
  await page.getByRole("heading", { name: "登录" }).waitFor();
  evidence.zoom.runtime = await page.evaluate(() => ({ dpr: devicePixelRatio, innerWidth, innerHeight, visualViewportScale: visualViewport?.scale || null }));
  const username = page.getByLabel("账号", { exact: true });
  const password = page.getByLabel("密码", { exact: true });
  const loginButton = page.getByRole("button", { name: "登录", exact: true });
  check("学生登录页加载", await page.getByText("教学模拟环境，非真实患者", { exact: false }).first().isVisible());
  await checkMobileViewport("登录页");
  await tabTo(username, { max: 10, label: "账号" });
  await recordFocus("登录页初始焦点在账号输入框", username);
  await page.keyboard.insertText(STUDENT);
  await page.keyboard.press("Tab");
  await recordFocus("Tab 从账号进入密码框", password);
  await page.keyboard.insertText("WrongPassword-123");
  await page.keyboard.press("Tab");
  const reveal = page.getByRole("button", {name:"显示密码"});
  await recordFocus("Tab 从密码进入密码显隐按钮", reveal);
  await page.keyboard.press("Space");
  await page.getByRole("button", {name:"隐藏密码"}).waitFor();
  await page.keyboard.press("Space");
  await page.keyboard.press("Tab");
  await recordFocus("Tab 从显隐按钮进入登录按钮", loginButton);
  await page.keyboard.press("Enter");
  const loginError = page.getByText("账号或密码不正确", { exact: false });
  await loginError.waitFor();
  check("错误密码显示可见错误提示", await loginError.isVisible(), (await loginError.innerText()).trim());
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Shift+Tab");
  await recordFocus("错误提示后 Shift+Tab 回到密码框", password);
  await page.keyboard.press("Control+a");
  await page.keyboard.insertText(TEMP_PW);
  await page.keyboard.press("Enter");
  await page.getByRole("heading", { name: "设置新密码" }).waitFor();
  const current = page.getByLabel("当前密码", { exact: true });
  const next = page.getByLabel("新密码", { exact: true });
  const again = page.getByLabel("确认新密码", { exact: true });
  const changeButton = page.getByRole("button", { name: "修改密码", exact: true });
  await tabTo(current, { max: 40, label: "当前密码" });
  await page.keyboard.insertText(TEMP_PW);
  await page.keyboard.press("Tab");
  await page.keyboard.insertText(NEW_PW);
  await page.keyboard.press("Tab");
  await page.keyboard.insertText(NEW_PW);
  await page.keyboard.press("Tab");
  await recordFocus("强制改密页键盘到达修改密码按钮", changeButton);
  await page.keyboard.press("Enter");
  await page.getByRole("heading", { name: "我的任务" }).waitFor();
  await settle();
  await checkMobileViewport("任务列表");
  await page.screenshot({ path: `${OUT}/01-student-tasks.png`, fullPage: true });
  check("登录、强制改密并进入我的任务", true);

  const startButton = page.getByRole("button", { name: "开始", exact: true });
  const tabsToStart = await tabTo(startButton, { max: 80, label: "开始" });
  check("任务列表可用键盘到达开始按钮", tabsToStart >= 1, `Tab 次数 ${tabsToStart}`);
  await page.keyboard.press("Enter");
  await page.getByLabel("问诊内容").waitFor();
  await settle();
  const sessionId = new URL(page.url()).hash.split("/").pop();
  const monitorText = await page.locator(".facts").innerText();
  const version = monitorText.match(/病例\s+\S+\s+v(\d+)/)?.[1];
  const training = monitorText.match(/训练号\s+(\S+)/)?.[1];
  check("开始训练后显示病例版本与训练号", !!version && !!training, `${monitorText.replace(/\n/g, " ")}`);
  await checkMobileViewport("训练页");
  Object.assign(evidence.session, { case_version: Number(version), session_id: sessionId, training_number: training });
  const askInput = page.getByLabel("问诊内容", { exact: true });
  const sendButton = page.getByRole("button", { name: "发送", exact: true });
  await tabTo(askInput, { max: 120, label: "问诊内容" });
  await recordFocus("训练页键盘可到达问诊输入框", askInput);

  await page.keyboard.insertText("跨标签草稿检查");
  const reasoningTab = page.getByRole("tab", { name: "病历与诊断" });
  await tabTo(reasoningTab, { max: 80, back: true, label: "病历与诊断" });
  await page.keyboard.press("Enter");
  await page.getByLabel("病历记录", { exact: true }).waitFor();
  const intakeTab = page.getByRole("tab", { name: "问诊与检查" });
  await tabTo(intakeTab, { max: 80, back: true, label: "问诊与检查" });
  await page.keyboard.press("Enter");
  await askInput.waitFor();
  check("切换标签后问诊草稿保留", (await askInput.inputValue()) === "跨标签草稿检查", await askInput.inputValue());
  await askInput.fill("");
  await tabTo(askInput, { max: 40, label: "问诊内容" });

  await page.keyboard.insertText(questions[0]);
  await page.waitForFunction(q => document.querySelector('[aria-label="问诊内容"]')?.value === q, questions[0]);
  await waitSendEnabled();
  let aborted = false;
  await page.route(`**/api/sessions/${sessionId}/ask`, async (route) => {
    if (!aborted && route.request().method() === "POST") {
      aborted = true;
      await route.abort("failed");
      return;
    }
    await route.continue();
  });
  await page.keyboard.press("Enter");
  const draftWarning = page.locator(".msg-bar.warn");
  await draftWarning.waitFor();
  await waitSendEnabled();
  check("问诊失败显示错误提示", await draftWarning.isVisible(), (await draftWarning.innerText()).trim());
  check("问诊失败保留草稿", (await askInput.inputValue()) === questions[0], await askInput.inputValue());
  check("问诊失败尚未新增问答", (await page.locator(".turn.doctor").count()) === 0);
  await page.unroute(`**/api/sessions/${sessionId}/ask`);
  const postPath = `/api/sessions/${sessionId}/ask`;
  const detailPath = `/api/sessions/${sessionId}`;
  const retryPost = page.waitForResponse((response) => response.request().method() === "POST" && new URL(response.url()).pathname === postPath);
  const retryRefresh = page.waitForResponse((response) => response.request().method() === "GET" && new URL(response.url()).pathname === detailPath);
  await page.keyboard.press("Enter");
  await retryPost;
  await retryRefresh;
  await page.locator(".turn.patient .text").first().waitFor();
  await settle();
  check("键盘原样重试得到唯一回答", (await page.locator(".turn.doctor").count()) === 1 && (await page.locator(".turn.patient .text").count()) === 1);
  for (let index = 1; index < questions.length; index++) {
    await waitAskIdle();
    await tabTo(askInput, { max: 30, label: "问诊内容" });
    await page.keyboard.insertText(questions[index]);
    const questionPost = page.waitForResponse((response) => response.request().method() === "POST" && new URL(response.url()).pathname === postPath);
    const questionRefresh = page.waitForResponse((response) => response.request().method() === "GET" && new URL(response.url()).pathname === detailPath);
    await page.keyboard.press("Enter");
    await questionPost;
    await questionRefresh;
    await page.waitForFunction((count) => document.querySelectorAll(".turn.patient .text").length >= count, index + 1);
  }
  const answers = await page.locator(".turn.patient .text").allInnerTexts();
  const fallbacks = answers.filter((answer) => answer.includes("换一种方式询问")).length;
  check("问诊全部得到回答", answers.length === questions.length && fallbacks === 0, `回答 ${answers.length}/${questions.length}，兜底 ${fallbacks}`);
  Object.assign(evidence.session, { questions, answers });

  const search = page.getByLabel("检索检查", { exact: true });
  await tabTo(search, { max: 80, label: "检索检查" });
  await recordFocus("键盘可到达检查检索框", search);
  const orderedExams = [];
  for (const exam of examNames) {
    await page.keyboard.press("Control+a");
    await page.keyboard.insertText(exam);
    const row = page.locator(".cat-row").filter({ has: page.locator(".cat-name", { hasText: new RegExp(`^${exam}$`) }) });
    await row.waitFor();
    const orderButton = row.getByRole("button", { name: "开单", exact: true });
    await tabTo(orderButton, { max: 80, label: `开单：${exam}` });
    await page.keyboard.press("Enter");
    await row.locator(".done").waitFor();
    orderedExams.push(exam);
    await tabTo(search, { max: 100, back: true, label: "检索检查" });
  }
  check("检查均由键盘开单", orderedExams.length === examNames.length, orderedExams.join("、"));
  const waitSelect = page.getByLabel("等待分钟", { exact: true });
  const waitButton = page.getByRole("button", { name: "推进时间", exact: true });
  let remaining = waitMinutes;
  const options = [1, 5, 10, 15, 30, 60, 120];
  for (const minutes of [60, 30, 15, 10, 5]) {
    if (remaining < minutes) continue;
    await tabTo(waitSelect, { max: 80, label: "等待分钟" });
    const index = options.indexOf(minutes);
    await page.keyboard.press("Home");
    for (let step = 0; step < index; step++) await page.keyboard.press("ArrowDown");
    check(`等待时长键盘选择 ${minutes} 分钟`, (await waitSelect.inputValue()) === String(minutes), await waitSelect.inputValue());
    await page.keyboard.press("Tab");
    await recordFocus("键盘到达推进时间按钮", waitButton);
    await page.keyboard.press("Enter");
    await settle();
    remaining -= minutes;
  }
  if (remaining !== 0) throw new Error(`等待时长不在可选范围：${waitMinutes}`);
  await page.locator(".order.ready:not([role=status]) :is(table, .result)").nth(examNames.length - 1).waitFor();
  check("检查结果回报可见", (await page.locator(".order.ready:not([role=status]) :is(table, .result)").count()) === examNames.length);

  const reasoning = page.getByRole("tab", { name: "病历与诊断" });
  await tabTo(reasoning, { max: 120, label: "病历与诊断" });
  await page.keyboard.press("Enter");
  const notes = page.getByLabel("病历记录", { exact: true });
  await notes.waitFor();
  await tabTo(notes, { max: 40, label: "病历记录" });
  const examResults = await page.locator(".order.ready:not([role=status]) :is(table, .result)").allInnerTexts();
  const noteText = [...questions.map((q, i) => `问：${q}\n答：${answers[i]}`), `检查：${examResults.join("；")}`, "初步诊断：社区获得性肺炎"].join("\n");
  await page.keyboard.insertText(noteText);
  await page.keyboard.press("Shift+Tab");
  const saveNotes = page.getByRole("button", { name: "保存", exact: true });
  await recordFocus("键盘从病历文本框回到保存按钮", saveNotes);
  await page.keyboard.press("Enter");
  await settle();

  const candidate = page.getByLabel("急性支气管炎", { exact: true });
  await tabTo(candidate, { max: 80, label: "鉴别诊断候选" });
  await page.keyboard.press("Space");
  const support = page.getByLabel("支持点", { exact: true }).first();
  await tabTo(support, { max: 20, label: "支持点" });
  await page.keyboard.insertText("咳黄绿色的痰");
  await page.keyboard.press("Tab");
  await page.keyboard.insertText("右下肺斑片状浸润影");
  const ddxSubmit = page.locator("section.panel", { has: page.locator(".panel-head h3", { hasText: "鉴别诊断" }) }).getByRole("button", { name: "提交", exact: true });
  await tabTo(ddxSubmit, { max: 40, back: true, label: "提交鉴别诊断" });
  await page.keyboard.press("Enter");
  await settle();

  const diagnosis = page.getByLabel("主要诊断", { exact: true });
  await tabTo(diagnosis, { max: 80, label: "主要诊断" });
  await page.keyboard.insertText("社区获得性肺炎");
  const diagnosisSubmit = page.locator("section.panel", { has: page.locator(".panel-head h3", { hasText: /^诊断$/ }) }).getByRole("button", { name: "提交", exact: true });
  await tabTo(diagnosisSubmit, { max: 20, back: true, label: "提交诊断" });
  await page.keyboard.press("Enter");
  await settle();

  const treatmentTab = page.getByRole("tab", { name: "处置与提交" });
  await tabTo(treatmentTab, { max: 120, label: "处置与提交" });
  await page.keyboard.press("Enter");
  await page.getByText("处置医嘱", { exact: true }).waitFor();
  const firstTreatment = page.locator('input[type="radio"][name="tx"]').first();
  await tabTo(firstTreatment, { max: 40, label: "处置选项" });
  const treatment = page.getByLabel("吸氧并监测血氧", { exact: true });
  for (let step = 0; step < 10 && !await treatment.isChecked(); step++) await page.keyboard.press("ArrowDown");
  check("键盘选择处置选项", await treatment.isChecked());
  const confirm = page.getByLabel("确认执行所选处置（执行后影响病情，不可撤销）", { exact: true });
  await tabTo(confirm, { max: 20, label: "确认执行" });
  await page.keyboard.press("Space");
  const execute = page.getByRole("button", { name: "执行", exact: true });
  await tabTo(execute, { max: 20, label: "执行" });
  await page.keyboard.press("Enter");
  await settle();
  const seal = page.getByRole("button", { name: "提交并评分", exact: true });
  await tabTo(seal, { max: 40, label: "提交并评分" });
  check("封存前键盘可到达提交并评分", true);
  await page.keyboard.press("Enter");
  await page.getByText("临床思维评分", { exact: true }).waitFor();
  await settle();
  check("键盘完成封存并进入评分", true);

  const generate = page.getByRole("button", { name: "生成反馈", exact: true });
  await tabTo(generate, { max: 120, label: "生成反馈" });
  check("评分页键盘可到达生成反馈", true);
  await page.keyboard.press("Enter");
  await page.locator("section.panel", { has: page.locator(".panel-head h3", { hasText: "分环节反馈" }) }).locator("tbody tr").first().waitFor();
  await settle();
  const feedbackRows = await page.locator("section.panel", { has: page.locator(".panel-head h3", { hasText: "分环节反馈" }) }).locator("tbody tr").count();
  check("读取五环节反馈", feedbackRows === 5, `反馈行 ${feedbackRows}`);
  await checkMobileViewport("反馈页");
  await page.screenshot({ path: `${OUT}/02-student-feedback.png`, fullPage: true });

  const server = await sessionState(sessionId);
  const stateBody = server.state.body?.state || {};
  evidence.server_responses = Object.fromEntries(Object.entries(server).map(([key, value]) => [key, value.status]));
  Object.assign(evidence.session, {
    session_id: stateBody.session_id || sessionId,
    sealed: stateBody.sealed,
    seal_seq: stateBody.seal_seq,
    case_id: stateBody.case_id,
    case_version: Number(version),
    score: { total_score: server.score.body?.total_score, max_score: server.score.body?.max_score, status: server.score.body?.status },
    feedback_source: server.feedback.body?.source,
    feedback_stages: (server.feedback.body?.items || []).map((item) => item.stage),
    event_actions: (stateBody.events || []).map((event) => ({ seq: event.seq, action: event.action })),
  });
  check("服务端封存、封存点、评分与反馈可定位",
    server.state.status === 200 && stateBody.sealed && stateBody.seal_seq > 0
      && server.score.status === 200 && server.score.body?.max_score > 0
      && server.feedback.status === 200 && server.feedback.body?.items?.length === 5,
    `训练 ${(stateBody.session_id || sessionId).slice(0, 8)}，封存点 ${stateBody.seal_seq}，评分 ${server.score.body?.total_score}/${server.score.body?.max_score}，HTTP ${JSON.stringify(evidence.server_responses)}`);
  for (const [path, title] of [["home","临床思维训练"], ["account","账号设置"]]) {
    await page.evaluate(route => { window.location.hash = "/" + route; }, path);
    await page.getByRole("heading", { name:title, exact:true }).waitFor();
    await settle();
    await checkMobileViewport(title);
    check(title + "无页面横向溢出", await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({path:OUT + "/student-" + path + ".png"});
  }
} catch (error) {
  evidence.checks.push({ name: "流程中断", ok: false, detail: String(error).split("\n")[0] });
  console.log("✗ 流程中断", String(error).split("\n")[0]);
  await page.screenshot({ path: `${OUT}/zz-failure.png`, fullPage: true }).catch(() => {});
  process.exitCode = 1;
} finally {
  evidence.checks.push({ name: "无未捕获前端脚本错误", ok: evidence.page_errors.length === 0, detail: evidence.page_errors.slice(0, 3).join(" | ") });
  evidence.passed = evidence.checks.every((row) => row.ok);
  writeFileSync(`${OUT}/run.json`, JSON.stringify(evidence, null, 2), "utf-8");
  await context.close();
  await browser.close();
}

console.log(`${evidence.passed ? "ALL CHECKS PASSED" : "FAILED"} -> ${OUT}/run.json`);
process.exit(evidence.passed ? 0 : 1);