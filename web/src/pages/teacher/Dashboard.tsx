import { exportName } from "../../ui";
import { openReview } from "./reviewNavigation";
import { useEffect, useRef, useState } from "react";
import { ApiError, enc, get, getIdentity, request } from "../../api";
import { navigate } from "../../App";
import type { TodoEntry } from "../../types";
import { STAGES } from "../../types";
import { Bar, fmt, Loading, Msg, Panel, pct, useLoad } from "../../ui";

interface Training {
  assignment_id?: string; assignment_title?: string; assignment_archived?: boolean;
  score_total: number | null; score_max: number | null; review_pending: boolean;
  review: { revision: number; total_score: number; max_score: number } | null;
  session_id: string; summary_id: string; owner_id: string; username: string; display_name: string;
  public_id: string; case_version: number; title: string; sealed: boolean; question_count: number;
  history_domains: number; history_domains_total: number; score_status: string | null; score_ratio: number | null;
}
interface CaseRow {
  case_id: string; public_id: string; title: string; trainings: number; sealed: number; needs_review: number;
  average_ratio: number | null; stage_ratios: Record<string, number | null>;
  frequently_lost: { item_id: string; stage: string; description: string; attempts: number; lost: number; loss_rate: number }[];
}
export interface DashboardData { practice_progress?: {items: {stage:string; skill:string; students:number; pairs:number; before:number; after:number; improved:number}[]; incomparable:number}; overview: { trainings: number; students: number; sealed: number; needs_review: number; average_ratio: number | null }; cases: CaseRow[]; trainings: Training[]; notice: string; }
interface Budget {
  daily_turn_limit: number; turns_today: number | null; exceeded: boolean | null; notice: string;
}
interface Observability {
  ok: boolean; store_note?: string; budget_note?: string;
  budget?: Budget | null;
  stats: {
    turns_total: number; turns_today: number;
    by_case: Record<string, number>;
    tool_calls_total: number; tool_calls_failed: number; tool_calls_failure_rate: number | null;
    turn_completion: { measured_count: number; min_ms: number | null; median_ms: number | null; p95_ms: number | null; max_ms: number | null; p95_method: string };
    token_usage: string; cost: string;
  } | null;
}
interface ExportResult {
  ok: boolean; scope: string; record_count: number; records: unknown[]; notice: string;
}
const STATUS: Record<string, [string, string]> = { complete: ["已评分", "ok"], needs_review: ["待复核", "warn"], failed: ["评分失败", "bad"] };
const heat = (r: number | null | undefined) => r == null ? {} : { background: r >= 0.8 ? "var(--ok-soft)" : r >= 0.5 ? "var(--warn-soft)" : "var(--bad-soft)", color: r >= 0.8 ? "var(--ok)" : r >= 0.5 ? "var(--warn)" : "var(--bad)" };

const discussion: Record<string,string> = {
  病史采集: "请把漏问的线索改写成患者听得懂的一句话，说明哪种回答会改变判断。",
  检查选择: "哪项检查会改变下一步决策？报告回来前能做什么？",
  鉴别诊断: "各选一条支持和反对的证据，比较两个最容易混淆的诊断。",
  诊断: "当时有哪些证据已经取得？哪条新证据会让你修正判断？",
  治疗: "哪些处置需要立即做，如何复评效果？请说出一个替代方案。",
};
const KIND_ORDER: TodoEntry["kind"][] = ["appeal", "needs_review", "feedback_pending"];
const KIND_TAG: Record<TodoEntry["kind"], string> = {
  appeal: "学生异议", needs_review: "系统无法判定", feedback_pending: "反馈待发布",
};

