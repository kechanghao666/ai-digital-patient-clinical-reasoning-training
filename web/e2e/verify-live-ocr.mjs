import { readFile } from "node:fs/promises";
import path from "node:path";

export async function verifyLiveOcr(page, stack, ok) {
  const owner = await readFile(path.join(stack.data, "owner.txt"), "utf8");
  const sid = "sid-panel-" + owner;
  const read = () => page.waitForResponse(r => r.request().method() === "GET" &&
    r.url().includes("/api/teacher/feedback/" + sid + "?")).then(r => r.json());
  const first = read();
  await page.goto(stack.base + "/#/teacher/feedback?owner=" + encodeURIComponent(owner) + "&session=" + sid);
  const before = await first;
  const image = await readFile(path.join(stack.data, "sheet.txt"), "ascii");
  const response = page.waitForResponse(r => r.url().endsWith("/ocr/draft"));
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
  const saved = page.waitForResponse(r => r.request().method() === "POST" && r.url().endsWith("/" + sid));
  await page.getByRole("button", {name:"保存反馈复核版本"}).click();
  const result = await saved;
  if (!result.ok()) throw Error("save status: " + result.status() + " " + (await result.json()).detail);
  await page.getByText(/已保存反馈复核第 1 版/).waitFor();
  const refreshed = read();
  await page.reload();
  const after = await refreshed;
  ok("刷新后唯一修订和校对稿一致", after.reviews.length === 1 && after.reviews[0].reason === expected);
  ok("原分不变", !!before.score_snapshot && JSON.stringify(before.score_snapshot) === JSON.stringify(after.score_snapshot));
}
