// Opt-in browser check against the locally configured Nexent demo. Synthetic data only.
import assert from "node:assert/strict";
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync, appendFileSync } from "node:fs";
import { randomUUID } from "node:crypto";
import { resolve } from "node:path";

let base = "http://127.0.0.1:8000";
const arg = process.argv.indexOf("--api");
if(arg >= 0) base = process.argv[arg+1];
const health = await (await fetch(base + "/health")).json();
assert.equal(health.patient_adapter, "nexent");
assert.equal(health.patient_protocol, "single");
const plan = JSON.parse(readFileSync(new URL("../../evaluation/o10_latency_plan_20261209.json", import.meta.url)));
const batch = plan.batches["release-24"];
// Keep the December 9 text comparison available for longitudinal reporting.
if (process.argv.includes("--focused-history")) {
  const change = JSON.parse(readFileSync(new URL("../../evaluation/focused_latency_20261215.json", import.meta.url)));
  const matches = batch.questions.filter(q => q.case === change.case && q.question === change.question);
  assert.equal(matches.length, 1);
  assert.equal(matches[0].expected, change.previous);
  matches[0].expected = change.expected;
}
const out = resolve(process.argv[2]);
mkdirSync(out);
const ownerId = "demo-live-" + randomUUID().slice(0, 10);
const headers = { "X-Owner-Id": ownerId };
const browser = await chromium.launch({ channel: process.env.VOICE_BROWSER || "msedge" });
let passed = 0;
try {
  const viewport = {width: 1440, height: 900};
  const context = await browser.newContext({viewport, locale: "zh-CN",
    ...(process.env.RECORD_DEMO === "1" ? {recordVideo: {dir:out, size:viewport}} : {})});
  await context.addInitScript(ownerId => {
    sessionStorage.setItem("clinic.identity", JSON.stringify({mode:"demo", ownerId,
      user:{id:ownerId,username:"demo",display_name:"合成学生",role:"student"}}));
  }, ownerId);
  const page = await context.newPage();
  for (let repeat = 1; repeat <= batch.repetitions; repeat++) {
    let lastCase, url;
    for (const item of batch.questions) {
      if (lastCase !== item.case) {
        const resp = await fetch(base + "/api/sessions?case_id=" + item.case, {method:"POST", headers});
        assert.ok(resp.ok);
        const {session_id} = await resp.json();
        url = base + "/api/sessions/" + session_id;
        await page.goto(base + "/#/training/" + session_id);
        await page.getByLabel("问诊内容").waitFor();
        await page.waitForFunction(id => document.body.innerText.includes(id.slice(0,8)), session_id);
        lastCase = item.case;
      }
      const row = {...item, repeat, correct:false, saved:false};
      try {
        await page.getByLabel("问诊内容").fill(item.question);
        const button = page.getByRole("button",{name:"发送",exact:true});
        await button.evaluate(el => {
          const log = document.querySelector(".dialog-log");
          const selector = ".turn.patient .text:not(.faint)";
          const old = new Set(log.querySelectorAll(selector));
          window.answerObserver?.disconnect();
          el.addEventListener("click", () => {
            window.started = performance.now();
            window.reply = null;
            window.answerObserver = new MutationObserver(() => {
              for (const node of log.querySelectorAll(selector)) {
                const text = node.innerText.trim();
                if (/^(?:患者)?(?:正在|请稍候|请稍等|稍等|等待)|^[.…·]+$/.test(text)) continue;
                if (!old.has(node) && text && node.getClientRects().length) {
                  window.reply = {ms:performance.now()-window.started, text};
                  window.answerObserver.disconnect();
                  break;
                }
              }
            });
            window.answerObserver.observe(log,{childList:true,subtree:true,characterData:true});
          },{once:true,capture:true});
        });
        const [response] = await Promise.all([
          page.waitForResponse(r => r.url() === url+"/ask" && r.request().method()==="POST",{timeout:65000}),
          button.click()
        ]);
        row.http = response.status();
        assert.ok(response.ok());
        const answer = await response.json();
        row.server_ms = answer.timing?.api_ready_ms;
        row.platform_ms = answer.timing?.platform_ms;
        row.platform_first_event_ms = answer.timing?.platform_first_event_ms;
        row.trusted_completion_ms = answer.timing?.trusted_completion_ms;
        const stages = answer.timing?.stages;
        if (stages) {
          row.adapter_ms = stages.adapter_returned - stages.classified;
          row.workspace_retry_ms = stages.workspace_retry_ms;
          row.persist_ms = stages.saved - stages.validated;
        }
        await page.waitForFunction(() => window.reply, null, {timeout:65000});
        const visible = await page.evaluate(() => window.reply);
        row.first_ms = Math.round(visible.ms);
        row.visible = visible.text;
        row.correct = visible.text === item.expected && answer.answer === item.expected;
        const detail = await (await fetch(url,{headers})).json();
        const events = detail.state.events.filter(e=>e.request_id===answer.event.request_id);
        row.saved = events.length === 1 && events[0].result.answer === visible.text &&
          events[0].intent === item.question && !answer.timing?.replayed;
        row.verified_ms = await page.evaluate(()=>Math.round(performance.now()-window.started));
        if (row.first_ms <= plan.thresholds.first_visible_ms &&
            row.verified_ms <= plan.thresholds.complete_response_ms && row.saved && row.correct &&
            row.workspace_retry_ms == null) passed++;
      } catch (error) { row.failure = error.name; }
      appendFileSync(resolve(out,"results.jsonl"), JSON.stringify(row)+"\n");
      console.log(row.case,repeat,row.http,row.first_ms,row.correct,row.saved);
    }
  }
  await context.close();
} finally {await browser.close();}
assert.equal(passed, batch.questions.length * batch.repetitions);
