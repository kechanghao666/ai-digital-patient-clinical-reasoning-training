// O10a browser measurement: from clicking "发送" to the first visible answer for THIS question.
//
// Default: isolated simulator including the failure/replay scenario. --three-turns runs the
// fixed two-session measurement. --acceptance checks eight answers across five cases on real Nexent.
// DOM insertion records the complete answer; the second animation frame is a paint estimate.
import { execFileSync, spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const argValue = (name) => {
  const index = process.argv.indexOf(name);
  return index >= 0 ? process.argv[index + 1] : undefined;
};
const ROOT = process.env.PROJECT_ROOT || path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const mode = process.env.NEXENT_MODE || "simulator";
const acceptance = process.argv.includes("--acceptance");
if (acceptance && mode !== "nexent") throw new Error("Acceptance requires a real Nexent instance");
const threeTurns = process.argv.includes("--three-turns");
const single = process.argv.includes("--single");
const o10Batch = argValue("--o10-batch");
if (o10Batch && !["browser-eight", "release-24"].includes(o10Batch)) {
  throw new Error("--o10-batch must be browser-eight or release-24");
}
if (o10Batch && mode !== "nexent" && process.env.O10_ALLOW_SIMULATOR !== "1") {
  throw new Error("O10 批次要求 NEXENT_MODE=nexent；仅工程演练可显式设置 O10_ALLOW_SIMULATOR=1");
}
if (!["simulator", "nexent", "fake"].includes(mode) || (["nexent", "fake"].includes(mode) && !acceptance && !threeTurns && !single && !o10Batch)) {
  throw new Error("Select simulator, or explicitly use NEXENT_MODE=nexent|fake with --three-turns, --single, --acceptance or --o10-batch");
}
const OUT = process.env.OUT || mkdtempSync(path.join(tmpdir(), "o10a-latency-"));
const O10_PLAN = process.env.O10_PLAN || path.join(ROOT, "evaluation", "o10_latency_plan_20261209.json");
const O10_UNRECORDED = "未记录（当前回执不含型号或推理档字段）";
const PYTHON = process.env.PYTHON || path.join(ROOT, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const CHROME = process.env.CHROME || [
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  path.join(process.env.LOCALAPPDATA || "", "Google/Chrome/Application/chrome.exe"),
].find(existsSync);
const OWNER = "demo-o10a";
if (process.env.OUT) {
  // Require a fresh output directory; never overwrite a failed batch or a retry record.
  if (existsSync(OUT) && readdirSync(OUT).length > 0) {
    throw new Error(`OUT 非空，拒绝覆盖已有证据：${OUT}`);
  }
  mkdirSync(OUT, { recursive: true });
}

const evidence = {
  base_commit: execFileSync("git", ["rev-parse", "HEAD"], { cwd: ROOT, encoding: "utf8" }).trim(),
  model_policy: mode === "nexent" ? `${process.env.NEXENT_PATIENT_PROTOCOL || "single"}; no automatic retries` : mode === "fake" ? "local fake Nexent; zero real model calls" : "rule simulator; zero real model calls",
  model_id: O10_UNRECORDED,
  reasoning_effort: O10_UNRECORDED,
  case_id: acceptance ? "CASE-001 through CASE-005" : "CASE-001 (synthetic teaching case)",
  checks: [], scenarios: {}, page_errors: [], o10: null,
};
const check = (scenario, name, ok, detail = "") => {
  evidence.checks.push({ scenario, name, ok: !!ok, detail });
  console.log(`${ok ? "OK  " : "FAIL"} [${scenario}] ${name}${detail ? `  ${typeof detail === "string" ? detail : JSON.stringify(detail)}` : ""}`);
  return !!ok;
};
const isWaitingText = (value) => {
  const text = String(value || "").trim();
  if (!text) return true;
  return /^(?:患者)?(?:正在|请稍候|请稍等|稍等|等待)/.test(text)
    || /^(?:正在)?(?:组织|生成|思考|处理)(?:回答|回复|中)?[.…。]*$/.test(text)
    || /^[.…·]{3,}$/.test(text);
};

// NEXENT_MODE=nexent -> real Nexent instance (requires NEXENT_BASE_URL / NEXENT_API_KEY /
// NEXENT_PATIENT_AGENT / MCP_SERVICE_TOKEN); otherwise the rule simulator. The driver only
// starts the chosen stack and never auto-starts the simulator when a real instance is requested.
const STACK = mode === "nexent" ? "o10a_nexent_stack.py" : mode === "fake" ? "ask_stack.py" : "o10a_stack.py";
function startStack() {
  return new Promise((resolve, reject) => {
    const child = spawn(PYTHON, [path.join(ROOT, "web", "e2e", STACK)], {
      cwd: ROOT, env: { ...process.env, PYTHONUNBUFFERED: "1" }, stdio: ["pipe", "pipe", "pipe"],
    });
    let output = "";
    let ready = false;
    const timer = setTimeout(() => { child.kill(); reject(new Error(`stack not ready\n${output}`)); }, 90000);
    child.stdout.on("data", (chunk) => {
      output += chunk.toString();
      const match = output.match(/READY (\S+)(?: (\S+))?/);
      if (match && !ready) {
        ready = true;
        clearTimeout(timer);
        resolve({ child, api: match[1], control: match[2] });
      }
    });
    child.stderr.on("data", (chunk) => { output += chunk.toString(); });
    child.on("exit", (code) => {
      if (!ready) { clearTimeout(timer); reject(new Error(`stack exited ${code}\n${output}`)); }
    });
  });
}

const stack = await startStack();
let browser;
try {
  browser = await chromium.launch({ executablePath: CHROME, args: ["--no-sandbox"] });
} catch (error) {
  stack.child.kill();
  throw error;
}

async function api(method, route, body) {
  const response = await fetch(stack.api + route, {
    method,
    headers: { "Content-Type": "application/json", "X-Owner-Id": OWNER },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  return { status: response.status, data };
}
const createSession = async (caseId = "CASE-001") => {
  const result = await api("POST", `/api/sessions?case_id=${caseId}`);
  if (result.status !== 200 && result.status !== 201) throw new Error(`create session failed: ${JSON.stringify(result)}`);
  return result.data.session_id;
};
const detail = async (sid) => (await api("GET", `/api/sessions/${sid}`)).data;

async function newPage() {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "zh-CN" });
  await context.addInitScript((owner) => {
    sessionStorage.setItem("clinic.identity", JSON.stringify({
      mode: "demo", ownerId: owner,
      user: { id: owner, username: "demo", display_name: "合成学生", role: "student" },
    }));
    window.__o10a = { clickT: null, postT: null, visibleT: null, paintT: null, visibleText: null, waitingTexts: [], installed: false, observer: null };
    if (!window.__o10a.installed) {
      window.__o10a.installed = true;
      document.addEventListener("click", (e) => {
        const b = e.target && e.target.closest ? e.target.closest("button") : null;
        if (b && (b.textContent || "").trim() === "发送") {
          window.__o10a.clickT = performance.now();
        }
      }, true);
      const origFetch = window.fetch.bind(window);
      window.fetch = (...args) => {
        const url = typeof args[0] === "string" ? args[0] : "";
        const p = origFetch(...args);
        if (url.includes("/api/sessions/") && url.includes("/ask")) {
          // Record the response instant without leaking an unhandled rejection when the request fails.
          p.then(() => { window.__o10a.postT = performance.now(); }, () => {});
        }
        return p;
      };
    }
  }, OWNER);
  const page = await context.newPage();
  page.on("pageerror", (error) => evidence.page_errors.push(String(error)));
  return { context, page };
}

async function openTraining(page, sid) {
  await page.goto(stack.api + `/#/training/${sid}`);
  await page.getByLabel("问诊内容").waitFor();
  await page.waitForFunction((id) => document.body.innerText.includes(id.slice(0, 8)), sid);
  await page.evaluate(() => {
    if (window.__o10a.observer) return;
    const log = document.querySelector(".dialog-log");
    if (!log) return;
    window.__o10a.observer = new MutationObserver((muts) => {
      for (const m of muts) {
        for (const node of m.addedNodes) {
          if (node.nodeType === 1 && node.classList && node.classList.contains("turn") && node.classList.contains("patient")) {
            const text = node.querySelector(".text:not(.faint)");
            const value = text ? text.textContent.trim() : "";
            if (value) {
              // Waiting/placeholder text is not patient body: record it separately and keep
              // waiting for the actual answer node. This prevents a 0-second timer on "正在...".
              const waiting = /^(?:患者)?(?:正在|请稍候|请稍等|稍等|等待)/.test(value)
                || /^(?:正在)?(?:组织|生成|思考|处理)(?:回答|回复|中)?[.…。]*$/.test(value)
                || /^[.…·]{3,}$/.test(value);
              if (waiting) {
                window.__o10a.waitingTexts.push(value);
              } else if (window.__o10a.visibleT === null) {
                window.__o10a.visibleT = performance.now();
                window.__o10a.visibleText = value;
                requestAnimationFrame(() => requestAnimationFrame(() => {
                  window.__o10a.paintT = performance.now();
                }));
              }
            }
          }
        }
      }
    });
    window.__o10a.observer.observe(log, { childList: true, subtree: true });
  });
}

const postResponse = (page, sid) => page.waitForResponse((response) =>
  response.request().method() === "POST" && new URL(response.url()).pathname === `/api/sessions/${sid}/ask`, { timeout: threeTurns || mode === "nexent" ? 120000 : 30000 });
const clickSend = async (page, question) => {
  await page.getByLabel("问诊内容").fill(question);
  await page.getByRole("button", { name: "发送", exact: true }).click();
};
const resetHarness = (page) => page.evaluate(() => {
  window.__o10a.clickT = null;
  window.__o10a.postT = null;
  window.__o10a.visibleT = null;
  window.__o10a.paintT = null;
  window.__o10a.visibleText = null;
  window.__o10a.waitingTexts = [];
});
const readHarness = (page) => page.evaluate(() => ({ ...window.__o10a }));
const uiLatencyTitle = (page) => page.evaluate(() => {
  const spans = [...document.querySelectorAll(".panel-head .faint")];
  const s = spans.find((x) => (x.title || "").includes("应答"));
  return s ? s.title : null;
});
const waitPainted = (page) => page.waitForFunction(
  () => window.__o10a && window.__o10a.paintT !== null, null,
  { timeout: mode === "nexent" ? 65000 : 15000 });

function deltas(t, base = "clickT") {
  const out = {};
  if (t.clickT !== null) {
    out.click_to_response_ms = t.postT !== null ? +(t.postT - t.clickT).toFixed(2) : null;
    out.click_to_visible_ms = t.visibleT !== null ? +(t.visibleT - t.clickT).toFixed(2) : null;
    out.click_to_paint_ms = t.paintT !== null ? +(t.paintT - t.clickT).toFixed(2) : null;
  }
  out.response_to_visible_ms = (t.postT !== null && t.visibleT !== null) ? +(t.visibleT - t.postT).toFixed(2) : null;
  out.response_to_paint_ms = (t.postT !== null && t.paintT !== null) ? +(t.paintT - t.postT).toFixed(2) : null;
  return out;
}

async function measureAsk(page, sid, scenario, turnIndex, question, options = {}) {
  await resetHarness(page);
  const [response] = await Promise.all([postResponse(page, sid), clickSend(page, question)]);
  if (!response.ok()) throw new Error(`ask HTTP ${response.status()}`);
  const posted = await response.json();
  await waitPainted(page);
  let t = await readHarness(page);
  const uiTitle = await uiLatencyTitle(page);
  const saved = await detail(sid);
  const askEvents = saved.state.events.filter((e) => e.action === "ask");
  const savedEvent = askEvents.find((e) => e.event_id === posted.event.event_id);
  const savedCount = askEvents.filter((e) => e.request_id === posted.event.request_id).length;
  const answerMatches = t.visibleText === posted.event.result.answer;
  const savedMatches = !!savedEvent && savedEvent.result?.answer === posted.event.result.answer;
  // The complete answer may appear after the first patient node in a future streaming UI.
  // For the current insertion UI these timestamps coincide; the wait still records the
  // visible-complete instant rather than assuming response completion is visible completion.
  let completeT = t.visibleT;
  if (!answerMatches) {
    await page.waitForFunction((answer) => [...document.querySelectorAll(".dialog-log .turn.patient .text:not(.faint)")]
      .some((node) => node.textContent.trim() === answer), posted.event.result.answer, { timeout: 65000 });
    t = await readHarness(page);
    completeT = await page.evaluate(() => performance.now());
  }
  const savedVerifiedT = await page.evaluate(() => performance.now());
  const durations = deltas(t);
  durations.click_to_first_visible_ms = durations.click_to_visible_ms;
  durations.click_to_complete_visible_ms = completeT !== null && t.clickT !== null
    ? +(completeT - t.clickT).toFixed(2) : null;
  durations.click_to_saved_verified_ms = t.clickT !== null
    ? +(savedVerifiedT - t.clickT).toFixed(2) : null;
  const row = {
    scenario, session_id: sid, turn: turnIndex, question, request_id: posted.event.request_id, server_timing: posted.timing,
    timings: { clickT: t.clickT, postT: t.postT, visibleT: t.visibleT, paintT: t.paintT, completeT, savedVerifiedT },
    durations_ms: durations,
    ui_latency_title: uiTitle,
    posted_event: { event_id: posted.event.event_id, seq: posted.event.seq, answer: posted.event.result.answer, replayed: posted.timing?.replayed },
    posted_answer: posted.event.result.answer,
    visible_answer: t.visibleText,
    saved_answer: savedEvent?.result?.answer ?? null,
    saved_event_count: savedCount,
    saved_event_ids: askEvents.map((e) => e.event_id),
    saved_ask_count: askEvents.length,
    waiting_texts: t.waitingTexts || [],
    answer_matches_posted: answerMatches,
    saved_matches_posted: savedMatches,
    expected: options.expected ?? null,
    case: options.case ?? null,
    repetition: options.repetition ?? null,
    attempt_index: options.attempt_index ?? 1,
    retry_of: options.retry_of ?? null,
    attempt_label: options.attempt_label ?? null,
    replayed: !!posted.timing?.replayed,
  };
  check(scenario, `第 ${turnIndex} 轮显示回答与 POST 事件一致`, answerMatches, { visible: t.visibleText, posted: posted.event.result.answer });
  check(scenario, `第 ${turnIndex} 轮 POST 事件已在服务端保存且答案一致`, savedMatches && savedCount === 1,
    { event_id: posted.event.event_id, saved_answer: savedEvent?.result?.answer, saved_count: savedCount });
  if (options.expected !== undefined && options.expected !== null) {
    check(scenario, `第 ${turnIndex} 轮答案与冻结预期一致`, t.visibleText === options.expected,
      { visible: t.visibleText, expected: options.expected });
  }
  return row;
}

async function measureSingle() {
  const sid = await createSession();
  const { context, page } = await newPage();
  let feedbackRequests = 0;
  page.on("request", (request) => {
    if (new URL(request.url()).pathname.endsWith("/feedback")) feedbackRequests += 1;
  });
  try {
    await openTraining(page, sid);
    const before = mode === "fake" ? await fetch(`${stack.control}/__control`).then((response) => response.json()) : null;
    const row = await measureAsk(page, sid, "single", 1, "有高血压吗？");
    const after = mode === "fake" ? await fetch(`${stack.control}/__control`).then((response) => response.json()) : null;
    const adapterResponse = stack.control
      ? await fetch(`${stack.control}/__trace/${sid}`).then((response) => response.json())
      : null;
    const adapterTrace = adapterResponse?.trace ?? null;
    row.fake_control_before = before;
    row.fake_control_after = after;
    row.feedback_http_requests = feedbackRequests;
    row.adapter_trace = adapterResponse;
    row.missing_fields = [];
    if (!adapterTrace) row.missing_fields.push("adapter trace（当前 stack 未提供 __trace）");
    if (adapterTrace?.trusted_completion_ms == null) row.missing_fields.push("trusted_completion_ms");
    if (adapterTrace?.finalize_ms == null) row.missing_fields.push("finalize_ms");
    if (!adapterTrace?.boundaries?.length) row.missing_fields.push("MCP submit_fact_selection boundaries");
    row.clock_notes = {
      browser: "performance.now() 同一浏览器时钟",
      api: "API process time.monotonic()，request_entry 为 0",
      adapter: "adapter trace 的 first_event/trusted_completion/total 以 client run() 为 0",
      mcp: "turn_boundaries 为 MCP 进程 time.time() 墙钟，不能与浏览器/API monotonic 直接相减",
    };
    evidence.scenarios.single = [row];
    row.platform_run_counts = mode === "fake" ? after.roles : null;
    row.first_visible_within_5s = row.durations_ms.click_to_visible_ms <= 5000;
    check("single", "页面未请求反馈接口", feedbackRequests === 0, { feedbackRequests });
    if (mode === "fake") {
      check("single", "一次操作只启动一次病人模型运行",
        after.calls === 1 && after.roles.patient === 1 && before.calls === 0, { before, after });
      check("single", "反馈模型运行零次", after.roles.feedback === 0, { roles: after.roles });
    }
    check("single", "同一 request_id 可对上浏览器、API 和适配器 trace",
      !!row.request_id && adapterTrace?.request_id === row.request_id && row.server_timing?.stages,
      { request_id: row.request_id, adapter_request_id: adapterTrace?.request_id });
    check("single", "适配器 trace 与 MCP 提交边界可取",
      adapterTrace?.boundaries?.some((b) => b.semantic === "submit_fact_selection_committed" && b.request_id === row.request_id) && row.missing_fields.length === 0,
      { trusted_completion_ms: adapterTrace?.trusted_completion_ms, finalize_ms: adapterTrace?.finalize_ms,
        boundaries: adapterTrace?.boundaries });
  } finally { await context.close(); }
}

async function measureThreeTurns() {
  for (const [scenario, questions] of [
    ["first-session", ["有高血压吗？", "有糖尿病吗？"]],
    ["second-session", ["以前做过手术吗？"]],
  ]) {
    const sid = await createSession();
    const { context, page } = await newPage();
    const rows = evidence.scenarios[scenario] = [];
    let requestId = null;
    page.on("request", request => {
      if (request.method() === "POST" && new URL(request.url()).pathname === `/api/sessions/${sid}/ask`) {
        requestId = request.postDataJSON()?.request_id;
      }
    });
    try {
      await openTraining(page, sid);
      for (const question of questions) {
        requestId = null;
        const turn = rows.length + 1;
        try {
          const row = await measureAsk(page, sid, scenario, turn, question);
          check(scenario, `第 ${turn} 轮请求与保存的回答一致`, !!requestId && requestId === row.request_id && !row.posted_event.replayed);
          rows.push(row);
        } catch (err) {
          const timing = await readHarness(page);
          rows.push({ turn, question, request_id: requestId, error: err.message, durations_ms: deltas(timing),
            elapsed_ms: await page.evaluate(() => window.__o10a.clickT === null ? null : performance.now() - window.__o10a.clickT) });
          check(scenario, `第 ${turn} 轮失败`, false);
        }
      }
    } finally { await context.close(); }
  }
}

// Frozen synthetic case facts. Each first attempt must independently meet the five-second target.
async function measureAcceptance() {
  const cases = [
    ["CASE-001", [
      ["有高血压吗？", "有高血压10年。"],
      ["有糖尿病吗？", "有糖尿病5年。"],
      ["以前做过手术吗？", "没做过手术。"],
      ["当时在干什么？", "休息时突然发作。"],
    ]],
    ["CASE-002", [["有没有腹泻？", "排便基本正常，没有腹泻。"]]],
    ["CASE-003", [["有房颤吗？", "有房颤好几年。"]]],
    ["CASE-004", [["发热多少度，有没有寒战？", "最高体温39℃，有寒战。"]]],
    ["CASE-005", [["既往有糖尿病吗？", "确诊糖尿病3年。"]]],
  ];
  for (const [caseId, questions] of cases) {
    const sid = await createSession(caseId);
    const { context, page } = await newPage();
    const rows = evidence.scenarios[caseId] = [];
    try {
      await openTraining(page, sid);
      for (const [question, expected] of questions) {
        try {
          const row = await measureAsk(page, sid, caseId, rows.length + 1, question);
          rows.push(row);
          const { trace } = await fetch(`${stack.control}/__trace/${sid}`).then(r => r.json());
          row.adapter_trace = trace;
          row.expected = expected;
          check(caseId, question + " 病例答案", row.visible_answer === expected, row.visible_answer);
          check(caseId, question + " 五秒内可见", row.durations_ms.click_to_visible_ms <= 5000, row.durations_ms);
          const committed = trace?.boundaries?.some(b => b.request_id === row.request_id && b.semantic === "submit_fact_selection_committed");
          check(caseId, question + " 本轮提交", committed && trace.request_id === row.request_id && !row.posted_event.replayed);
          const replay = await api("POST", `/api/sessions/${sid}/ask`, { question, request_id: row.request_id });
          const events = (await detail(sid)).state.events.filter(e => e.request_id === row.request_id);
          check(caseId, question + " 重放及唯一持久答案", replay.data?.timing?.replayed === true &&
            replay.data.event.event_id === row.posted_event.event_id && events.length === 1 &&
            events[0].result.answer === expected);
        } catch (err) {
          if (rows.at(-1)?.question !== question) rows.push({ question, error: err.message });
          check(caseId, question + " 首次请求", false, err.message);
        }
      }
    } finally { await context.close(); }
  }
}

async function measureSimulatorReplay() {
  // --- scenario 1: first ask -------------------------------------------------------
  const firstSid = await createSession();
  const first = await newPage();
  const firstRows = [];
  try {
    await openTraining(first.page, firstSid);
    firstRows.push(await measureAsk(first.page, firstSid, "first-ask", 1, "有高血压吗"));
    evidence.scenarios["first-ask"] = firstRows;
  } finally { await first.context.close(); }

  // --- scenario 2: a later ask in the same session --------------------------------
  const laterSid = await createSession();
  const later = await newPage();
  const laterRows = [];
  try {
    await openTraining(later.page, laterSid);
    laterRows.push(await measureAsk(later.page, laterSid, "later-ask", 1, "有高血压吗"));
    laterRows.push(await measureAsk(later.page, laterSid, "later-ask", 2, "有糖尿病吗"));
    check("later-ask", "第二轮只新增一条问答且不覆盖第一轮",
      (await detail(laterSid)).state.events.filter((e) => e.action === "ask").length === 2);
    evidence.scenarios["later-ask"] = laterRows;
  } finally { await later.context.close(); }

  // --- scenario 3: one controlled failure, then retry -----------------------------
  const retrySid = await createSession();
  const retry = await newPage();
  const retryRows = [];
  try {
    await openTraining(retry.page, retrySid);
    await resetHarness(retry.page);
    let dropped = false;
    let firstSaved;
    // Forward the first POST to the server (so it is saved) but abort the browser's response,
    // reproducing a network-level failure that leaves the answer invisible on the first try.
    await retry.page.route(`**/api/sessions/${retrySid}/ask`, async (route) => {
      if (dropped) { await route.continue(); return; }
      dropped = true;
      const upstream = await retry.context.request.fetch(route.request().url(), {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Owner-Id": OWNER },
        data: route.request().postData(),
      });
      firstSaved = await upstream.json();
      await route.abort("failed");
    });
    await clickSend(retry.page, "有高血压吗");
    await retry.page.locator(".msg-bar.warn").waitFor({ timeout: 15000 });
    const failedT = await readHarness(retry.page);
    const failedUi = await uiLatencyTitle(retry.page);
    retryRows.push({
      scenario: "failure-retry", turn: "failure",
      question: "有高血压吗",
      timings: { clickT: failedT.clickT, postT: failedT.postT, visibleT: failedT.visibleT, paintT: failedT.paintT },
      durations_ms: deltas(failedT),
      ui_latency_title: failedUi,
      outcome: "no visible answer; unconfirmed error shown",
      saved_ask_count: (await detail(retrySid)).state.events.filter((e) => e.action === "ask").length,
    });
    check("failure-retry", "失败轮无可见回答且服务端已落一条", firstSaved && firstSaved.event && failedT.visibleT === null
      && (await detail(retrySid)).state.events.filter((e) => e.action === "ask").length === 1, { visibleT: failedT.visibleT });
    const firstClickT = failedT.clickT;

    // Retry the same unchanged question: the frontend reuses its request_id, so the server replays
    // the single saved event instead of writing a second one.
    await resetHarness(retry.page);
    const waitingPost = postResponse(retry.page, retrySid);
    await clickSend(retry.page, "有高血压吗");
    const replayed = await (await waitingPost).json();
    await waitPainted(retry.page);
    const retryT = await readHarness(retry.page);
    const retryUi = await uiLatencyTitle(retry.page);
    const saved = await detail(retrySid);
    const askEvents = saved.state.events.filter((e) => e.action === "ask");
    retryRows.push({
      scenario: "failure-retry", turn: "retry",
      question: "有高血压吗",
      timings: { clickT: retryT.clickT, postT: retryT.postT, visibleT: retryT.visibleT, paintT: retryT.paintT },
      durations_ms: deltas(retryT),
      total_wait_ms: (retryT.paintT !== null && firstClickT !== null) ? +(retryT.paintT - firstClickT).toFixed(2) : null,
      ui_latency_title: retryUi,
      posted_event: { event_id: replayed.event.event_id, seq: replayed.event.seq, answer: replayed.event.result.answer, replayed: replayed.timing?.replayed },
      visible_answer: retryT.visibleText,
      answer_matches_posted: retryT.visibleText === replayed.event.result.answer,
      saved_event_ids: askEvents.map((e) => e.event_id),
      saved_ask_count: askEvents.length,
    });
    check("failure-retry", "重试为已保存事件的重放", replayed.timing?.replayed === true && replayed.event.event_id === firstSaved.event.event_id);
    check("failure-retry", "重试后显示回答与事件一致", retryT.visibleText === replayed.event.result.answer);
    check("failure-retry", "失败+重试只落一条问答", askEvents.length === 1, askEvents.map((e) => e.event_id));
    evidence.scenarios["failure-retry"] = retryRows;
  } finally { await retry.context.close(); }

}

async function measureO10Batch() {
  const plan = JSON.parse(readFileSync(O10_PLAN, "utf8"));
  const batch = (plan.batches || {})[o10Batch];
  if (!batch) throw new Error(`plan has no batch ${o10Batch}`);
  const thresholds = plan.thresholds || {};
  const questionFilter = argValue("--question");
  const attemptLabel = argValue("--attempt-label") || "run-1";
  const retryOf = argValue("--retry-of") || null;
  let questions = batch.questions || [];
  if (questionFilter) {
    questions = questions.filter((row) => row.question.includes(questionFilter) || questionFilter.includes(row.question));
    if (!questions.length) throw new Error(`no frozen question matches --question ${questionFilter}`);
  }
  const byCase = new Map();
  for (const row of questions) {
    if (!byCase.has(row.case)) byCase.set(row.case, []);
    byCase.get(row.case).push(row);
  }
  const rows = [];
  for (let repetition = 1; repetition <= (batch.repetitions || 1); repetition += 1) {
    for (const [caseId, caseQuestions] of byCase) {
      const sid = await createSession(caseId);
      const { context, page } = await newPage();
      let activeRequestId = null;
      page.on("request", (request) => {
        if (request.method() === "POST" && new URL(request.url()).pathname === `/api/sessions/${sid}/ask`) {
          activeRequestId = request.postDataJSON()?.request_id || null;
        }
      });
      try {
        await openTraining(page, sid);
        for (let index = 0; index < caseQuestions.length; index += 1) {
          const frozen = caseQuestions[index];
          activeRequestId = null;
          try {
            const row = await measureAsk(page, sid, `o10:${o10Batch}:${repetition}`, index + 1,
              frozen.question, {
                expected: frozen.expected, case: caseId, repetition,
                attempt_index: 1, retry_of: retryOf, attempt_label: attemptLabel,
              });
            if (stack.control) {
              try {
                row.adapter_trace = await fetch(`${stack.control}/__trace/${sid}`)
                  .then((response) => response.json());
              } catch {
                row.adapter_trace = null;
              }
              const trace = row.adapter_trace?.trace;
              const committed = trace?.boundaries?.some((boundary) =>
                boundary.request_id === row.request_id
                && boundary.semantic === "submit_fact_selection_committed");
              check(`o10:${caseId}`, `${frozen.question} 真实平台提交回执`,
                !!trace && trace.request_id === row.request_id && !!committed,
                { request_id: row.request_id, trace_request_id: trace?.request_id,
                  boundaries: trace?.boundaries });
            }
            rows.push(row);
            check(`o10:${caseId}`, `${frozen.question} 首正文≤5秒`,
              Number.isFinite(row.durations_ms.click_to_first_visible_ms)
                && row.durations_ms.click_to_first_visible_ms <= Number(thresholds.first_visible_ms || 5000),
              row.durations_ms);
            const completionTimes = [row.durations_ms.click_to_complete_visible_ms,
              row.durations_ms.click_to_saved_verified_ms];
            check(`o10:${caseId}`, `${frozen.question} 完整回答并保存≤60秒`,
              completionTimes.every(Number.isFinite)
                && Math.max(...completionTimes) <= Number(thresholds.complete_response_ms || 60000),
              row.durations_ms);
            check(`o10:${caseId}`, `${frozen.question} 等待文字未计作正文`,
              !isWaitingText(row.visible_answer) && row.visible_answer === row.posted_answer,
              { visible: row.visible_answer, waiting_texts: row.waiting_texts });
          } catch (err) {
            const timing = await readHarness(page);
            const failedDetail = await detail(sid).catch(() => null);
            const failedEvents = failedDetail?.state?.events?.filter((event) => event.action === "ask") || [];
            const savedEvent = activeRequestId
              ? failedEvents.find((event) => event.request_id === activeRequestId) : null;
            let failedTrace = null;
            if (stack.control && activeRequestId) {
              try {
                failedTrace = await fetch(`${stack.control}/__turn_trace/${encodeURIComponent(activeRequestId)}`)
                  .then((response) => response.json());
              } catch {
                failedTrace = null;
              }
            }
            rows.push({
              case: caseId, session_id: sid, question: frozen.question, expected: frozen.expected,
              request_id: activeRequestId, event_id: savedEvent?.event_id || null,
              repetition, attempt_index: 1, retry_of: retryOf, attempt_label: attemptLabel,
              error: err.message, durations_ms: deltas(timing),
              visible_answer: timing.visibleText, posted_answer: null,
              saved_answer: savedEvent?.result?.answer ?? null,
              saved_event_count: activeRequestId
                ? failedEvents.filter((event) => event.request_id === activeRequestId).length : 0,
              waiting_texts: timing.waitingTexts || [], replayed: false,
              adapter_trace: failedTrace,
            });
            check(`o10:${caseId}`, `${frozen.question} 首次请求失败`, false, err.message);
          }
        }
      } finally {
        await context.close();
      }
    }
  }
  evidence.o10 = {
    batch: o10Batch,
    server_mode: mode,
    plan_sha256: createHash("sha256").update(readFileSync(O10_PLAN)).digest("hex"),
    plan_id: plan.plan_id,
    thresholds,
    model_id: O10_UNRECORDED,
    reasoning_effort: O10_UNRECORDED,
    historical: batch.historical || null,
    attempt_label: attemptLabel,
    retry_of: retryOf,
    question_filter: questionFilter || null,
    rows,
  };
  evidence.scenarios[o10Batch] = rows;
}

try {
  if (o10Batch) await measureO10Batch();
  else if (acceptance) await measureAcceptance();
  else if (single) await measureSingle();
  else if (threeTurns) await measureThreeTurns();
  else await measureSimulatorReplay();
} catch (error) {
  check("setup", error.message, false);
} finally {
  try { await browser.close(); } finally {
    if (mode === "nexent") stack.child.stdin.end();
    else if (mode === "fake" && stack.control) await fetch(`${stack.control}/__shutdown`, { method: "POST" }).catch(() => undefined);
    else stack.child.kill();
  }
}
check("browser", "无未捕获前端脚本错误", evidence.page_errors.length === 0, evidence.page_errors.slice(0, 3));
evidence.passed = evidence.checks.every((row) => row.ok);
writeFileSync(path.join(OUT, "run.json"), JSON.stringify(evidence, null, 2), "utf-8");
if (evidence.o10) {
  writeFileSync(path.join(OUT, "o10-rows.json"), JSON.stringify({
    ...evidence.o10, checks: evidence.checks, page_errors: evidence.page_errors,
    passed: evidence.passed, base_commit: evidence.base_commit, model_policy: evidence.model_policy,
  }, null, 2), "utf-8");
}
console.log(`${evidence.passed ? "ALL CHECKS PASSED" : "REGRESSION DETECTED"} -> ${path.join(OUT, "run.json")}`);
process.exitCode = evidence.passed ? 0 : 1;
