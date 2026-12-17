// Browser probe for the teacher observability + de-identified export panels.
// Starts web/e2e/teacher_panel_stack.py (local accounts, simulator mode, temporary data, one
// training + one trusted turn) and verifies: has data, no data, endpoint failure + retry recovery,
// and export preview + download. --live-ocr and --live-teacher call real providers.
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { existsSync, mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const ROOT = process.env.PROJECT_ROOT || path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const liveTeacher = process.argv.includes("--live-teacher");
const liveOcr = liveTeacher || process.argv.includes("--live-ocr");
let receipts = [];
const OUT = process.env.OUT || mkdtempSync(path.join(tmpdir(), "teacher-panel-"));
const PYTHON = process.env.PYTHON || path.join(ROOT, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const CHROME = process.env.CHROME || [
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  path.join(process.env.LOCALAPPDATA || "", "Google/Chrome/Application/chrome.exe"),
].find(existsSync);
if (process.env.OUT) mkdirSync(OUT);

function startStack() {
  return new Promise((resolve, reject) => {
    const flags = liveTeacher ? ["--live-teacher"] : liveOcr ? ["--live-ocr"] : [];
    const child = spawn(PYTHON, [path.join(ROOT, "web", "e2e", "teacher_panel_stack.py"), ...flags], {
      cwd: ROOT, env: { ...process.env, PYTHONUNBUFFERED: "1" }, stdio: ["pipe", "pipe", "pipe"],
    });
    let output = "";
    let ready = false;
    const timer = setTimeout(() => { child.kill(); reject(new Error("stack not ready")); }, 90000);
    child.on("error", (error) => { clearTimeout(timer); reject(error); });
    child.stdout.on("data", (chunk) => {
      output += chunk.toString();
      const match = output.match(/READY (\S+) (\S+) (.+)\r?\n/);
      if (match && !ready) { ready = true; clearTimeout(timer); resolve({ child, base: match[1], teacherPw: match[2], data: match[3].trim() }); }
    });
    child.stderr.on("data", (chunk) => { output += chunk.toString(); });
    child.on("exit", (code) => { if (!ready) { clearTimeout(timer); reject(new Error(`stack exited ${code}`)); } });
  });
}

let liveRequests = 0;
let stack = null;
let browser = null;
let page = null;
const checks = [];
const ok = (name, cond, detail = "") => { checks.push({ name, ok: !!cond, detail }); console.log(cond ? "✓" : "✗", name, detail); };
const heading = (title) => page.locator("section.panel", { has: page.locator(".panel-head h3", { hasText: title }) });

async function login(user, password) {
  await page.goto(stack.base + "/#/");
  await page.evaluate(() => sessionStorage.removeItem("clinic.identity"));
  await page.reload();
  await page.getByLabel("账号").fill(user);
  await page.getByLabel("密码", { exact: true }).fill(password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await page.getByText("学情统计", { exact: true }).first().waitFor({ timeout: 20000 });
  await page.goto(stack.base + "/#/teacher/dashboard");
}

try {
  stack = await startStack();
  delete process.env.PHASE2_API_KEY;
  browser = await chromium.launch({ executablePath: CHROME, args: ["--no-sandbox"] });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "zh-CN", acceptDownloads: true });
  page = await context.newPage();
  const pageErrors = [];
  page.on("pageerror", (e) => pageErrors.push(String(e)));

  // ---- has data + refresh + export preview/download
  await login("tpanel_teacher", stack.teacherPw);
  await page.goto(stack.base + "/#/teacher/overview");
  await page.locator(".brief-stats").waitFor();
  await page.locator(".prep-row").first().waitFor();
  ok("总览按教师实际训练显示高频病例", await page.getByText("高频训练病例", {exact:true}).isVisible());
  for (const route of ["scores","feedback"]) {
    await page.goto(stack.base + "/#/teacher/" + route);
    const ready = page.locator(".ready-list button").filter({hasText:"面板学生"}).first();
    await ready.click();
    await page.locator(".lookup-loaded").waitFor({state:"attached",timeout:10000});
    ok(route + " 从列表载入已封存记录，无需复制编号", true);
  }
  await page.goto(stack.base + "/#/teacher/dashboard");
  if (!liveTeacher && !liveOcr) {
    const fixture = async route => {
      const response = await route.fetch();
      const data = await response.json();
      data.cases[0].frequently_lost = [{item_id:"practice",stage:"检查选择",description:"核对检查依据",lost:2,attempts:3,loss_rate:2/3}];
      await route.fulfill({response,json:data});
    };
    await page.route("**/api/teacher/dashboard", fixture);
    await page.reload();
    await page.getByText(/核对检查依据.*2.*3.*失分/).first().waitFor();
    const download = page.waitForEvent("download");
    await page.getByRole("button",{name:/批量导出讲评要点/}).click();
    const items = JSON.parse(await readFile(await (await download).path(), "utf8"));
    ok("讲评草稿按失分次数导出，不带身份", items.some(i=>i.失分次数===2 && i.训练次数===3) && items.every(i=>Object.keys(i).length===5));
    await page.getByLabel("待办类别").selectOption("needs_review");
    await page.getByLabel("待办类别").selectOption("");
    await page.unroute("**/api/teacher/dashboard", fixture);
    await page.reload();
  }
  if (liveOcr) {
    const { verifyLiveOcr } = await import("./verify-live-ocr.mjs");
    const count = r => { if (r.url().endsWith("/ocr/draft")) liveRequests++; };
    page.on("request", count);
    await verifyLiveOcr(page, stack, ok, liveTeacher);
    page.off("request", count);
  }
  await context.route("**/api/teacher/feedback/ocr/draft", route =>
    route.fulfill({ json: { available: true, draft_text: "心率 78 次/分\n血钾：" } }));
  await context.route("**/api/teacher/feedback/probe?*", route =>
    route.fulfill({ json: {
      owner_id: "probe", session_id: "probe", current_revision: 0,
      case: { public_id: "CASE-001", title: "合成教学", version: 3 },
      original: { items: [], source: "local_rules" }, effective: { items: [] },
      feedback: { items: [] }, items: [], reviews: [], teaching_basis: [],
      score_snapshot: { total_score: 0, max_score: 5, items: [] },
      events: [], submissions: {}, evidence_conflicts: [], original_evidence_conflicts: []
    } }));
  await page.goto(stack.base + "/#/teacher/feedback?owner=probe&session=probe");
  const upload = page.locator('input[type="file"]');
  await upload.waitFor({ state: "attached", timeout: 5000 });
  const sample = await page.evaluate(() => {
    const cv = document.createElement("canvas");
    cv.getContext("2d").fillText("HR 75", 10, 20);
    return cv.toDataURL().split(",")[1];
  });
  await upload.setInputFiles({ name: "test.png", mimeType: "image/png", buffer: Buffer.from(sample, "base64") });
  const edit = page.getByLabel("教师校对稿");
  await edit.waitFor({ timeout: 5000 });
  const reason = page.getByLabel(/复核原因与修改说明/);
  const apply = page.getByRole("button", { name: "确认校对并加入教师复核说明" });
  ok("原图已加载", await page.getByAltText("检查单原图").evaluate(img => img.naturalWidth > 0));
  await reason.fill("已有说明");
  await edit.fill("长".repeat(1000));
  ok("超长校对不能追加", await apply.isDisabled());
  await edit.fill("心率 75 次/分\n血钾：");
  ok("确认前未写入", await reason.inputValue() === "已有说明");
  const archive = page.getByRole("button", {name:"确认后下载原图、原始识别与校对稿"});
  ok("未确认不能导出校对记录", await archive.isDisabled());
  await apply.click();
  const [ocrDownload] = await Promise.all([page.waitForEvent("download"), archive.click()]);
  const ocrCopy = JSON.parse(await readFile(await ocrDownload.path(), "utf8"));
  ok("校对记录分别保存原图、原文、确认稿", ocrCopy.original_data_url === await page.getByAltText("检查单原图").getAttribute("src") &&
    ocrCopy.raw_text === "心率 78 次/分\n血钾：" && ocrCopy.confirmed_text === "心率 75 次/分\n血钾：");
  ok("保留原文及空栏", await reason.inputValue() === "已有说明\n检查单（教师核对）：心率 75 次/分\n血钾：" &&
    await page.getByText(/心率 78 次/).count() > 0);
  await context.unroute("**/api/teacher/feedback/probe?*");
  await context.unroute("**/api/teacher/feedback/ocr/draft");
  await page.goto(stack.base + "/#/teacher/dashboard");
  const obs = heading("模型调用观测");
  await obs.locator(".panel-head h3", { hasText: "模型调用观测" }).waitFor({ timeout: 15000 });
  await obs.locator(".faint", { hasText: "记录回合数" }).waitFor({ timeout: 15000 });
  ok("有数据：观测面板显示记录回合数", true);
  const reviewed = heading("训练明细").getByRole("row").filter({ hasText: "面板学生" });
  await reviewed.getByText("已裁定", {exact:true}).waitFor();
  const cells = await reviewed.getByRole("cell").allInnerTexts();
  ok("分列封存原分和零分裁定", /^1\/5\s+20%$/.test(cells[6])
    && /^0\/5\s+第 1 版$/.test(cells[7]), JSON.stringify(cells.slice(6, 8)));
  const pendingOnly = page.getByRole("checkbox", {name:"只看待复核"});
  await pendingOnly.check();
  ok("只看待复核时排除已裁定训练", await reviewed.count() === 0);
  await pendingOnly.uncheck();

  const refreshed = page.waitForResponse(r => r.url().endsWith("/api/teacher/observability") && r.status() === 200);
  await obs.getByRole("button", { name: "刷新", exact: true }).click();
  await refreshed;
  await obs.locator(".faint", { hasText: "记录回合数" }).waitFor({ timeout: 15000 });
  ok("刷新后观测面板仍显示数据", true);
  await obs.getByText(/已达预算上限/).waitFor();
  let releaseStats;
  let statsArrived;
  const heldStats = new Promise(resolve => { releaseStats = resolve; });
  const arrivedStats = new Promise(resolve => { statsArrived = resolve; });
  await context.route("**/api/teacher/observability?*", async route => {
    const response = await route.fetch();
    statsArrived();
    await heldStats;
    await route.fulfill({ response });
  });
  await page.getByLabel("观测病例筛选").fill("NO-SUCH-CASE");
  await arrivedStats;
  await obs.getByText("统计加载中…").waitFor();
  ok("切换观测范围等待期间隐藏旧统计及预算", await obs.getByText(/已达预算上限/).count() === 0
    && await obs.getByText("记录回合数", { exact: true }).count() === 0);
  releaseStats();
  await obs.getByText(/筛选范围内暂无/).waitFor();
  await obs.getByText(/已达预算上限/).waitFor();
  ok("病例筛选不消除自有班级预算告警", true);
  await context.unroute("**/api/teacher/observability?*");
  await page.getByLabel("观测病例筛选").fill("");
  await obs.getByText("记录回合数", { exact: true }).waitFor();
  await page.getByLabel("观测结束日期").fill("2020-01-01");
  await obs.getByText(/筛选范围内暂无/).waitFor();
  await obs.getByText(/已达预算上限/).waitFor();
  ok("历史日期筛选不消除今日预算告警", true);
  await page.getByLabel("观测结束日期").fill("");
  await obs.getByText("记录回合数", { exact: true }).waitFor();
  await context.route("**/api/teacher/observability", async route => {
    const response = await route.fetch();
    const body = await response.json();
    body.budget.turns_today = null;
    body.budget.exceeded = null;
    await route.fulfill({ response, json: body });
  });
  await obs.getByRole("button", { name: "刷新", exact: true }).click();
  await obs.getByText(/预算状态未知/).waitFor();
  ok("未知预算不显示未达上限", await obs.getByText(/未达上限/).count() === 0);
  await context.unroute("**/api/teacher/observability");
  await obs.getByRole("button", { name: "刷新", exact: true }).click();
  await obs.getByText(/已达预算上限/).waitFor();

  const exp = heading("数据导出（去标识化）");
  await exp.getByRole("button", { name: "预览导出" }).click();
  await exp.getByText(/已生成 1 条去标识化记录/).waitFor({ timeout: 15000 });
  ok("导出预览显示 1 条去标识化记录", true);
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    exp.getByRole("button", { name: "下载 JSON" }).click(),
  ]);
  const dlPath = await download.path();
  ok("导出下载生成 JSON 文件", !!dlPath);
  const dlText = dlPath ? (await readFile(dlPath, "utf-8")).trim() : "";
  ok("下载内容不含身份/自由文本", !/(13800001111|张三|sid-|req-internal|有高血压)/.test(dlText));
  const downloaded = JSON.parse(dlText);
  await exp.locator("summary").click();
  const preview = JSON.parse(await exp.locator("pre").innerText());
  ok("下载字段与预览相同", downloaded.format === "teaching-deidentified-v1" && JSON.stringify(downloaded.records) === JSON.stringify(preview));
  await page.screenshot({ path: path.join(OUT, "teacher-export.png"), fullPage: true });
  await page.getByLabel("班级", { exact: true }).selectOption({ label: "面板班" });
  await exp.getByRole("button", { name: "预览导出" }).waitFor();
  ok("切换班级清除旧下载", await exp.getByRole("button", { name: "下载 JSON" }).count() === 0);

  let releaseExport;
  let exportArrived;
  const delayed = new Promise(resolve => { releaseExport = resolve; });
  const arrived = new Promise(resolve => { exportArrived = resolve; });
  await context.route("**/api/teacher/export", async route => {
    const response = await route.fetch();
    exportArrived();
    await delayed;
    await route.fulfill({ response });
  });
  await exp.getByRole("button", { name: "预览导出" }).click();
  await arrived;
  await page.getByLabel("班级", { exact: true }).selectOption("");
  const oldResponse = page.waitForResponse(r => r.url().endsWith("/api/teacher/export"));
  releaseExport();
  await oldResponse;
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  ok("旧班级迟到响应不恢复下载", await exp.getByRole("button", { name: "下载 JSON" }).count() === 0);
  await context.unroute("**/api/teacher/export");
  await context.route("**/api/teacher/export", route => route.fulfill({ status: 503, contentType: "application/json", body: '{"detail":"导出暂不可用"}' }));
  await exp.getByRole("button", { name: "预览导出" }).click();
  await exp.getByText("导出暂不可用", { exact: true }).waitFor();
  ok("导出失败不提供下载", await exp.getByRole("button", { name: "下载 JSON" }).count() === 0);
  await context.unroute("**/api/teacher/export");

  // ---- endpoint failure + retry recovery
  await context.route("**/api/teacher/observability", (route) => route.fulfill({ status: 503, contentType: "application/json", body: '{"detail":"统计暂不可用"}' }));
  await obs.getByRole("button", { name: "刷新", exact: true }).click();
  await obs.getByText("统计暂不可用").waitFor({ timeout: 15000 });
  ok("接口故障显示统计暂不可用", true);
  ok("接口故障隐藏旧预算", await obs.getByText(/已达预算上限|未达上限/).count() === 0);
  await context.unroute("**/api/teacher/observability");
  await obs.getByRole("button", { name: "重试" }).click();
  await obs.locator(".faint", { hasText: "记录回合数" }).waitFor({ timeout: 15000 });
  ok("重试后恢复数据", true);

  await context.route("**/api/teacher/dashboard?class_id=*", route => route.fulfill({ status: 503,
    contentType: "application/json", body: '{"detail":"班级统计暂不可用"}' }));
  await page.getByLabel("班级", { exact: true }).selectOption({ label: "面板班" });
  await page.getByRole("alert").filter({ hasText: "班级统计暂不可用" }).waitFor();
  ok("班级统计失败不展示旧班级明细", await page.getByText("tpanel_student", { exact: true }).count() === 0);
  await context.unroute("**/api/teacher/dashboard?class_id=*");
  await page.getByRole("button", { name: "重试", exact: true }).click();
  await page.getByText("tpanel_student", { exact: true }).waitFor();
  ok("班级统计重试恢复", true);

  // ---- synthetic reviewer lifecycle; control commands are fixture stdin, never a web endpoint.
  const control = command => new Promise((resolve, reject) => {
    let output = "";
    const listener = chunk => { output += chunk.toString(); if (output.includes(`CONTROL ${command}`)) { clearTimeout(timer); stack.child.stdout.off("data", listener); resolve(); } };
    const timer = setTimeout(() => { stack.child.stdout.off("data", listener); reject(new Error("fixture control timeout")); }, 10000);
    stack.child.stdout.on("data", listener);
    stack.child.stdin.write(command + "\n");
  });
  await page.goto(stack.base + "/#/teacher/cases");
  const shelf = page.getByRole("region", {name: "正式教学内容"});
  await shelf.getByRole("button").first().click();
  await shelf.getByText("返回全部病例").click();
  const preflight = page.waitForResponse(r => r.url().endsWith("/api/teacher/cases/validate"));
  await page.getByRole("button", {name: "复制并预检"}).click();
  const validated = await (await preflight).json();
  await page.getByText(/来源病例：.*v/).first().waitFor();
  ok("内置范例复制预检，不自动发布", validated.valid && await page.getByText(/结构校验通过。结构校验不代表/).isVisible());
  await page.reload();
  const catalog = page.locator("details").filter({has:page.getByText("地方登记编码参考（不自动启用）",{exact:true})});
  await catalog.locator("summary").click();
  ok("地方登记示例五项不作为全国目录", (await catalog.locator("a").allTextContents()).sort().join(",") === "07.07,14.01,14.02,14.03,14.04");
  const priority = page.locator("details").filter({has:page.getByText("科室病例建设优先级", {exact:true})});
  await priority.locator(":scope > summary").click();
  ok("建设优先级覆盖参考一级科室", await priority.locator("details").count() === 34);
  await page.getByLabel("显示所有版本").check();
  const basis = heading("评分环节依据");
  for (const [number, located, candidates, slug] of [
    ["003", 6, 6, "stroke"], ["004", 4, 8, "pneumonia"], ["005", 2, 10, null], ["002", 7, 6, null],
  ]) {
    await page.locator("button.list-item").filter({hasText:"CASE-" + number}).filter({hasText:"v2"}).click();
    await basis.getByText(new RegExp(`已定位 ${located} / 候选 ${candidates}`)).waitFor();
    const links = basis.locator(`a[href="https://www.nhlbi.nih.gov/health/${slug}/diagnosis"]`);
    ok("CASE-" + number + " 逐项裁定说明及新增来源", await basis.getByText(/待裁定项/).count() === candidates
       && (!slug || await links.count() === (number === "004" ? 3 : 1)));
    if (number === "003") {
      const item = id => basis.locator("tbody tr").filter({ has: page.getByText(id, { exact: true }) });
      ok("CASE-003 已定位急诊路径，支持治疗仍为候选",
        await item("stroke_pathway").getByText("已定位原文位置（待临床审核）", { exact: true }).count() === 1 &&
        await item("stroke_pathway").getByText(/不表示已经实施/).count() === 1 &&
        await item("supportive_care").getByText("仅有候选文献（待核对原文）", { exact: true }).count() === 1);
    }
    if (number === "004") {
      for (const id of ["ex_cbc", "f_hx", "community_acquired_pneumonia"]) {
        const row = basis.locator("tbody tr").filter({has:page.getByText(id, {exact:true})});
        ok(id + " 绑定肺炎诊断资料", await row.locator('a[href="https://www.nhlbi.nih.gov/health/pneumonia/diagnosis"]').count() === 1);
      }
    }
  }
  for (const [version, located, candidate] of [[2, 7, 6], [1, 0, 0]]) {
    await page.locator("button.list-item").filter({hasText:"CASE-002"}).filter({hasText:`v${version}`}).click();
    await basis.getByText(new RegExp(`已定位 ${located} / 候选 ${candidate}`)).waitFor();
    const rows = basis.locator("tbody tr");
    if (version === 2) {
      const diagnostic = rows.filter({has:page.getByText("acute_appendicitis", {exact:true})});
      const ultrasonography = rows.filter({has:page.getByText("ex_us", {exact:true})});
      ok("APPY v2 证据计数与诊断候选一致", await rows.count() === 13
        && await diagnostic.getByText(/AIR、AAS、PAS/).count() === 1
        && await diagnostic.locator('a[href*="doi.org/10.1001/jamasurg.2025.6218"]').count() === 1
        && await ultrasonography.getByText("仅有候选文献（待核对原文）", {exact:true}).count() === 1);
    } else {
      ok("APPY v1 不继承 v2 依据", await rows.count() === 13 && await rows.locator("a").count() === 0);
    }
  }
  await page.getByRole("button").filter({ hasText: "合成资质发布探针" }).click();
  const publishButton = page.getByRole("button", { name: "确认审核并发布", exact: true });
  await publishButton.waitFor();
  await page.getByLabel("审核日期", { exact: true }).fill(await page.getByLabel("审核日期", { exact: true }).getAttribute("max"));
  await page.getByRole("checkbox", { name: "我确认该版本已由上述人员完成真实医学审核" }).check();
  ok("待核验资质不能发布", await publishButton.isDisabled());
  await control("activate-reviewer");
  await page.getByRole("button", { name: "刷新资质" }).click();
  await heading("当前账号的审核资质").getByText(/^有效 · 科室/).waitFor();
  await page.getByRole("checkbox", { name: "我确认该版本已由上述人员完成真实医学审核" }).check();
  ok("匹配有效资质允许确认发布", await publishButton.isEnabled());
  await context.route("**/api/teacher/reviewer-qualifications", route => route.fulfill({ status: 503, contentType: "application/json", body: '{"detail":"合成读取故障"}' }));
  await page.getByRole("button", { name: "刷新资质" }).click();
  await page.getByRole("alert").filter({ hasText: "资质读取失败" }).waitFor();
  ok("读取失败时旧有效资质不能继续发布", await publishButton.isDisabled());
  await context.unroute("**/api/teacher/reviewer-qualifications");
  await page.getByRole("button", { name: "刷新资质" }).click();
  await heading("当前账号的审核资质").getByText(/^有效 · 科室/).waitFor();
  await page.getByRole("checkbox", { name: "我确认该版本已由上述人员完成真实医学审核" }).check();
  const published = page.waitForResponse(r => r.url().endsWith("/versions/1/publish"));
  await publishButton.click();
  ok("合成审核发布请求成功", (await published).status() === 200);
  await page.getByText(/已绑定账号与外部核验登记资质/).waitFor();
  ok("发布审计展示绑定身份", true);
  const impact = page.waitForResponse(r => r.url().endsWith("/TEACH-QUAL-PROBE/versions/1/training-impact"));
  await page.getByRole("button", { name: "停止新训练", exact: true }).click();
  ok("查看停训影响清单", (await impact).status() === 200);
  await page.getByText("我的班级 · v1 影响清单", { exact: true }).waitFor();
  await page.getByText("关联的在用任务：0 项", { exact: true }).waitFor();
  await page.getByText("保留记录：在训 0 次，已封存 0 次", { exact: true }).click();
  await heading("审核与发布").getByRole("button", { name: "取消", exact: true }).click();
  ok("取消预览后仍可停训", await page.getByRole("button", { name: "停止新训练", exact: true }).isVisible());
  await page.getByLabel("病例标题").fill("合成资质发布探针 v2");
  const savedVersion = page.waitForResponse(r => r.request().method() === "PUT"
    && r.url().endsWith("/api/teacher/cases/TEACH-QUAL-PROBE"));
  await page.getByRole("button", { name: "保存为新版本草稿", exact: true }).click();
  ok("已发布病例可保存新版本草稿", (await savedVersion).status() === 200);
  await page.getByLabel("与当前版本比较").selectOption("1");
  await page.getByRole("button", { name: "比较版本", exact: true }).click();
  await page.getByText("v1 → v2 · 1 个内容字段变化", { exact: true }).waitFor();
  ok("教师界面显示版本内容差异", await page.locator("details").filter({ hasText: "title" }).count() === 1);
  await page.locator("button.list-item")
    .filter({ hasText: "合成资质发布探针" })
    .filter({ hasText: "v1" })
    .click();
  await page.getByRole("button", { name: "从当前历史版本创建回退草稿", exact: true }).click();
  await page.getByLabel("回退原因（教师可见）").fill("测试：从已发布历史版恢复为新草稿");
  await page.getByRole("checkbox", { name: "我确认创建一个新的未审核草稿" }).check();
  const rolledBack = page.waitForResponse(r => r.request().method() === "POST"
    && r.url().endsWith("/versions/1/rollback"));
  await page.getByRole("button", { name: "确认创建回退草稿", exact: true }).click();
  const rollbackResponse = await rolledBack;
  const rollbackBody = await rollbackResponse.json();
  await page.locator(".panel-head h3").filter({ hasText: `${rollbackBody.public_id}　v${rollbackBody.version}` }).waitFor();
  ok("教师界面将历史版本回退为新草稿", rollbackResponse.status() === 200
    && rollbackBody.version === 3 && rollbackBody.review_status === "draft"
    && await page.getByLabel("病例标题").inputValue() === "合成资质发布探针");
  await page.getByText("从历史版本创建回退草稿", { exact: true }).waitFor();
  ok("回退草稿审计事件可见", true);
  await page.getByRole("button", { name: "标记结构校验通过", exact: true }).click();
  await page.getByRole("button", { name: "提交医学审核", exact: true }).click();
  await publishButton.waitFor();
  await page.getByLabel("审核日期", { exact: true }).fill(await page.getByLabel("审核日期", { exact: true }).getAttribute("max"));
  await page.getByRole("checkbox", { name: "我确认该版本已由上述人员完成真实医学审核" }).check();
  await control("revoke-reviewer");
  const denied = page.waitForResponse(r => r.url().endsWith(`/versions/${rollbackBody.version}/publish`));
  await publishButton.click();
  ok("页面旧资质不能绕过服务端撤销", (await denied).status() === 403);
  await page.getByRole("button", { name: "刷新资质" }).click();
  await heading("当前账号的审核资质").getByText(/^已撤销 · 科室/).waitFor();
  ok("刷新后撤销状态禁止发布", await publishButton.isDisabled());
  await page.screenshot({ path: path.join(OUT, "reviewer-qualification.png"), fullPage: true });

  // ---- M3/M11: groups, task templates, batch assignment and cross-class copy
  await page.goto(stack.base + "/#/account");
  await page.getByRole("link", { name: /选择班级，预演轮转/ }).click();
  await page.locator("tr", { has: page.getByText("面板班", { exact: true }) }).getByRole("button", { name: "管理" }).click();
  await page.getByRole("heading", { name: "面板班", exact: true }).waitFor();
  await page.getByLabel("轮转科室与周期").waitFor();
  ok("设置选择班级后直达教学方案", await page.getByRole("button", { name: "成绩快照" }).getAttribute("aria-pressed") === "true");
  await page.getByRole("button", { name: "学生名单" }).click();
  await page.getByLabel("分组名称").fill("第一组");
  await page.getByRole("button", { name: "新建分组" }).click();
  await page.getByText("第一组（0人）").waitFor();
  ok("可创建分组", true);
  await page.getByLabel("面板学生 的分组").selectOption({ label: "第一组" });
  await page.getByText("第一组（1人）").waitFor();
  ok("学生可加入分组", true);
  await page.getByRole("button", { name: "训练任务" }).click();
  await page.getByRole("combobox",{name:/^病例/}).selectOption("CASE-001");
  await page.getByRole("button", { name: "布置", exact: true }).click();
  await page.locator("th", { hasText: "CASE-001" }).waitFor();
  await page.getByRole("combobox",{name:/^病例/}).selectOption("CASE-001");
  page.once("dialog", (dialog) => dialog.accept("阑尾炎问诊模板"));
  await page.getByRole("button", { name: "保存为模板" }).click();
  await page.getByRole("cell", { name: /阑尾炎问诊模板/ }).waitFor();
  ok("可从布置表单保存任务模板", true);
  const tplPanel = heading("任务模板（可布置到多个班级）");
  await tplPanel.locator("tr", { hasText: "阑尾炎问诊模板" }).getByRole("button", { name: "布置到多班" }).click();
  await tplPanel.getByLabel(/面板班二/).check();
  await tplPanel.getByRole("button", { name: /按模板布置（1 个班）/ }).click();
  await page.getByText(/按模板布置：新建 1 项/).waitFor();
  ok("模板可批量布置到其他自有班级", true);
  const copyPanel = heading("复制本班任务到其他班");
  await copyPanel.getByLabel(/面板班二/).check();
  await copyPanel.getByRole("button", { name: /复制（1 个班）/ }).click();
  await page.getByText(/复制到其他班：跳过已有 1 项/).waitFor();
  ok("跨班复制对已有同病例任务的班级幂等跳过", true);
  await page.getByRole("combobox",{name:/^病例/}).selectOption("CASE-003");
  await page.getByLabel("任务分组").selectOption({ label: "第一组（1人）" });
  await page.getByRole("button", { name: "布置", exact: true }).click();
  const groupedHeader = page.locator("th", { hasText: "CASE-003" });
  await groupedHeader.getByText(/分组 第一组/).waitFor();
  ok("可按分组布置任务并显示完成分母", /完成 0\/1/.test(await groupedHeader.innerText()));
  await page.locator("tr", { hasText: "面板学生二" }).getByText("不适用", { exact: true }).waitFor();
  ok("组外学生在分组任务列显示不适用", true);
  const [matrixDownload] = await Promise.all([
    page.waitForEvent("download"), page.getByRole("button", { name: "导出完成情况" }).click(),
  ]);
  const matrix = await readFile(await matrixDownload.path(), "utf8");
  ok("CSV 明示当前分组并区分组外学生", matrix.includes("当前分组") && matrix.includes("CASE-003")
    && matrix.split(/\r?\n/).some(row => row.includes("面板学生二") && row.includes("不适用")));
  await page.screenshot({ path: path.join(OUT, "class-templates-groups.png"), fullPage: true });
  await page.getByRole("button", { name: "学生名单" }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByText("第一组（1人）").getByRole("button", { name: "删除" }).click();
  await page.getByText(/该分组仍有进行中的任务/).waitFor();
  ok("有进行中任务的分组不能删除", true);
  await page.getByRole("button", { name: "训练任务" }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await page.locator("th", { hasText: "CASE-003" }).getByRole("button", { name: "撤回" }).click();
  await page.locator("th", { hasText: "CASE-003" }).waitFor({ state: "detached" });
  await page.getByRole("button", { name: "学生名单" }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByText("第一组（1人）").getByRole("button", { name: "删除" }).click();
  await page.getByText("分组已删除").waitFor();
  ok("撤回任务后分组可删除", true);

  // ---- M3/M11b: semesters, courses, class linking and cross-term course reuse
  await page.goto(stack.base + "/#/teacher/classes");
  await page.getByLabel("学期名称").fill("2026 春季学期");
  await page.getByRole("button", { name: "新建学期" }).click();
  await page.getByText(/2026 春季学期（0门课程/).waitFor();
  ok("可创建学期", true);
  await page.getByLabel("课程名称").fill("临床诊断学");
  await page.getByLabel("课程所属学期").selectOption({ label: "2026 春季学期" });
  await page.getByRole("button", { name: "新建课程" }).click();
  await page.locator("tr", { has: page.getByText("临床诊断学", { exact: true }) }).getByText("未关联").waitFor();
  ok("可创建课程并归属学期", true);
  const linkCourse = async (className) => {
    await page.locator("tr", { has: page.getByText(className, { exact: true }) }).getByRole("button", { name: "管理" }).click();
    await page.getByRole("heading", { name: className, exact: true }).waitFor();
    await page.getByLabel("关联课程").selectOption({ label: "临床诊断学（2026 春季学期）" });
    await page.getByText("已关联课程").waitFor();
    if (className === "面板班") {
      await page.getByRole("button", {name:"成绩快照", exact:true}).click();
      await page.getByRole("button", {name:"保存本班快照"}).click();
      const snapshot = heading("班级任务成绩快照");
      const historical = snapshot.getByRole("row").filter({hasText:"既往课堂训练（已撤回）"});
      await historical.waitFor({timeout:8000});
      ok("历史快照分列原分与裁定", await historical.getByText("1/5", {exact:true}).isVisible()
        && await historical.getByText("第 1 版 · 0/5", {exact:true}).isVisible());
      await page.getByRole("button", {name:"训练任务", exact:true}).click();
      await page.getByRole("button", {name:"成绩快照", exact:true}).click();
      await historical.waitFor();
      ok("再次打开读取原学期", (await snapshot.locator("option:checked").innerText()).includes("2026 春季学期"));
      const desktop = page.viewportSize();
      for (const width of [desktop.width, 390]) {
        await page.setViewportSize({width, height:desktop.height});
        await snapshot.scrollIntoViewIfNeeded();
        ok(`快照视口 ${width} 无页面横向溢出`, await page.evaluate(() =>
          document.documentElement.scrollWidth <= innerWidth + 1));
        await page.screenshot({path:path.join(OUT, `grade-${width}.png`)});
      }
      await page.setViewportSize(desktop);
    }
    // In-app navigation, like a real user; page.goto with a fragment-only change does not
    // reliably re-run the list load in this back-and-forth sequence.
    await page.getByRole("button", { name: "返回", exact: true }).click();
    await page.getByRole("heading", { name: "班级与任务" }).waitFor();
  };
  await linkCourse("面板班");
  await linkCourse("面板班二");
  const courseRow = page.locator("tr", { has: page.getByText("临床诊断学", { exact: true }) });
  await courseRow.getByText(/面板班（/).waitFor();
  ok("班级可关联到课程并回显", true);
  await courseRow.getByRole("button", { name: "跨学期复用" }).click();
  await page.getByLabel("课程复用源班级").selectOption({ index: 1 }); // 面板班（课程内按创建时间排序）
  await page.getByLabel(/面板班二/).check();
  await page.getByRole("button", { name: /复用（1 个班）/ }).click();
  await page.getByText(/课程复用：跳过已有 1 项/).waitFor();
  ok("同一课程复用对已有同病例任务幂等跳过", true);
  page.once("dialog", (dialog) => dialog.accept());
  await courseRow.getByRole("button", { name: "删除", exact: true }).click();
  await page.getByText(/该课程仍关联班级/).waitFor();
  ok("仍关联班级的课程不能删除", true);
  await page.getByLabel("学期名称").fill("2026 秋季学期");
  await page.getByRole("button", { name: "新建学期" }).click();
  await page.getByLabel("课程名称").fill("临床诊断学秋季班");
  await page.getByLabel("课程所属学期").selectOption({ label: "2026 秋季学期" });
  await page.getByRole("button", { name: "新建课程" }).click();
  const fallRow = page.locator("tr", { has: page.getByText("临床诊断学秋季班", { exact: true }) });
  await fallRow.getByText("未关联").waitFor();
  await page.getByLabel("班级名称", { exact: true }).fill("秋季新班");
  await page.getByRole("button", { name: "新建班级" }).click();
  await page.getByLabel("关联课程").selectOption({ label: "临床诊断学秋季班（2026 秋季学期）" });
  await page.getByText("已关联课程").waitFor();
  await page.getByRole("button", { name: "返回", exact: true }).click();
  await fallRow.getByText("秋季新班（0人/0任务）").waitFor();
  for (const expected of ["新建 1 项", "跳过已有 1 项"]) {
    await courseRow.getByRole("button", { name: "跨学期复用" }).click();
    await page.getByLabel("课程复用源班级").selectOption({ label: "面板班（1个进行中任务）" });
    await page.getByLabel("目标课程与学期").selectOption({ label: "临床诊断学秋季班（2026 秋季学期）" });
    await page.getByLabel("秋季新班", { exact: true }).check();
    await page.getByRole("button", { name: "复用（1 个班）" }).click();
    await page.getByText(`课程复用：${expected}`, { exact: false }).waitFor();
    await fallRow.getByText("秋季新班（0人/1任务）").waitFor();
    ok(`春季课程复用到秋季空班：${expected}`, true);
  }
  await page.screenshot({ path: path.join(OUT, "course-semesters.png"), fullPage: true });

  // ---- no data (teacher with no class)
  await login("tpanel_empty", stack.teacherPw);
  await heading("模型调用观测").getByText("暂无已记录的可信回合数据").waitFor({ timeout: 15000 });
  ok("无数据：空班级教师显示暂无", true);

  ok("无前端脚本错误", pageErrors.length === 0, pageErrors.slice(0, 2).join(" | "));
} catch (error) {
  ok("流程执行", false, String(error).replace(stack?.teacherPw || /$^/, "[redacted]"));
} finally {
  if (browser) await browser.close().catch(() => {});
  if (stack) {
    if (liveOcr) {
      const file = path.join(stack.data, "receipts.json");
      if (existsSync(file)) receipts = JSON.parse(await readFile(file, "ascii"));
      ok("供应商回显已选型号", new Set(receipts.map(r=>r.model)).size === (liveTeacher ? 3 : 1) &&
        receipts.every(r=>r.status === 200 && r.echo));
    }
    const exited = new Promise(resolve => stack.child.once("exit", code => resolve(code)));
    stack.child.stdin.end("stop\n");
    let timer;
    const code = await Promise.race([exited, new Promise(resolve => { timer = setTimeout(() => resolve("timeout"), 15000); })]);
    clearTimeout(timer);
    if (code === "timeout") stack.child.kill();
    ok("服务退出且临时数据清理", code === 0 && !existsSync(stack.data));
  }
}

const passed = checks.length > 0 && checks.every((c) => c.ok);
const mainJsSha256 = createHash("sha256").update(await readFile(path.join(ROOT, "web/dist/assets/main.js"))).digest("hex");
writeFileSync(path.join(OUT, "run.json"), JSON.stringify({ checks, passed, receipts, real_model_calls: receipts.length, live_ocr_requests: liveRequests, main_js_sha256: mainJsSha256 }, null, 2), "utf-8");
console.log(passed ? "ALL CHECKS PASSED" : "REGRESSION DETECTED", "->", path.join(OUT, "run.json"));
process.exit(passed ? 0 : 1);
