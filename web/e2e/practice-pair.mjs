import { chromium } from "playwright-core";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";

for (const key of ["BASE", "TEACHER", "TEACHER_PW", "CHROME", "OUT"]) {
  if (!process.env[key]) throw new Error(`Missing ${key}; run inside an isolated demo stack`);
}
if (!existsSync(process.env.CHROME)) throw new Error("CHROME must identify an installed browser");
const BASE = process.env.BASE;
if (process.env.PAIR_FIXTURE !== "isolated-simulator" || new URL(BASE).hostname !== "127.0.0.1") {
  throw new Error("Run python web/e2e/demo.py --practice-pair in an isolated simulator");
}
const OUT = process.env.OUT || "shots";
mkdirSync(OUT, { recursive: true });

const log = [];
const metrics = { baseline: process.env.PAIR_BASELINE === "1" };
const errors = [];
const step = (name, ok = true, detail = "") => {
  log.push({ name, ok, detail });
  console.log(ok ? "✓" : "✗", name, detail);
  if (!ok) throw new Error(name);
};

async function apiLogin(username, password) {
  const response = await fetch(`${BASE}/api/auth/login`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!response.ok) throw new Error(`login failed for ${username}`);
  return { Authorization: `Bearer ${(await response.json()).token}` };
}

const teacherHeaders = await apiLogin(process.env.TEACHER, process.env.TEACHER_PW);
const api = (path, options = {}) => fetch(`${BASE}${path}`, {
  ...options, headers: { ...teacherHeaders, "Content-Type": "application/json" },
});

// 发布配对病例：STEMI v3 内容副本，03/03.04 科室，走完整发布状态机。
async function checked(response) {
  if (!response.ok) throw new Error(`${response.status} ${new URL(response.url).pathname}`);
  return response.json();
}
const pairPayload = JSON.parse(readFileSync(new URL("./pair-case.json", import.meta.url), "utf8"));
await checked(await api("/api/teacher/cases/TEACH-PAIR-001", { method:"PUT", body:JSON.stringify(pairPayload) }));
for (const action of ["validate","submit-review","publish"]) {
  await checked(await api(`/api/teacher/cases/TEACH-PAIR-001/versions/1/${action}`, {method:"POST",
    ...(action === "publish" ? {body:JSON.stringify({review_date:new Date().toISOString().slice(0,10), confirm_medical_review:true})} : {})}));
}
step("隔离环境发布合成配对病例");
const klass = await checked(await api("/api/teacher/classes", {method:"POST", body:JSON.stringify({name:"配对演练班"})}));
const empty = await checked(await api("/api/teacher/classes", {method:"POST", body:JSON.stringify({name:"同教师空班"})}));
const issued = await checked(await api(`/api/teacher/classes/${klass.id}/students`, {method:"POST",
  body:JSON.stringify({students:[{username:"pair_student",display_name:"配对合成学生"}]})}));
const temporary = issued.results[0].temporary_password;
const password = process.env.TEACHER_PW;
const firstHeaders = await apiLogin("pair_student", temporary);
await checked(await fetch(BASE+"/api/auth/password", {method:"POST",headers:{...firstHeaders,"Content-Type":"application/json"},
  body:JSON.stringify({current_password:temporary,new_password:password})}));
const browser = await chromium.launch({ executablePath: process.env.CHROME, args: ["--no-sandbox"] });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "zh-CN" });
const page = await context.newPage();
page.on("console", (m) => { if (m.type() === "error" && !/status of 404/.test(m.text())) errors.push(m.text()); });
page.on("pageerror", (e) => errors.push(String(e)));
page.on("dialog", (d) => d.accept());
const shot = (name) => page.screenshot({ path: `${OUT}/${name}.png` });
const panel = (title) => page.locator(".panel", { hasText: title });

