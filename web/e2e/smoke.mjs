// End-to-end run of the real teaching workflow against a running API in local account mode.
// Teacher creates a class, imports a student, assigns a case; the student signs in with the issued
// password, sets a new one, completes the assignment; the teacher reviews progress and scores.
// Isolated default entry: python web/e2e/demo.py. Direct runs require an explicit target and credentials.
import { chromium } from "playwright-core";
import { randomBytes } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";

for (const key of ["BASE", "TEACHER", "TEACHER_PW", "CHROME", "OUT"]) {
  if (!process.env[key]) throw new Error(`Missing ${key}; use python web/e2e/demo.py for an isolated simulator run`);
}
if (!existsSync(process.env.CHROME)) throw new Error("CHROME must identify an installed browser");
const BASE = process.env.BASE;
const OUT = process.env.OUT || "shots";
const TEACHER = process.env.TEACHER || "teacher";
const STUDENT = process.env.E2E_STUDENT || `e2e${Date.now().toString().slice(-6)}`;
const NEW_PW = randomBytes(24).toString("base64url");
const RECORD = process.env.RECORD_DEMO === "1";
mkdirSync(OUT, { recursive: true });
const publicCase = process.env.DEMO_CASE || "CASE-001";
if (!/^CASE-00[1-5]$/.test(publicCase)) throw new Error("Unknown demo case");
const traceFile = new URL(`../../docs/evidence/comprehensive-review-20261127/SIM-0${publicCase.at(-1)}-trace.json`, import.meta.url);
const trace = JSON.parse(readFileSync(traceFile, "utf8"));
const scenario = publicCase === "CASE-001" ? null : trace.result.state;
const log = [];
const sessionEvidence = {};
const errors = [];
const present = async (name, delay = 15000) => {
  await page.locator("#demo-caption").evaluate((element, text) => { element.textContent = text; },
    `本地规则模拟器 · 合成数据 · 未经医学审核　|　${name}`);
  await page.waitForTimeout(delay);
};
const step = async (name, ok = true, detail = "") => {
  log.push({ name, ok, detail });
  console.log(ok ? "✓" : "✗", name, detail);
  if (!ok) throw new Error(name);
  if (RECORD) await present(name);
};

const browser = await chromium.launch({ executablePath: process.env.CHROME, args: ["--no-sandbox"] });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "zh-CN",
  ...(RECORD ? { recordVideo: { dir: OUT, size: { width: 1440, height: 900 } } } : {}),
});
if (RECORD) await context.addInitScript(() => {
  document.addEventListener("DOMContentLoaded", () => {
    const style = document.createElement("style");
    style.textContent = ".msg-bar td:nth-child(3){font-size:0!important}.msg-bar td:nth-child(3)::after{content:'已隐藏初始密码';font-size:14px}#demo-caption{position:fixed;bottom:0;left:0;right:0;z-index:2147483647;padding:12px 20px;background:#10233d;color:white;font:18px sans-serif;pointer-events:none}body{padding-bottom:52px}";
    document.head.append(style);
    const caption = document.createElement("div");
    caption.id = "demo-caption";
    caption.textContent = "本地规则模拟器 · 合成数据 · 未经医学审核　|　教学模拟环境，非真实患者，不用于真实诊疗";
    document.body.append(caption);
  });
});
const page = await context.newPage();
// Optional endpoints (no feedback / no adjudication yet) answer 404 by design.
page.on("console", (m) => { if (m.type() === "error" && !/status of 404/.test(m.text())) errors.push(m.text()); });
page.on("pageerror", (e) => errors.push(String(e)));
page.on("dialog", (d) => d.accept());
const shot = (name, full = false) => page.screenshot({ path: `${OUT}/${name}.png`, fullPage: full });
const panel = (title) => page.locator("section.panel", { has: page.locator(".panel-head h3", { hasText: title }) });
const settle = () => page.waitForTimeout(350);

