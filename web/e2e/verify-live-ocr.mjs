import { readFile } from "node:fs/promises";
import path from "node:path";

export async function verifyLiveOcr(page, stack, ok, liveTeacher = false) {
  const owner = await readFile(path.join(stack.data, "owner.txt"), "utf8");
  const sid = "sid-panel-" + owner;
  const read = () => page.waitForResponse(r => r.request().method() === "GET" &&
    r.url().includes("/api/teacher/feedback/" + sid + "?")).then(r => r.json());
  const first = read();
  await page.goto(stack.base + "/#/teacher/feedback?owner=" + encodeURIComponent(owner) + "&session=" + sid);
  const before = await first;
  if (liveTeacher) {
    const panel = page.locator("section.panel").filter({has: page.getByLabel("语义检索教学依据")});
    await page.getByLabel("语义检索教学依据").fill("疑似急性冠脉综合征首份心电图检查");
    for (const [name, endpoint] of [["检索", "search"], ["重排", "rerank"]]) {
      const pending = page.waitForResponse(r => r.url().endsWith("/basis/" + endpoint), { timeout: 55000 });
      await panel.getByRole("button", {name, exact:true}).click();
      const result = await (await pending).json();
      const hit = result.results?.[0];
      ok(name + "命中心电图依据", result.available && (endpoint === "search" || result.reranked)
        && hit?.basis_id === "kb_ecg_first" && result.scope.case_version === before.case.version);
      if (hit) await panel.getByText((endpoint === "search" ? "" : "1. ") + hit.title, {exact:true}).waitFor();
    }
  }
  const image = await readFile(path.join(stack.data, "sheet.txt"), "ascii");
  const response = page.waitForResponse(r => r.url().endsWith("/ocr/draft"), {timeout:35000});
  await page.getByLabel("教学检查单图片").setInputFiles({
    name: "sheet.png", mimeType: "image/png", buffer: Buffer.from(image.split(",")[1], "base64")
  });
  const draft = await (await response).json();
  if (!draft.available) {
    await page.getByText(/OCR 服务暂时不可用/).waitFor();
    ok("识别失败未写入", !(await page.getByLabel(/复核原因与修改说明/).inputValue()) &&
      !(await page.getByLabel("教师校对稿").count()));
    ok("真实 OCR 返回可用草稿", false, draft.reason);
    return;
  }
  const edit = page.getByLabel("教师校对稿");
  await edit.waitFor();
  const raw = await edit.inputValue();
  const flat = raw.replace(/<[^>]*>|[|\s*_]/g, "");
  ok("原稿与响应一致", raw === draft.draft_text.replace(/\r\n?/g, "\n"));
  const rows = raw.replace(/氧合\s+饱和度/g, "氧合饱和度").split("\n")
    .map(line => line.replace(/^[ |]+|[ |]+$/g, "").split(/[|\t]/).map(cell => cell.trim()))
    .filter(([label]) => ["血糖", "血钾", "氧合饱和度", "心率"].includes(label));
  ok("检查单空栏和列位置保留", JSON.stringify(rows) === JSON.stringify([
    ["血糖", "5.7", "mmol/L"], ["血钾", "", "mmol/L"], ["氧合饱和度", "98", "%"], ["心率", "81", "次/分"]]));
  const fields = {glucose: flat.includes("血糖5.7mmol/L"), empty: flat.includes("血钾mmol/L"),
    wrapped: flat.includes("氧合饱和度98%"), pulse: flat.includes("心率81次/分")};
  ok("原始四字段完全匹配", /血糖5\.7mmol\/L.*血钾mmol\/L.*氧合饱和度98%.*心率81次\/分/.test(flat),
    JSON.stringify(fields));
  const reason = page.getByLabel(/复核原因与修改说明/);
  const corrected = "合成检查单：血糖 5.7 mmol/L；血钾留空；氧合饱和度 98%；心率 81 次/分";
  await edit.fill(corrected);
  ok("真实识别后未自动写入", !(await reason.inputValue()));
  await page.getByRole("button", {name:"确认校对并加入教师复核说明"}).click();
  const expected = "检查单（教师核对）：" + corrected;
  if (await reason.inputValue() !== expected) throw Error("draft mismatch");
  for (let i = 0; i < 5; i++) {
    await page.locator(".ddx").filter({has:page.locator("textarea")}).nth(i).locator("textarea").first().fill("合成训练复核。");
    await page.locator(".ddx").filter({has:page.locator("textarea")}).nth(i).locator("textarea").nth(1).fill("请按教学任务完成本环节。");
  }
  for (const box of await page.getByRole("checkbox", {name:"训练反馈的撰写原则"}).all())
    await box.check();
  if (liveTeacher) {
    const ecg = before.teaching_basis.find(b=>b.basis_id === "kb_ecg_first");
    const cite = page.getByRole("checkbox", {name:ecg.title}).first();
    ok("检索重排不自动引用", !(await cite.isChecked()));
    await cite.check();
  }
  const saved = page.waitForResponse(r => r.request().method() === "POST" && r.url().endsWith("/" + sid));
  await page.getByRole("button", {name:"保存反馈复核版本"}).click();
  const result = await saved;
  if (!result.ok()) throw Error("save status: " + result.status() + " " + (await result.json()).detail);
  await page.getByText(/已保存反馈复核第 1 版/).waitFor();
  const refreshed = read();
  await page.reload();
  const after = await refreshed;
  ok("刷新后唯一修订和校对稿一致", after.reviews.length === 1 && after.reviews[0].reason === expected);
  if (liveTeacher) ok("复核保留教师勾选的依据", after.reviews[0].items.some(i=>i.basis_ids.includes("kb_ecg_first")));
  ok("原分不变", !!before.score_snapshot && JSON.stringify(before.score_snapshot) === JSON.stringify(after.score_snapshot));
}