try {
  async function useBaseline() {
    const { execFileSync } = await import("node:child_process");
    for (const asset of ["main.js", "main.css"]) {
      const body = execFileSync("git", ["show", "17aba2e:web/dist/assets/" + asset]);
      await page.route("**/assets/" + asset + "*", route => route.fulfill({
        contentType: asset.endsWith("js") ? "application/javascript" : "text/css", body
      }));
    }
  }
  if (metrics.baseline) await useBaseline();
  if (process.env.PAIR_REDUCED === "1") await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(BASE + "/#/login");
  if (Boolean(await page.locator(".login-header").count()) === metrics.baseline)
    throw new Error("Unexpected frontend version");
  await page.getByRole("textbox",{name:"账号",exact:true}).fill("pair_student");
  await page.locator("input[type=password]").first().fill(password);
  await page.getByRole("button", { name: "登录" }).click();
  await page.getByRole("heading", { name: "我的任务" }).waitFor();

  // 第一次训练：偏题问诊 → 失分。会话经学生 API 令牌创建，页面继续训练。
  const studentHeaders = await apiLogin("pair_student", password);
  if (process.env.PAIR_RECOVERY === "1") {
    await page.goto(BASE+"/#/account");
    await page.getByLabel("默认推进分钟").selectOption("1");
    await page.getByRole("button",{name:"保存偏好"}).click();
    await page.getByText("已保存，下次进入训练生效").waitFor();
    await page.goto(BASE+"/#/library");
    await page.getByLabel("训练难度").selectOption("进阶");
    await page.getByLabel("学习目标").selectOption("病史采集");
    const rows = page.locator("table tbody tr");
    const catalog = await checked(await fetch(BASE+"/api/cases",{headers:studentHeaders}));
    const expectedIds = catalog.filter(c=>c.workload==="进阶" && c.skills.includes("病史采集")).map(c=>c.public_id).sort();
    const actualIds = await rows.locator("td:first-child").allTextContents();
    step("病例库组合筛选",expectedIds.length>0 && expectedIds.length < catalog.length &&
      actualIds.map(t=>t.split(" ")[0]).sort().join()===expectedIds.join());
    const created = await checked(await fetch(BASE+"/api/sessions?case_id=CASE-002", {method:"POST",headers:studentHeaders}));
    const id = created.session_id;
    const training = BASE+"/#/training/"+id;
    const endpoint = BASE+"/api/sessions/"+id;
    for (let n=0;n<80;n++) {
      await checked(await fetch(endpoint+"/ask", {method:"POST", headers:{...studentHeaders,"Content-Type":"application/json"},
        body:JSON.stringify({request_id:"long-"+n,question:n%2?"今天吃得下吗？":"有过敏史吗？"})}));
    }
    await page.goto(training);
    await page.locator(".turn.patient").nth(79).waitFor();
    step("推进时间与保存偏好一致",await page.getByLabel("等待分钟").inputValue()==="1");
    step("80 轮问诊逐条渲染", await page.locator(".turn.doctor").count()===80);
    await page.getByRole("tab",{name:"病历与诊断"}).click();
    const note="重登前的病历草稿。".repeat(400);
    await page.getByLabel("病历记录").fill(note);
    await page.waitForFunction(()=>Object.values(sessionStorage).some(x=>x.includes("重登前的病历草稿")));
    await page.addInitScript(() => {
      const realFetch = window.fetch.bind(window);
      const gate = new Promise(resolve => { window.releaseProfile = resolve; });
      window.fetch = async (...args) => {
        const response = await realFetch(...args);
        if (response.url.endsWith("/api/auth/me")) {
          await gate;
          window.profileReturned = true;
        }
        return response;
      };
    });
    await page.route(endpoint,route=>route.fulfill({status:401,json:{detail:"登录已失效"}}),{times:1});
    const authFailure = page.waitForEvent("console", m => m.type()==="error" && m.text().includes("401"));
    await page.reload();
    const expected = (await authFailure).text();
    await page.getByRole("textbox",{name:"账号",exact:true}).waitFor();
    await page.evaluate(()=>window.releaseProfile());
    await page.waitForFunction(()=>window.profileReturned);
    const at = errors.indexOf(expected);
    if (at !== -1) errors.splice(at,1);
    await page.getByRole("textbox",{name:"账号",exact:true}).fill("pair_student");
    await page.locator("input[type=password]").first().fill(password);
    await page.getByRole("button",{name:"登录"}).click();
    await page.waitForFunction(()=>sessionStorage.getItem("clinic.identity"));
    await page.goto(training);
    await page.getByRole("button",{name:"恢复病历与诊断草稿"}).click();
    step("401 后原学生重登恢复长病历",await page.getByLabel("病历记录").inputValue()===note);
    await Promise.all([page.waitForResponse(r=>r.url()===endpoint && r.ok()),
      panel("病历记录").getByRole("button", {name:"保存",exact:true}).click()]);
    const record = await checked(await fetch(endpoint,{headers:studentHeaders}));
    step("恢复后重新保存并核对服务端",record.state.case_notes===note);
    await page.goto(BASE+"/#/tasks");
  }
  const start = performance.now();
  let last = start;
  metrics.motion = process.env.PAIR_REDUCED === "1" ? "reduce" : "default";
  metrics.stages_ms = {};
  const mark = name => {
    const now = performance.now();
    metrics.stages_ms[name] = Math.round(now - last);
    last = now;
  };
  const first = await fetch(`${BASE}/api/sessions?case_id=CASE-002`, { method: "POST", headers: studentHeaders });
  step("学生开始第一次训练（偏题问诊）", first.ok);
  const firstSid = (await first.json()).session_id;
  mark("start");

  await page.evaluate(() => {
    window.inputTrace = {};
    const track = event => {
      const button = [...document.querySelectorAll("button")].find(b => b.textContent.trim() === "发送");
      if (!button || window.inputTrace[event.type] ||
          (event.type !== "input" && !button.contains(event.target))) return;
      window.inputTrace[event.type] = {at:Math.round(performance.now()), scroll:scrollY,
        bottom: Math.round(button.getBoundingClientRect().bottom), viewport:innerHeight};
    };
    for (const event of ["input", "pointerdown", "click"]) addEventListener(event, track, true);
    // Read the first real answer in the browser clock, excluding the pending ellipsis.
    const observer = new MutationObserver(() => {
      if (!window.inputTrace.click) return;
      const reply = document.querySelector(".turn.patient .text")?.textContent?.trim();
      if (!reply || /^[.…。]+$/.test(reply)) return;
      window.inputTrace.answer_ms = Math.round(performance.now()) - window.inputTrace.click.at;
      observer.disconnect();
      for (const event of ["input", "pointerdown", "click"]) removeEventListener(event, track, true);
    });
    observer.observe(document.body, { childList:true, subtree:true, characterData:true });
  });
  await page.goto(`${BASE}/#/training/${firstSid}`);
  await page.getByLabel("问诊内容").fill("今天天气怎么样？");
  mark("load_and_fill");
  await page.getByRole("button", { name: "发送" }).click();
  mark("send_click");
  await page.waitForFunction(() => Number.isFinite(window.inputTrace.answer_ms));
  mark("answer");
  await page.getByRole("tab", { name: "处置与提交" }).click();
  mark("tab");
  await page.getByRole("button", { name: "提交并评分" }).click();
  mark("seal_click");
  await page.getByRole("heading", { name: "临床思维评分" }).waitFor();
  mark("review");
  metrics.short_session_ms = Math.round(performance.now() - start);
  metrics.input_trace = await page.evaluate(() => window.inputTrace);
  step("第一次训练封存并生成评分");

  // 复盘页：优先练习目标显示配对病例与同能力依据。
  await panel("优先练习目标").waitFor();
  const targetText = await panel("优先练习目标").innerText();
  step("练习目标带配对病例与同能力依据",
    /PAIR-001/.test(targetText) && /同能力依据|同环节同名评分项/.test(targetText));
  await shot("practice-target");

  // 开配对训练（页面按钮）并封存。
  await panel("优先练习目标").getByRole("button", { name: "开始配对训练" }).first().click();
  await page.getByLabel("问诊内容").waitFor();
  await page.getByLabel("问诊内容").fill("胸痛是什么时候开始的？");
  await page.getByRole("button", { name: "发送" }).click();
  await page.locator(".turn.patient .text").filter({hasText:/[^\s.…。]/}).first().waitFor();
  await page.getByRole("tab", { name: "处置与提交" }).click();
  await page.getByRole("button", { name: "提交并评分" }).click();
  await page.getByRole("heading", { name: "临床思维评分" }).waitFor();
  step("配对训练封存");

  // 回第一次复盘页，点「对照两次表现」。
  await page.getByRole("button", {name:"返回原训练并对照"}).click();
  await page.getByRole("heading", { name: "临床思维评分" }).waitFor();
  await panel("优先练习目标").waitFor();
  await panel("优先练习目标").getByRole("button", { name: "对照两次表现" }).click();
  await page.getByText(/不可比/).first().waitFor();
  const comparisonText = await panel("优先练习目标").innerText();
  step("对照显示可比与不可比项（可比含起病时间问诊）",
    /询问起病时间和诱因/.test(comparisonText) && /不可比/.test(comparisonText));
  await shot("practice-comparison");
  await page.getByRole("button",{name:"提异议"}).first().click();
  await page.getByRole("textbox",{name:"异议说明（教师复核时可见）"}).fill("请核对起病时间");
  if (!metrics.baseline) await page.locator(".appeal-form .pick input").first().check();
  await page.getByRole("button",{name:"提交异议"}).click();
  await page.getByText("待教师处理",{exact:true}).waitFor();
  await page.getByRole("button",{name:"退出"}).click();
  await page.getByRole("textbox",{name:"账号",exact:true}).fill(process.env.TEACHER);
  await page.locator("input[type=password]").first().fill(password);
  await page.getByRole("button",{name:"登录",exact:true}).click();
  await page.getByRole("heading",{name:"班级与任务"}).waitFor();
  await page.goto(BASE+"/#/teacher/dashboard?class_id="+empty.id);
  await page.getByText(/暂无待办/).waitFor();
  await page.getByLabel("班级",{exact:true}).selectOption(klass.id);
  const reviewStart = performance.now();
  await page.locator("tr",{hasText:"请核对起病时间"}).getByRole("button",{name:"评分复核"}).click();
  await panel("学生异议").getByText("请核对起病时间",{exact:true}).waitFor();
  await page.getByLabel("整体裁定原因（仅教师可见）").fill("已核对训练记录");
  let visualElapsed = 0;
  if (!metrics.baseline) {
    const visualStart = performance.now();
    await page.locator(".dialogue .patient p").waitFor();
    await page.getByLabel("我已逐项核对分数、封存前事件和适用量表").check();
    for (const width of [2048, 1366, 1122, 820, 320, 390, 1440]) {
      await page.setViewportSize({ width, height: width === 2048 ? 1152 : 900 });
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({ path: `${OUT}/adjudication-${width}.png`, animations: "disabled", fullPage: width === 390 });
      if (!await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)) throw Error("评分复核横向溢出：" + width);
    }
    await page.getByRole("button", {name:"查看证据详情",exact:false}).click();
    await page.locator(".ev-located").getByText(/今天天气怎么样/).first().waitFor();
    await page.getByRole("button", {name:"暂存并返回"}).click();
    await page.locator("tr",{hasText:"请核对起病时间"}).getByRole("button",{name:"评分复核"}).click();
    await page.getByText(/已恢复本标签页暂存/).waitFor();
    step("恢复暂存必须重新确认", !await page.getByLabel("我已逐项核对分数、封存前事件和适用量表").isChecked());
    step("暂存载入并保留教师备注", await page.getByLabel("整体裁定原因（仅教师可见）").inputValue() === "已核对训练记录");
    visualElapsed = performance.now() - visualStart;
  }
  await page.getByLabel("我已逐项核对分数、封存前事件和适用量表").check();
  await page.getByRole("button",{name:/保存(独立评分裁定|评分裁定)/}).click();
  await page.getByText("已由第 1 版裁定处理",{exact:true}).waitFor();
  metrics.appeal_ms = Math.round(performance.now() - reviewStart - visualElapsed);
  await page.getByRole("button",{name:"返回待办（保留班级）"}).click();
  await page.getByText(/暂无待办/).waitFor();
  step("同教师空班无该异议，原班处理后返回并清空", await page.getByLabel("班级",{exact:true}).inputValue() === klass.id);
  await page.getByRole("button",{name:"退出"}).click();
  await page.getByRole("textbox",{name:"账号",exact:true}).fill("pair_student");
  await page.locator("input[type=password]").first().fill(password);
  await page.getByRole("button",{name:"登录",exact:true}).click();
  await page.getByRole("heading",{name:"我的任务"}).waitFor();
  await page.goto(BASE + "/#/training/" + firstSid);
  await page.getByText("已由教师裁定第 1 版处理",{exact:true}).waitFor();
  step("学生重读原训练和异议裁定版本");
  if (process.env.PAIR_ROLLBACK === "1" && !metrics.baseline) {
    await useBaseline();
    await page.reload();
    await page.getByText("已由教师裁定第 1 版处理",{exact:true}).waitFor();
    await page.getByRole("button",{name:"对照两次表现"}).click();
    await page.getByText(/不可比/).first().waitFor();
    step("旧前端读回新版异议和两次训练");
    const next = await fetch(BASE + "/api/sessions?case_id=CASE-002", {method:"POST",headers:studentHeaders});
    const sid = (await next.json()).session_id;
    await page.goto(BASE + "/#/training/" + sid);
    await page.getByLabel("问诊内容").fill("还疼吗？");
    await page.getByRole("button",{name:"发送"}).click();
    await page.locator(".turn.patient .text").first().waitFor();
    await page.unrouteAll();
    await page.reload();
    await page.locator(".turn.patient .text").first().waitFor();
    step("新版续读回退期间新增的唯一问诊", await page.locator(".turn.patient .text").count() === 1
      && await page.locator(".turn").filter({hasText:"还疼吗？"}).count() === 1);
  }
} catch (e) {
  process.exitCode = 1;
  log.push({ name: "流程中断", ok: false, detail: String(e).split("\n")[0] });
  console.log("✗ 流程中断", String(e));
  await shot("zz-failure").catch(() => {});
} finally {
  log.push({ name: "无前端脚本错误", ok: errors.length === 0, detail: errors.slice(0, 3).join(" | ") });
  if (errors.length) process.exitCode = 1;
  writeFileSync(`${OUT}/run.json`, JSON.stringify({ metrics, steps: log, console_errors: errors }, null, 2));
  await context.close();
  await browser.close();
}