async function login(user, password) {
  await page.goto(BASE + "/#/");
  await page.getByLabel("账号").fill(user);
  await page.getByLabel("密码", { exact: true }).fill(password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
}
async function logout() {
  await page.getByRole("button", { name: "退出" }).click();
  await page.getByRole("heading", { name: "登录" }).waitFor();
}

try {
  await page.goto(BASE + "/");
  await page.getByRole("heading", { name: "登录" }).waitFor();
  await shot("01-login");
  await step("登录页与合规提示", await page.getByText("教学模拟环境，非真实患者", { exact: false }).first().isVisible());

  // ---- Teacher: class, roster, assignment
  await login(TEACHER, process.env.TEACHER_PW);
  await page.getByRole("heading", { name: "班级与任务" }).waitFor();
  await page.getByLabel("班级名称").fill("临床医学2024级1班（演示）");
  await page.getByRole("button", { name: "新建班级" }).click();
  await page.getByRole("button", { name: "学生名单" }).waitFor();
  await page.getByRole("button", { name: "学生名单" }).click();
  await page.getByLabel("学生名单").fill(`${STUDENT},张同学`);
  await page.getByRole("button", { name: "导入", exact: true }).click();
  const issuedRow = page.locator(".msg-bar tr", { hasText: STUDENT });
  await issuedRow.waitFor();
  const tempPassword = (await issuedRow.locator("td").nth(2).innerText()).trim();
  if (RECORD) {
    if (await issuedRow.locator("td").nth(2).evaluate((element) => getComputedStyle(element).fontSize) !== "0px") {
      throw new Error("Recording requires hidden temporary passwords");
    }
  }
  await step("教师建班并导入学生，获得一次性初始密码", tempPassword.length === 16);
  await page.getByRole("button", { name: "关闭" }).click();
  await issuedRow.waitFor({ state: "hidden" });
  await shot("02-teacher-roster");
  await page.getByRole("button", { name: "训练任务" }).click();
  const option = await page.locator("select option", { hasText: publicCase }).first().getAttribute("value");
  await panel("布置任务").getByLabel(/^病例/).selectOption(option);
  if (process.env.EXAM_DEMO === "1") await page.getByLabel("考核模式").selectOption("exam");
  await page.getByLabel("截止日期", { exact: true }).fill("2026-12-31");
  await page.getByRole("button", { name: "布置" }).click();
  await page.locator("th", { hasText: publicCase }).waitFor();
  await step("布置训练任务");
  await logout();

  // ---- Student: forced password change, assignment, full clinical loop
  await login(STUDENT, tempPassword);
  await page.getByRole("heading", { name: "设置新密码" }).waitFor();
  await shot("03-force-password");
  await page.getByLabel("当前密码").fill(tempPassword);
  await page.getByLabel(/^新密码/).fill(NEW_PW);
  await page.getByLabel("确认新密码").fill(NEW_PW);
  await page.getByRole("button", { name: "修改密码" }).click();
  await page.getByRole("heading", { name: "我的任务" }).waitFor();
  await shot("04-student-tasks");
  await step("首次登录强制改密后进入我的任务");
  await page.goto(BASE + "/#/home");
  await page.locator(".student-metrics").waitFor();
  await shot("04a-student-home");
  await step("学生训练首页展示真实任务与统计", await page.locator(".student-metrics .metric-card").count() === 4);
  await page.goto(BASE + "/#/tasks");
  await page.getByRole("heading", { name: "我的任务" }).waitFor();
  const [detail] = await Promise.all([
    page.waitForResponse(r => r.request().method() === "GET" && /\/api\/sessions\/[^/?]+$/.test(r.url()) && r.ok()),
    page.getByRole("button", { name: "开始" }).click(),
  ]);
  const opened = await detail.json();
  if (opened.case.public_id !== publicCase || opened.case.version !== trace.versions.case_version) throw new Error("病例版本与冻结轨迹不符");
  Object.assign(sessionEvidence, { public_id: publicCase, case_id: trace.versions.case_id, version: opened.case.version, session_id: opened.state.session_id });
  await page.getByLabel("问诊内容").waitFor();
  if (process.env.EXAM_DEMO === "1") {
    await page.getByText(/开训时已关闭问诊结构提示/).waitFor();
    await step("正式考核隐藏量表、问诊域与起始提示", opened.assessment.rubric_digest_withheld
      && !opened.assessment.rubric_digest.length && !opened.history_coverage.domains.length
      && !opened.history_coverage.hpi_elements.length && !await page.locator(".coverage").count()
      && !await page.getByText("从患者的主诉问起。", { exact: false }).count());
  }
  const questions = scenario ? scenario.events.filter(e => e.action === "ask").map(e => e.intent) : ["您好，我是今天接诊的医生，请问哪里不舒服？", "什么时候开始的？", "具体哪里疼？", "怎么个疼法？", "会跑到别的地方吗？",
    "有没有出汗？", "以前有什么病，有没有过敏？", "抽烟喝酒吗？", "家里人有类似的病吗？", "我是不是心梗？"];
  for (const q of questions) {
    await page.getByLabel("问诊内容").fill(q);
    await page.getByRole("button", { name: "发送" }).click();
    await page.locator(".turn.doctor", { hasText: q }).waitFor();
    await page.waitForFunction((n) => document.querySelectorAll(".turn.patient .text").length >= n, questions.indexOf(q) + 1);
  }
  const answers = await page.locator(".turn.patient .text").allInnerTexts();
  Object.assign(sessionEvidence, { questions });
  const fallbacks = answers.filter((a) => a.includes("换一种方式询问")).length;
  await step(`问诊 ${questions.length} 轮全部得到回答`, answers.length === questions.length && fallbacks === 0, `兜底 ${fallbacks}`);
  const catalogSize = await page.locator(".cat-row").count();
  await step("检查从全院目录选择，不预先给出答案", catalogSize >= 40, `目录 ${catalogSize} 项`);
  if (!RECORD && !scenario) {
    const field = page.getByLabel("问诊内容");
    await field.fill("症状什么时候开始？");
    await field.press("Shift+Enter");
    await field.pressSequentially("CT");
    await step("换行保留草稿，不提前发送", (await field.inputValue()).includes("\nCT") && await page.locator(".turn.doctor").count() === questions.length);
    await field.fill("");
    await page.getByLabel("检索检查").fill("腹部ct");
    await page.locator(".cat-name", { hasText: "腹部CT" }).first().waitFor();
    await page.getByLabel("检索检查").fill("不存在的检查");
    await page.getByRole("button", { name: "清除筛选" }).click();
    await step("检查名称忽略大小写，清除筛选后恢复完整目录", await page.locator(".cat-row").count() === catalogSize);
    await page.locator(".dialog-log").evaluate(el => { el.scrollTop = 0; });
    await page.getByRole("button", { name: "回到最新" }).waitFor();
  }
  // An unrelated, costly exam is ordered on purpose to exercise the stewardship deduction.
  const exams = scenario ? scenario.orders.map(o => opened.options.exams.find(e => e.exam_id === o.catalog_id).name) : ["心电图", "肌钙蛋白", "腹部CT"];
  for (const exam of exams) {
    await page.getByLabel("检索检查").fill(exam);
    const row = page.locator(".cat-row").filter({ has: page.locator(".cat-name", { hasText: new RegExp(`^${exam}$`) }) });
    await row.getByRole("button", { name: "开单" }).click();
    await row.locator(".done").waitFor();
  }
  await page.getByLabel("检索检查").fill("");
  if (!RECORD && !scenario) {
    const log = page.locator(".dialog-log");
    await step("开单不打断历史阅读", await log.evaluate(el => el.scrollTop < 5));
    await page.getByRole("button", { name: "回到最新" }).click();
    await step("回到最新显示最近的检查", await log.evaluate(el => el.scrollHeight - el.scrollTop - el.clientHeight <= 2));
    await log.scrollIntoViewIfNeeded();
    await settle();
    await shot("05a-conversation");
  }
  Object.assign(sessionEvidence, { exam_orders: opened.options.exams.filter(e => exams.includes(e.name)).map(e => ({ exam_id: e.exam_id, name: e.name })) });
  if (!scenario) await step("推进时间前每张医嘱已有即时报告",
    await page.locator(".order.ready table tbody").count() === exams.length);
  let remaining = scenario ? scenario.events.find(e => e.action === "wait").result.advanced_minutes : 60;
  for (const minutes of [60, 30, 15, 10, 5]) {
    if (remaining < minutes) continue;
    await page.getByLabel("等待分钟").selectOption(String(minutes));
    await Promise.all([page.waitForResponse(r => r.url().endsWith("/action") && r.ok()),
      page.getByRole("button", { name: "推进时间" }).click()]);
    remaining -= minutes;
  }
  if (remaining) throw new Error("演练等待时长不在可选范围");
  const reports = page.locator(".order.ready:not([role=status]) :is(table, .result)");
  await reports.nth(exams.length - 1).waitFor();
  await settle();
  await shot("05-training-intake");
  const results = await reports.allInnerTexts();
  if (RECORD) await panel(/^检查结果/).scrollIntoViewIfNeeded();
  if (scenario) {
    const saved = await page.request.get(detail.url(), { headers: await detail.request().allHeaders() });
    const { state } = await saved.json();
    for (const order of scenario.orders) {
      const row = page.locator(".order.ready:not([role=status])").filter({ has: page.getByText(order.exam_name, { exact: true }) });
      const actual = state.orders.find(o => o.catalog_id === order.catalog_id);
      const visible = await row.locator("table, .result").innerText();
      if (actual?.result !== order.result || !(actual.report_rows || [{value: order.result}]).every(r => visible.includes(r.value)))
        throw new Error(`检查回报与冻结轨迹不符：${order.exam_name}`);
    }
    await step("本病例的检查均已回报");
  } else {
    const ct = await page.getByRole("table", { name: "腹部CT模拟报告" }).innerText();
    await step("腹部CT显示模拟影像所见与印象", ct.includes("腹部实质脏器未见明显异常") && ct.includes("影像印象"));
  }

  await page.getByRole("tab", { name: "病历与诊断" }).click();
  await page.getByRole("button", { name: "插入模板" }).click();
  if (!RECORD) {
    const longNote = "离线待保存的病历。".repeat(400);
    await page.context().setOffline(true);
    await page.getByLabel("病历记录").fill(longNote);
    await page.waitForFunction(() => Object.values(sessionStorage).some(s=>s.includes("离线待保存的病历")));
    await page.context().setOffline(false);
    await page.reload();
    await page.getByRole("button", {name:"恢复病历与诊断草稿"}).click();
    await step("离线长病历刷新后明确恢复", await page.getByLabel("病历记录").inputValue() === longNote);
  }
  await page.getByLabel("病历记录").fill(scenario ? [...answers, ...results].join("\n") : "主诉：突发胸痛2小时。\n现病史：休息时突发胸骨后压榨样疼痛，向左肩及左上肢放射，伴大汗、恶心。\n既往史：高血压10年，糖尿病5年，吸烟20年。\n辅助检查：心电图II/III/aVF导联ST段抬高；肌钙蛋白升高。\n初步诊断：急性下壁ST段抬高型心肌梗死。");
  await panel("病历记录").getByRole("button", { name: "保存" }).click();
  await settle();
  if (scenario) {
    const candidate = scenario.submissions.differential.find(d => d.supporting_evidence.length && d.opposing_evidence.length);
    const label = opened.options.differentials.find(d => d.candidate_id === candidate.candidate_id).label;
    await page.getByLabel(label, { exact: true }).check();
    const card = page.locator(".ddx", { hasText: label });
    await card.getByLabel("支持点", { exact: true }).fill(candidate.supporting_evidence.join("；"));
    await card.getByLabel("不支持点", { exact: true }).fill(candidate.opposing_evidence.join("；"));
    for (const id of candidate.evidence_event_ids) {
      const event = scenario.events.find(e => e.event_id === id);
      if (event.action === "ask") {
        await card.getByLabel(`问：${event.intent}`).check();
      } else {
        const cited = [...candidate.supporting_evidence, ...candidate.opposing_evidence];
        const exam = event.result.exam_results.find(result => cited.some(text => result.result.includes(text)));
        if (!exam) throw new Error("冻结的鉴别依据无法定位到检查回报");
        await card.getByLabel(new RegExp(`回报：.*${exam.name}`)).check();
      }
    }
  } else {
    await page.getByLabel("主动脉夹层").check();
    const card = page.locator(".ddx", { hasText: "主动脉夹层" });
    await card.getByLabel("支持点", { exact: true }).fill("休息时突然发作");
    await card.getByLabel("不支持点", { exact: true }).fill("后背没有撕裂一样的疼");
    await step("鉴别依据显示即时回报的检查名称", await card.getByLabel(/开单并回报：心电图/).isVisible());
    await card.getByLabel(/#2 问/).check();
    await card.getByLabel(/#5 问/).check();
  }
  await panel("鉴别诊断").getByRole("button", { name: "提交" }).click();
  await settle();
  await page.getByLabel("主要诊断").fill(scenario ? scenario.submissions.diagnosis : "急性ST段抬高型心肌梗死");
  await panel(/^诊断$/).getByRole("button", { name: "提交" }).click();
  await settle();
  await shot("06-training-reasoning");
  if (RECORD) await panel("病历记录").scrollIntoViewIfNeeded();
  await step("病历、鉴别与诊断提交", (await page.locator(".panel-head .faint", { hasText: /未保存|未提交/ }).count()) === 0);

  await page.getByRole("tab", { name: "处置与提交" }).click();
  await page.getByLabel(scenario ? scenario.submissions.treatment.treatment_name : /再灌注/).first().check();
  await page.getByLabel(/确认执行所选处置/).check();
  await page.getByRole("button", { name: "执行", exact: true }).click();
  await settle();
  await shot("07-training-treatment");
  await page.getByRole("button", { name: "提交并评分" }).click();
  await panel("临床思维评分").waitFor();
  const [feedbackResponse] = await Promise.all([
    page.waitForResponse(r => r.url() === `${detail.url()}/feedback` && r.request().method() === "POST" && r.ok()),
    page.getByRole("button", { name: "生成反馈" }).click(),
  ]);
  const feedback = await feedbackResponse.json();
  const snapshot = await page.request.get(detail.url(), { headers: await detail.request().allHeaders() });
  const { state } = await snapshot.json();
  const scoreResponse = await page.request.get(`${detail.url()}/score`, { headers: await detail.request().allHeaders() });
  const score = await scoreResponse.json();
  const stages = new Set(feedback.items.map(item => item.stage));
  const expectedStages = ["病史采集", "检查选择", "鉴别诊断", "诊断", "治疗"];
  if (state.session_id !== sessionEvidence.session_id || !state.sealed || !state.case_notes || !expectedStages.every(s => stages.has(s)) || stages.size !== 5 || feedback.source !== "local_rules") throw new Error("同次封存训练或五环节反馈不完整");
  Object.assign(sessionEvidence, { seal_seq: state.seal_seq,
    score: { status: score.status, total_score: score.total_score, max_score: score.max_score,
      items: score.items.map(i => ({ item_id: i.item_id, stage: i.stage, score: i.score, max_score: i.max_score, reason: i.reason })) },
    feedback_source: feedback.source,
    feedback_stages: [...stages],
    feedback_items: feedback.items.map(i => ({ stage: i.stage, comment: i.comment, improvement: i.improvement || "", basis_ids: i.basis_ids })),
    events: state.events.map(e => ({ seq: e.seq, action: e.action, intent: e.intent || null,
      exam_results: (e.result.exam_results || []).map(x => ({ name: x.name, result: x.result })),
      diagnosis: e.result.diagnosis || null, treatment: e.result.treatment || null,
      clinical_updates: e.result.clinical_updates || [] })) });
  await page.locator("td", { hasText: "病史采集" }).first().waitFor();
  await settle();
  await shot("08-review", true);
  if (RECORD) await panel("临床思维评分").scrollIntoViewIfNeeded();
  if (scenario) await step("同次封存训练的评分与五环节反馈可见", await panel("分环节反馈").locator("tbody tr").count() === 5);
  else await step("提交后评分、扣分说明与反馈；多余检查被指出", await page.locator("td", { hasText: "开立了与本病例无关的检查" }).first().isVisible());
  if (RECORD) {
    for (const title of ["扣分点与改进建议", "分环节反馈", "操作回放"]) {
      await panel(title).scrollIntoViewIfNeeded();
      await present(title, 8000);
    }
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(BASE + "/#/tasks");
  await settle();
  await shot("09-tasks-390", true);
  if (!RECORD && !scenario) {
    await page.getByRole("button", { name: "查看已完成任务" }).click();
    const fits = () => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
      [...document.querySelectorAll(".compact-list")].every(table => table.parentElement.scrollWidth <= table.parentElement.clientWidth + 1));
    await settle();
    await shot("09b-completed-390");
    await step("手机已完成任务可直接复盘", await fits());
    await page.getByRole("button", { name: "查看复盘" }).click();
    const appeal = page.getByRole("button", { name: "提异议" }).first();
    // The task list also has compact rows. Measure the review only after navigation.
    await appeal.waitFor({ state: "visible" });
    const lossScore = page.locator(".compact-list .list-state").first();
    await lossScore.waitFor({ state: "visible" });
    const layout = await lossScore.evaluate(async cell => {
      await document.fonts.ready;
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const heading = cell.parentElement.querySelector(".list-heading").getBoundingClientRect();
      const score = cell.getBoundingClientRect();
      return { width: heading.width, titleEnd: heading.right, scoreStart: score.left,
        scoreEnd: score.right, viewport: innerWidth };
    });
    await step("窄屏失分项标题与分数分列显示",
      layout.width > 0 && layout.scoreStart >= layout.titleEnd && layout.scoreEnd <= layout.viewport,
      JSON.stringify(layout));
    await appeal.click();
    const field = page.getByRole("textbox", { name: "异议说明（教师复核时可见）" });
    await step("异议就地展开，焦点进入说明框", await fits() && await field.evaluate(el => el === document.activeElement));
    await page.locator(".appeal-form").scrollIntoViewIfNeeded();
    await shot("09c-appeal-390");
    await page.locator(".appeal-form").getByRole("button", { name: "取消" }).click();
    await settle();
    await step("取消后焦点返回原失分项", await appeal.evaluate(el => el === document.activeElement));
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await logout();

  // ---- Teacher: progress, statistics, score review, case management
  await login(TEACHER, process.env.TEACHER_PW);
  await page.getByRole("heading", { name: "班级与任务" }).waitFor();
  await page.goto(BASE + "/#/teacher/todo");
  // This isolated class has one training, no appeal and local rules feedback.
  const expectedReview = score.status === "needs_review";
  const pendingRows = page.locator(".todo-table tbody tr");
  if (expectedReview) await pendingRows.filter({ hasText: publicCase }).first().waitFor();
  else await page.getByText("当前没有需要处理的事项。", { exact: true }).waitFor();
  await settle();
  await shot("09a-teacher-todo");
  if (!RECORD && expectedReview) {
    await page.setViewportSize({ width: 320, height: 720 });
    await page.getByLabel("搜索待办").fill("没有此学生");
    await page.getByRole("button", { name: "清除搜索" }).click();
    await page.getByLabel("搜索待办").fill(publicCase.toLowerCase());
    await pendingRows.first().waitFor();
    await step("窄屏按病例搜索后复核入口无需横向滚动", await pendingRows.first().getByRole("button").evaluate(el => el.getBoundingClientRect().right <= innerWidth));
    await shot("09d-todo-320", true);
    await page.setViewportSize({ width: 1440, height: 900 });
  }
  const counts = await page.locator(".todo-metrics .metric-card strong").allTextContents();
  await step("教师待办中心汇总真实复核事项", counts.join(",") === (expectedReview ? "1,0,1,0" : "0,0,0,0")
    && await pendingRows.count() === Number(expectedReview));
  await page.goto(BASE + "/#/teacher/classes");
  await page.getByRole("heading", { name: "班级与任务" }).waitFor();
  await page.getByRole("button", { name: "管理" }).first().click();
  await page.locator("td .status", { hasText: expectedReview ? "待复核" : "%" }).first().waitFor();
  await shot("10-teacher-class-progress");
  await step("班级完成情况显示学生成绩");
  const policyTab = page.getByRole("button", { name: "成绩快照", exact: true });
  await policyTab.click();
  await page.getByLabel("轮转科室与周期").fill("内科 2 周");
  await page.getByLabel("带教教师").fill("合成带教");
  await page.locator("label", {hasText:"允许补考次数"}).locator("..").locator("select").nth(1).selectOption({index:1});
  await page.getByRole("button", { name: "保存模拟方案" }).click();
  await page.getByText("方案已保存到本机").waitFor();
  await page.getByText(expectedReview ? /待教师复核，暂不取分/ : /→.*%/).first().waitFor();
  await step(expectedReview ? "暂计分不进入成绩预演" : "班级取值预演读取封存成绩");
  await page.getByRole("button", { name: "本班学情" }).click();
  await page.getByRole("heading", { name: "学情统计" }).waitFor();
  await settle();
  await shot("11-teacher-statistics", true);
  await page.getByRole("button", { name: "评分复核" }).first().click();
  await page.locator(".decision-form").first().waitFor();
  if (!RECORD) {
    const coach = page.locator(".coach");
    if (await coach.count()) {
      await coach.locator("summary").click();
      const target = coach.getByRole("button").first();
      await target.click();
      await step("重点复核直达原评分项", await target.getAttribute("aria-pressed") === "true");
      await coach.locator("summary").click();
    }
    await page.getByText("处置路径复核", { exact: true }).waitFor();
    await page.getByRole("link", { name: /^查看依据：/ }).waitFor();
    const action = page.getByRole("button", { name: /^#[0-9]+ · [0-9]+ 分 · / }).last();
    const seq = (await action.innerText()).split(" · ")[0];
    await action.click();
    await step("处置路径复核可定位至封存事件", (await page.locator(".event-row.ev-located").innerText()).startsWith(seq + "　"));
  }
  if (process.env.EXAM_DEMO === "1") {
    const conditions = page.locator("details.fold").filter({ hasText: "考核条件与实际模型配置" });
    await conditions.locator("summary").click();
    const conditionText = await conditions.innerText();
    await step("教师可回看禁提示条件与问诊回执", conditionText.includes('"hint_policy": "denied"') && conditionText.includes('"patient"'));
  }
  await shot("12-teacher-score-review");
  if (RECORD) await page.locator(".decision-form").first().scrollIntoViewIfNeeded();
  const proposed = await page.locator(".summary-score strong.teal").innerText();
  await step("从学情进入评分复核；初始裁定合计与原分一致", Number.parseFloat(proposed) === score.total_score);
  if (RECORD) {
    await page.getByRole("button", { name: /定位证据/ }).first().click();
    await present("教师定位评分依据，查看封存前事件；不改写原分", 8000);
  }
  const ownerId = await page.getByLabel("学生账号编号").inputValue();
  await page.getByLabel("整体裁定原因（仅教师可见）").fill("已逐项核对原规则评分、学生提交和封存前事件，保存教学复核记录。");
  await page.getByRole("checkbox", { name: /我已逐项核对/ }).check();
  await page.getByRole("button", { name: "保存评分裁定" }).click();
  await page.getByText(/已保存评分裁定第 1 版/).waitFor();
  await page.locator(".summary-score strong.teal").waitFor();
  await step("教师评分裁定独立保存且保留原分", await page.locator(".summary-score strong.teal").count() === 1);
  await page.goto(BASE + `/#/teacher/feedback?owner=${encodeURIComponent(ownerId)}&session=${encodeURIComponent(sessionEvidence.session_id)}`);
  await page.getByLabel("复核原因与修改说明（仅教师可见）").fill("已核对五环节反馈、事件引用与教学依据，发布本次教师复核版本。");
  await page.getByRole("button", { name: "保存反馈复核版本" }).click();
  await page.getByText(/已保存反馈复核第 1 版/).waitFor();
  await shot("12b-teacher-feedback");
  await step("教师反馈复核独立保存并发布");
  if (!RECORD) {
    await page.goto(BASE + "/#/teacher/classes");
    await page.getByRole("button", { name: "管理" }).first().click();
    await page.locator("td .status", {hasText:"%"}).first().waitFor();
    await policyTab.click();
    await page.getByText(/→.*%/).first().waitFor();
    await step("裁定后班级取值预演恢复");
  }
  await page.goto(BASE + "/#/teacher/cases");
  await page.getByRole("button").filter({ has: page.getByText(`${publicCase} v${opened.case.version}`, { exact: true }) }).click();
  await page.getByText("症状与体征").first().waitFor();
  await page.locator(".release-shelf").getByText(/可练习 [1-9]\d* 例/).waitFor();
  await shot("13-teacher-cases");
  await step("病例管理可打开病例");
  if (!RECORD) {
    const readiness = page.locator(".release-readiness");
    await readiness.getByText(/已有教师草稿/).waitFor();
    await step("未发布时显示开放检查和继续处理入口", await readiness.getByRole("button", {name:"重新核对"}).isEnabled());
  }
  if (!RECORD) {
    await page.locator(".coach summary").click();
    const outline = page.getByLabel("教师备课提纲（随草稿更新）");
    await step("备课提纲覆盖目标与讲评", /教学目标：.+/s.test(await outline.inputValue()) && (await outline.inputValue()).includes("讲评："));
    await page.getByLabel("主诉", {exact:true}).fill("新的模拟主诉");
    await step("备课助手随主诉同步更新", (await outline.inputValue()).includes("新的模拟主诉"));
  }
  await logout();
  await login(STUDENT, NEW_PW);
  await page.getByRole("heading",{name:"我的任务"}).waitFor();
  if (!RECORD && process.env.EXAM_DEMO !== "1") {
    await page.getByRole("button", {name:"查看已完成任务"}).click();
    const completed = page.locator("tbody tr").filter({hasText:publicCase});
    await completed.getByText(/%/).first().waitFor();
    await step("裁定后任务显示有效成绩且不再待复核", !(await completed.innerText()).includes("待教师复核"));
    await page.goto(BASE + "/#/home");
    await page.getByText(/其中 1 次采用最新教师裁定/).waitFor();
    await step("学生趋势读取最新裁定", await panel("练习能力趋势").locator("tbody tr").count() === 5);
  }
  await page.getByRole("link",{name:"训练记录"}).first().click();
  await page.locator("tr",{hasText:"教师已发布"}).getByRole("button",{name:"复盘"}).click();
  await page.getByText("教师已发布反馈",{exact:true}).first().waitFor();
  await step("学生从任务经训练记录和复盘两步读回发布反馈",
    page.url().endsWith("/training/" + sessionEvidence.session_id) &&
    await panel("分环节反馈").locator("tbody tr").count() === 5);
} catch (e) {
  process.exitCode = 1;
  log.push({ name: "流程中断", ok: false, detail: String(e).split("\n")[0] });
  console.log("✗ 流程中断", String(e).split("\n")[0]);
  await shot("zz-failure", true).catch(() => {});
} finally {
  log.push({ name: "无前端脚本错误", ok: errors.length === 0, detail: errors.slice(0, 3).join(" | ") });
  if (errors.length) process.exitCode = 1;
  console.log(errors.length ? "✗" : "✓", "无前端脚本错误", errors.slice(0, 3).join(" | "));
  writeFileSync(`${OUT}/run.json`, JSON.stringify({ base: BASE, session: sessionEvidence, steps: log, console_errors: errors }, null, 2));
  await context.close();
  if (RECORD) {
    await page.video().saveAs(`${OUT}/demo-simulator.webm`);
    await page.video().delete();
  }
  await browser.close();
}