import { workload } from "./workload";
export function Dashboard({ params }: { params: URLSearchParams }) {
  const classId = params.get("class_id") || "";
  const local = getIdentity()?.mode === "local";
  const { data: classes } = useLoad(() => local ? get<{ id: string; name: string }[]>("/api/teacher/classes") : Promise.resolve([]), [local]);
  const { data: todoResult, error: todoError, reload: reloadTodo } = useLoad(
    async () => ({ classId, value: await get<{ entries: TodoEntry[]; counts: Record<string, number>; notice: string }>(
      `/api/teacher/todo${classId ? `?class_id=${enc(classId)}` : ""}`) }), [classId]);
  const [kind, setKind] = useState("");
  const todo = todoResult?.classId === classId ? todoResult.value : null;
  const { data: loaded, error, reload } = useLoad(async () => ({ classId,
    value: await get<DashboardData>(`/api/teacher/dashboard${classId ? `?class_id=${enc(classId)}` : ""}`) }), [classId]);
  const data = loaded?.classId === classId ? loaded.value : null;
  const [obsCase, setObsCase] = useState("");
  const [obsFrom, setObsFrom] = useState("");
  const [obsTo, setObsTo] = useState("");
  const obsQuery = new URLSearchParams();
  if (obsCase) obsQuery.set("case_id", obsCase);
  if (obsFrom) obsQuery.set("date_from", obsFrom);
  if (obsTo) obsQuery.set("date_to", obsTo);
  const obsQs = obsQuery.toString();
  const { data: obsLoaded, error: obsError, reload: reloadObs } = useLoad(async () => ({ query: obsQs,
    value: await get<Observability>(`/api/teacher/observability${obsQs ? `?${obsQs}` : ""}`) }), [obsQs]);
  const obs = !obsError && obsLoaded?.query === obsQs ? obsLoaded.value : null;
  const [caseFilter, setCaseFilter] = useState("");
  const [scope, setScope] = useState<"all" | "sealed" | "pending">("all");
  const [copyState, setCopyState] = useState("");
  const [exporting, setExporting] = useState(false);
  const [exportResult, setExportResult] = useState<ExportResult | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const exportVersion = useRef(0);
  useEffect(() => {
    exportVersion.current++;
    setExportResult(null); setExportError(null); setExporting(false);
  }, [classId]);
  async function runExport() {
    const version = ++exportVersion.current;
    setExporting(true); setExportError(null); setExportResult(null);
    try {
      const data = await request<ExportResult>("POST", "/api/teacher/export", { class_id: classId || undefined });
      if (version === exportVersion.current) setExportResult(data);
    } catch (e) {
      if (version === exportVersion.current) setExportError(e instanceof ApiError ? e.message : "导出失败");
    } finally { if (version === exportVersion.current) setExporting(false); }
  }
  useEffect(() => setCopyState(""), [classId, caseFilter, data]);
  function downloadExport() {
    if (!exportResult) return;
    const blob = new Blob([JSON.stringify({ format: "teaching-deidentified-v1", notice: exportResult.notice,
      records: exportResult.records }, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = exportName("脱敏教学数据"); a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  if (!data || error) return <Loading error={error} onRetry={reload} />;
  const o = data.overview;
  const rows = data.trainings.filter((t) => (!caseFilter || t.public_id === caseFilter) &&
    (scope === "all" || (scope === "sealed" ? t.sealed : t.review_pending)));
  const pendingItems = (todo?.entries ?? []).filter(e=>!kind || e.kind===kind)
    .sort((a,b)=>KIND_ORDER.indexOf(a.kind)-KIND_ORDER.indexOf(b.kind));
  const lost = data.cases.filter(c=>!caseFilter || c.public_id===caseFilter).flatMap((c) => c.frequently_lost.map((i) => ({ ...i, public_id: c.public_id }))).sort((a, b) => b.loss_rate - a.loss_rate || b.lost - a.lost).slice(0, 8);
  const prompts = lost.map(i => i.public_id + " · " + i.stage + "：" + i.description +
    "（" + i.lost + "/" + i.attempts + " 次失分）。" + (discussion[i.stage] || "请结合当时的证据说明你的判断。"));
  return (
    <div className="stack-lg">
      <div className="page-title">
        <h1>学情统计</h1>
        <div className="row">
          {local && <select className="select" style={{ width: 200 }} value={classId} aria-label="班级"
            onChange={(e) => navigate(`/teacher/dashboard${e.target.value ? `?class_id=${enc(e.target.value)}` : ""}`)}>
            <option value="">全部自有班级</option>{(classes || []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>}
          <button className="btn" onClick={() => { reload(); reloadObs(); reloadTodo(); }}>刷新</button>
        </div>
      </div>
      {data.practice_progress && <details className="fold"><summary>同能力再练成效</summary><div className="stack">
        <p>仅统计同一学生已封存的配对目标项，按每对原始分得分率平均；不可比 {data.practice_progress.incomparable} 对。</p>
        {!data.practice_progress.items.length && <p>当前范围还没有可比较的再练记录。</p>}
        {data.practice_progress.items.map(item=><div key={item.stage+item.skill}>
          <b>{item.stage} · {item.skill}</b>　{item.students} 人，{item.pairs} 对，{pct(item.before)} → {pct(item.after)}，提升 {item.improved} 对
        </div>)}
      </div></details>}
      <div className="metric-grid teacher-overview-metrics">
        <button className={`metric-card ${scope === "all" ? "selected" : ""}`} aria-pressed={scope === "all"} onClick={() => setScope("all")}><span>训练总数</span><strong>{o.trainings}</strong><small>{o.students} 名学生参与</small></button>
        <button className={`metric-card ${scope === "sealed" ? "selected" : ""}`} aria-pressed={scope === "sealed"} onClick={() => setScope("sealed")}><span>已完成</span><strong>{o.sealed}</strong><small>已封存训练</small></button>
        <button className={`metric-card ${scope === "pending" ? "selected" : ""}`} aria-pressed={scope === "pending"} onClick={() => setScope("pending")}><span>待复核</span><strong>{o.needs_review}</strong><small>评分需要教师处理</small></button>
        <div className="metric-card"><span>平均得分率</span><strong className={o.average_ratio == null ? "no-data" : undefined}>{pct(o.average_ratio)}</strong><small>原始评分统计</small><div className="bar" style={{ marginTop: 8, width: "100%" }}><i style={{ width: `${(o.average_ratio || 0) * 100}%` }}/></div></div>
      </div>
      {lost.length > 0 && <Panel title="课堂讲评草稿">
        <button className="btn" onClick={() => {
          const content = lost.map(i=>({病例:i.public_id,环节:i.stage,复习重点:i.description,失分次数:i.lost,训练次数:i.attempts}));
          const link = document.createElement("a");
          link.href = URL.createObjectURL(new Blob([JSON.stringify(content,null,2)], {type:"application/json"}));
          link.download = exportName("课堂讲评草稿"); link.click();
          setTimeout(()=>URL.revokeObjectURL(link.href),1000);
        }}>批量导出讲评要点（{lost.length} 项）</button>
        <p className="small">按当前范围的失分率选取，含重复训练。请结合样本量和原始证据讲评。</p>
        {prompts.slice(0,3).map(line => <p key={line}>{line}</p>)}
        <button className="btn" onClick={async () => {
          try {
            await navigator.clipboard.writeText(prompts.join("\n\n"));
            setCopyState("已复制 " + prompts.length + " 条讨论题");
          } catch { setCopyState("浏览器未允许复制，请展开全文手动选择。"); }
        }}>复制讲评稿</button>
        <span role="status" className="small">{copyState}</span>
        <details className="fold"><summary>查看讲评全文</summary>{prompts.map(line => <p key={line}>{line}</p>)}</details>
      </Panel>}
      <Panel className="dashboard-queue" title="待办" actions={<>
        <span className="faint">{KIND_ORDER.map((k) => `${KIND_TAG[k]} ${todo?.counts?.[k] ?? 0}`).join("　")}</span>
        <select className="select" aria-label="待办类别" value={kind} onChange={e=>setKind(e.target.value)}>
          <option value="">全部 · 异议优先</option>{KIND_ORDER.map(k=><option key={k} value={k}>{KIND_TAG[k]}</option>)}
        </select>
        {local && <button className="btn" onClick={() => navigate("/teacher/todo")}>进入待办中心</button>}
        <button className="btn" onClick={() => reloadTodo()}>刷新待办</button></>}>
        {todoError ? <div className="empty">待办暂不可用　<button className="btn-link btn" onClick={() => reloadTodo()}>重试</button></div>
          : !todo ? <div className="empty">待办加载中…</div>
          : todo.entries.length === 0 ? <div className="empty">暂无待办：无学生异议、无待复核评分、无待发布反馈。</div>
          : !pendingItems.length ? <p>当前分类暂无待办。</p> : (
            <div className="table-wrap"><table className="table">
              <thead><tr><th>类型</th><th>学生</th><th>班级</th><th>病例</th><th>事项</th><th /></tr></thead>
              <tbody>{pendingItems.map((e) => (
                <tr key={e.kind + e.session_id}>
                  <td><span className={`tag ${e.kind === "appeal" ? "warn" : e.kind === "feedback_pending" ? "info" : ""}`}>{e.kind_label}</span></td>
                  <td>{e.display_name}<div className="faint mono">{e.username}</div></td>
                  <td>{e.class_name}</td>
                  <td>{e.public_id} <span className="faint">v{e.case_version}</span><div className="faint">{e.case_title}</div></td>
                  <td className="small" style={{ maxWidth: 420 }}>{e.detail}</td>
                  <td className="num" style={{ whiteSpace: "nowrap" }}>
                    {e.kind === "feedback_pending"
                      ? <button className="btn" onClick={() => navigate(openReview(e, "todo", classId))}>反馈复核</button>
                      : <button className="btn" onClick={() => navigate(openReview(e, "todo", classId))}>评分复核</button>}
                  </td>
                </tr>))}
            </tbody></table></div>)}
        <p className="faint" style={{ margin: "8px 0 0" }}>{todo?.notice}</p>
      </Panel>
      <Panel title="我的教学用时估算"><p>{workload()}</p><small>本机当前账号累计。仅计前台相邻操作间隔，超过一分钟不计；不作为考勤。</small></Panel>
      <Panel title="模型调用观测" flush>
        <div className="panel-body metrics-filters">
          <label className="field"><span>病例内部编号</span><input id="metrics-case-id" className="input" value={obsCase} aria-label="观测病例筛选"
            onChange={(e) => setObsCase(e.target.value)} /></label>
          <label className="field"><span>起始日期</span><input className="input" type="date" value={obsFrom} aria-label="观测起始日期" onChange={(e) => setObsFrom(e.target.value)} /></label>
          <label className="field"><span>结束日期</span><input className="input" type="date" value={obsTo} aria-label="观测结束日期" onChange={(e) => setObsTo(e.target.value)} /></label>
          <button className="btn" onClick={reloadObs}>刷新</button>
        </div>
        {obsError ? <div className="empty">统计暂不可用　<button className="btn-link btn" onClick={reloadObs}>重试</button></div>
          : !obs || !obs.stats ? <div className="empty">统计加载中…</div>
          : obs.stats.turns_total === 0 ? <div className="empty">筛选范围内暂无已记录的可信回合数据{obs.store_note ? `（${obs.store_note}）` : ""}</div>
          : <div className="panel-body" style={{ display: "flex", gap: 36, flexWrap: "wrap" }}>
              <div><div className="faint">记录回合数</div><div className="num" style={{ fontSize: 20, fontWeight: 600 }}>{obs.stats.turns_total}</div></div>
              <div><div className="faint">今日回合数</div><div className="num" style={{ fontSize: 20, fontWeight: 600 }}>{obs.stats.turns_today}</div></div>
              <div><div className="faint">工具调用失败率</div><div className="num" style={{ fontSize: 20, fontWeight: 600 }}>{obs.stats.tool_calls_failure_rate == null ? "暂无调用" : pct(obs.stats.tool_calls_failure_rate)}</div></div>
              <div><div className="faint">回合完成区间（中位 / P95）</div><div className="num" style={{ fontSize: 20, fontWeight: 600 }}>
                {obs.stats.turn_completion.median_ms == null ? "暂无数据" : `${(obs.stats.turn_completion.median_ms / 1000).toFixed(2)} 秒`}
                {obs.stats.turn_completion.p95_ms == null ? "" : ` / ${(obs.stats.turn_completion.p95_ms / 1000).toFixed(2)} 秒`}</div></div>
              <div><div className="faint">费用</div><div className="num" style={{ fontSize: 20, fontWeight: 600 }}>{obs.stats.cost === "unknown" ? "未知" : obs.stats.cost}</div></div>
            </div>}
        {obs && obs.budget && (
          <div style={{ padding: "10px 16px 0" }}>
            <Msg tone={obs.budget.exceeded == null ? "warn" : obs.budget.exceeded ? "bad" : "ok"}>
              {`自有班级每日预算 ${obs.budget.daily_turn_limit} 回合，今日已 ${obs.budget.turns_today == null ? "未知" : obs.budget.turns_today}`}
              {obs.budget.exceeded == null ? "：预算状态未知。" : obs.budget.exceeded ? "：已达预算上限，请注意调用量。" : "：未达上限。"}
            </Msg>
          </div>
        )}
        {obs && obs.budget_note && <div style={{ padding: "10px 16px 0" }}><Msg tone="warn">{obs.budget_note}</Msg></div>}
        <p className="faint" style={{ margin: "10px 16px 0" }}>仅统计当前教师班级内学生已记录的可信回合（Nexent 适配器路径）；筛选按病例内部编号与 UTC 日期。预算覆盖全部自有班级，不受病例、日期或上方班级筛选影响，按服务器本地自然日计数。适配器模式不代表真实供应商调用，预算按回合次数告警而非费用，token 用量与费用未知时显式标注。</p>
      </Panel>
      <Panel title="数据导出（去标识化）" flush>
        <div className="panel-body" style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
          <button className="btn btn-primary" disabled={exporting} onClick={runExport}>{exporting ? "导出中…" : (exportResult ? "重新导出" : "预览导出")}</button>
          {exportResult && <button className="btn" onClick={downloadExport}>下载 JSON</button>}
          <span className="faint">{local ? `范围：${classId ? "当前班级" : "全部自有班级"}` : "范围：全部自有班级"}</span>
        </div>
        {exportError && <div style={{ padding: "0 16px" }}><Msg tone="bad">{exportError}</Msg></div>}
        {exportResult && (
          <div style={{ padding: "0 16px 12px" }}>
            <p className="faint">已生成 {exportResult.record_count} 条去标识化记录。{exportResult.notice}</p>
            <p className="faint">保留字段：包内病例编号及版本、训练状态、相对事件顺序、模拟时间与原始工程评分。审计记录文件生成，不代表浏览器已保存下载。</p>
            <details><summary>查看字段与记录预览（最多 3 条）</summary>
              <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{JSON.stringify(exportResult.records.slice(0, 3), null, 2)}</pre>
            </details>
          </div>
        )}
      </Panel>
      {data.trainings.length === 0 ? <section className="panel"><div className="empty">暂无训练数据</div></section> : <>
        <div className="work">
          <Panel title="五环节得分率" flush>
            <div className="table-wrap"><table className="table">
              <thead><tr><th>病例</th><th className="num">提交/训练</th>{STAGES.map((s) => <th key={s} style={{ textAlign: "center" }}>{s}</th>)}<th className="num">总体</th></tr></thead>
              <tbody>{data.cases.map((c) => (
                <tr key={c.case_id}><td>{c.public_id}<div className="faint">{c.title}</div></td><td className="num">{c.sealed}/{c.trainings}</td>
                  {STAGES.map((s) => <td key={s}><div className="heat" style={heat(c.stage_ratios[s])}>{pct(c.stage_ratios[s])}</div></td>)}
                  <td className="num">{pct(c.average_ratio)}</td></tr>))}</tbody>
            </table></div>
          </Panel>
          <Panel title="高频失分项" flush>
            {lost.length === 0 ? <div className="empty">当前范围没有失分记录。</div> : <table className="table"><tbody>{lost.map((i) => (
              <tr key={i.public_id + i.item_id}><td><span className="faint">{i.public_id}　{i.stage}</span><div>{i.description}</div></td>
                <td style={{ width: 110 }}><Bar value={i.loss_rate} tone="bad" /><div className="faint num">{i.lost}/{i.attempts} 失分</div></td></tr>))}</tbody></table>}
          </Panel>
        </div>
        <Panel title={`训练明细（${rows.length}）`} flush actions={<>
          <select className="select" style={{ width: 140 }} value={caseFilter} onChange={(e) => setCaseFilter(e.target.value)} aria-label="病例">
            <option value="">全部病例</option>{data.cases.map((c) => <option key={c.public_id}>{c.public_id}</option>)}</select>
          {scope === "sealed" && <button className="btn btn-link" onClick={() => setScope("all")}>仅已完成 · 显示全部</button>}
          <label className="check"><input type="checkbox" checked={scope === "pending"} onChange={(e) => setScope(e.target.checked ? "pending" : "all")} />只看待复核</label></>}>
          <div className="table-wrap"><table className="table">
            <thead><tr><th>学生</th><th>病例与任务</th><th>训练编号</th><th className="num">提问</th><th className="num">问诊结构</th><th>状态</th><th>封存原分</th><th>教师裁定</th><th /></tr></thead>
            <tbody>{rows.map((t) => (
              <tr key={t.session_id}>
                <td>{t.display_name || t.username}<div className="faint mono">{t.username}</div></td>
                <td>{t.public_id} <span className="faint">v{t.case_version}</span>
                  <div className="faint">{t.assignment_id ? t.assignment_title || t.assignment_id : "自主练习"}{t.assignment_archived && "（已撤回）"}</div></td>
                <td className="mono">{t.summary_id}</td><td className="num">{t.question_count}</td>
                <td className="num">{t.history_domains}/{t.history_domains_total}</td>
                <td>{t.review ? <span className="status ok">已裁定</span> : t.sealed ? <span className={`status ${STATUS[t.score_status || ""]?.[1] || ""}`}>{STATUS[t.score_status || ""]?.[0] || "已提交"}</span> : <span className="status info">进行中</span>}</td>
                <td className="num">{t.score_total == null || t.score_max == null ? "暂无成绩" : <>
                  {fmt(t.score_total)}/{fmt(t.score_max)}<div className="faint">{pct(t.score_ratio)}</div></>}</td>
                <td className="num">{t.review ? <>{fmt(t.review.total_score)}/{fmt(t.review.max_score)}
                  <div className="faint">第 {t.review.revision} 版</div></> : "未裁定"}</td>
                <td className="num" style={{ whiteSpace: "nowrap" }}>
                  <button className="btn" disabled={!t.sealed || !t.score_status || t.score_status === "failed"} onClick={() => navigate(`/teacher/scores?owner=${enc(t.owner_id)}&session=${enc(t.session_id)}`)}>评分复核</button>{" "}
                  <button className="btn" disabled={!t.sealed} onClick={() => navigate(`/teacher/feedback?owner=${enc(t.owner_id)}&session=${enc(t.session_id)}`)}>反馈复核</button></td>
              </tr>))}</tbody>
          </table></div>
        </Panel>
        <p className="faint">{data.notice}</p>
      </>}
    </div>
  );
}
