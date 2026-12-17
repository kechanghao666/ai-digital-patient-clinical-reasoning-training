import { createPortal } from "react-dom";
import { Icon, type IconName } from "../../icons";
import type { DashboardData } from "./Dashboard";
import { reviewReturn } from "./reviewNavigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, enc, get, getIdentity, mutate } from "../../api";
import { navigate } from "../../App";
import type { Appeal, AssessmentConditions, EffectiveConfig, ScoreSnapshot } from "../../types";
import { ACTION } from "../PracticeComparison";
import { STAGES } from "../../types";
import { Pick, JsonView, Msg, Panel, fmt, useAction, useLoad } from "../../ui";

export interface Digest { event_id: string; seq: number; action: string; sim_time: number; question?: string; demeanor?: string; answer?: string; exam?: string; rationale?: string; review_reason?: string; exam_results?: { name: string; result: string }[]; [k: string]: unknown; }
interface TreatmentEvidence {
  处置: string; 已执行: boolean; 执行时间分: number | null;
  关联检查: string | null;
  相关已回报检查: { 检查: string; 结果: string; 回报时间分: number; event_id: string }[];
  封存时间分: number;
}
interface Record_ {
  display_name?: string; class_name?: string;
  session_id: string; owner_id: string; case: { title: string; public_id: string; version: number };
  original_score: ScoreSnapshot; reviews: { revision: number; snapshot: ScoreSnapshot; reason: string; teacher_id: string; created_at: string }[];
  current_revision: number; appeals: Appeal[];
  assessment_conditions?: AssessmentConditions; effective_config?: EffectiveConfig;
  events: Digest[]; rubric: { item_id: string; description: string; stage: string }[];
  submissions: Record<string, unknown>; case_notes: string; basis_coverage: { missing_clinical_stages: string[] };
  treatment_evidence: Record<string, TreatmentEvidence>; model_comments: Record<string, string>;
  decision_review?: {
    item_id: string; summary: string; exception: string; source: string; url: string;
    evidence: { event_id: string; seq: number; minute: number; label: string }[];
  } | null;
}
interface Decision { item_id: string; score: number; reason: string; evidence_event_ids: string[]; }

function ModelActivity({config}: {config: EffectiveConfig}) {
  const {patient, feedback} = config;
  function label(row: EffectiveConfig["feedback"] | EffectiveConfig["patient"]["requests"][number]) {
    const receipt = row.receipt;
    if (receipt) return "星火直连 · " + receipt.model + " · " + (receipt.effort === "none" ? "关闭推理" : receipt.effort)
      + " · " + receipt.elapsed_ms + " 毫秒" + (receipt.total_tokens == null ? "" : " · " + receipt.total_tokens + " tokens");
    if (row.source === "local_no_candidates") return "本地应答，未调用模型";
    if (row.source === "simulator" || row.source === "local_rules") return "本地模拟";
    if (row.source === "nexent" && row.real_platform) return "Nexent 平台回执";
    return "缺少可核对的回执";
  }
  return <details className="fold"><summary>问诊与反馈来源（问诊 {patient.request_count} 轮）</summary>
    <div className="stack">
      {patient.requests.map(r => <p key={r.event_id}>第 {r.seq} 条事件：{label(r)}</p>)}
      <p>教学反馈：{feedback.generated ? label(feedback) : "尚未生成"}</p>
      {feedback.receipt?.priority_stage && <p>模型建议优先讲评：{feedback.receipt.priority_stage}。各项分值来自封存成绩。</p>}
    </div>
  </details>;
}

export const digestLabel = (e: Digest) => {
  const results = e.exam_results;
  if (e.treatment_id) return `#${e.seq}　${e.sim_time}分　${e.executed ? "执行" : "计划"}：${e.treatment_name || "临床处置"}${e.rationale ? "：" + e.rationale : ""}`;
  if (e.question) return `#${e.seq}　${e.sim_time}分　问诊：${e.question}`;
  if (e.exam) return `#${e.seq}　${e.sim_time}分　检查：${e.exam}`;
  if (results && results.length) return `#${e.seq}　${e.sim_time}分　回报`;
  return `#${e.seq}　${e.sim_time}分　${ACTION[e.action] || "训练记录"}`;
};

function ReadyRecords({ forScore, choose }: {forScore: boolean; choose: (owner:string, session:string) => void}) {
  const { data, error, reload } = useLoad(() => get<DashboardData>("/api/teacher/dashboard"), []);
  if (!data) return error ? <button className="btn" onClick={reload}>重新加载可复核记录</button> : <p className="faint">正在查找封存训练…</p>;
  const records = data.trainings.filter(t => t.sealed && (!forScore || (t.score_status && t.score_status !== "failed")));
  return <section className="ready-records">
    <h3>{forScore ? "选择训练核对评分" : "选择训练核对反馈"}</h3>
    {!records.length ? <div className="empty empty-action">
      <Icon name={forScore ? "score" : "feedback"} size={36}/>
      <strong>暂无可复核的封存训练</strong>
      <span>{forScore ? "学生提交并生成评分后，可在这里选择训练、核对证据和处理异议。" : "学生提交训练后，可在这里查看反馈、校对内容并发布。"}</span>
      <button className="btn" onClick={() => navigate("/teacher/dashboard")}>查看训练进度</button>
    </div> : <div className="ready-list">
      {records.map(t => <button key={t.session_id} type="button" className="prep-row" onClick={() => choose(t.owner_id,t.session_id)}>
        <div><strong>{t.display_name || t.username} · {t.title}</strong><small>{t.public_id} · v{t.case_version} · {t.summary_id}</small></div>
        <b>载入</b><Icon name="chevron"/>
      </button>)}
    </div>}
  </section>;
}

export function Lookup({ params, onLoad, title, pick }: { pick?: "score" | "feedback"; params: URLSearchParams; onLoad: (owner: string, session: string) => void; title: string }) {
  const [owner, setOwner] = useState(params.get("owner") || "");
  const [session, setSession] = useState(params.get("session") || "");
  useEffect(() => { if (params.get("owner") && params.get("session")) onLoad(params.get("owner")!, params.get("session")!); }, []); // eslint-disable-line
  const submit = (e: FormEvent) => { e.preventDefault(); if (owner.trim() && session.trim()) onLoad(owner.trim(), session.trim()); };
  return <Panel title={title}><form className="row lookup-form" onSubmit={submit}>
    <label className="field grow"><span>学生账号编号</span><input className="input mono" value={owner} onChange={(e) => setOwner(e.target.value)} /></label>
    <label className="field grow"><span>训练编号</span><input className="input mono" value={session} onChange={(e) => setSession(e.target.value)} /></label>
    <button className="btn btn-primary" disabled={!owner.trim() || !session.trim()}>载入训练</button>
    <button type="button" className="btn" onClick={() => navigate(getIdentity()?.mode === "local" ? "/teacher/todo" : "/teacher/dashboard")}>从待办选择</button>
  </form>
  {pick && <ReadyRecords forScore={pick === "score"} choose={(id, sid) => {
    setOwner(id); setSession(sid); onLoad(id, sid);
  }}/>}
  </Panel>;
}

import { useWorkload } from "./workload";
export function ScoreReview({ params }: { params: URLSearchParams }) {
  const [record, setRecord] = useState<Record_ | null>(null);
  useWorkload("评分复核", !!record);
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [selectedItem, setSelectedItem] = useState("");
  const [reason, setReason] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<{ session_id: string; text: string; stale?: boolean } | null>(null);
  const [located, setLocated] = useState<{ itemId: string; eventId: string } | null>(null);
  const { busy, run } = useAction();
  const loadSeq = useRef(0);
  const activeSession = useRef<string | null>(null);

  const [editingScore, setEditingScore] = useState("");
  const [draftNotice, setDraftNotice] = useState("");
  const [conflict, setConflict] = useState(false);
  const [toolsHost, setToolsHost] = useState<HTMLElement | null>(null);
  useEffect(() => setToolsHost(document.getElementById("review-tools")), []);
  const [collapsed, setCollapsed] = useState(false);
  useEffect(() => {
    const show = (detail: string) => window.dispatchEvent(new CustomEvent("review:case", { detail }));
    show(record?.case.public_id || "");
    return () => { show(""); };
  }, [record]);
  const draftKey = (r: Record_) => JSON.stringify(["adjudication", getIdentity()?.user.id, r.owner_id, r.session_id,
    r.current_revision, r.appeals.find(a => a.status === "pending")?.appeal_id]);

  const load = async (owner: string, session: string): Promise<boolean | null> => {
    const seq = ++loadSeq.current;
    activeSession.current = session;
    setError(null);
    setSaved((cur) => (cur && cur.session_id === session ? cur : null));
    setRecord(null); setLocated(null);
    try {
      const r = await get<Record_>(`/api/teacher/scores/${enc(session)}?owner_id=${enc(owner)}`);
      if (seq !== loadSeq.current) return null;
      const current = r.reviews.length ? r.reviews[r.reviews.length - 1].snapshot : r.original_score;
      setRecord(r);
      setDecisions(current.items.map((i) => ({ item_id: i.item_id, score: i.score, reason: i.reason, evidence_event_ids: [...i.evidence_event_ids] })));
      setSelectedItem(r.appeals.find(a => a.status === "pending")?.item_ids[0] || r.appeals[r.appeals.length-1]?.item_ids[0] || current.items[0]?.item_id || "");
      setReason(""); setConfirmed(false); setConflict(false); setEditingScore(""); setDraftNotice(""); setCollapsed(false);
      try {
        const draft = JSON.parse(sessionStorage.getItem(draftKey(r)) || "null");
        if (draft && draft.decisions.length === current.items.length &&
            current.items.every((item, i) => item.item_id === draft.decisions[i]?.item_id)) {
          setDecisions(draft.decisions); setReason(draft.reason); setSelectedItem(draft.selectedItem);
          setDraftNotice("已恢复本标签页暂存的裁定，请核对后保存。");
        }
      } catch { setDraftNotice("暂存内容无法读取，已载入上次保存的评分。"); }
      return true;
    } catch (e) {
      if (seq !== loadSeq.current) return null;
      setError(e instanceof ApiError ? e.message : "载入失败");
      return false;
    }
  };
  const descriptions = Object.fromEntries((record?.rubric || []).map((r) => [r.item_id, r.description]));
  const events = (record?.events || []).map((e) => ({ id: e.event_id, label: digestLabel(e) }));
  const total = decisions.reduce((s, d) => s + (Number(d.score) || 0), 0);
  const update = (i: number, patch: Partial<Decision>) => setDecisions(decisions.map((d, j) => (j === i ? { ...d, ...patch } : d)));
  const selectedIndex = decisions.findIndex((d) => d.item_id === selectedItem);
  const decision = selectedIndex >= 0 ? decisions[selectedIndex] : null;
  const original = record?.original_score.items.find((i) => i.item_id === selectedItem) || null;
  const pathway = record?.decision_review;

  const locateEvidence = (itemId: string, ids: string[], index: number) => {
    if (!ids.length) return;
    const i = ((index % ids.length) + ids.length) % ids.length;
    setCollapsed(false); setSelectedItem(itemId);
    setLocated({ itemId, eventId: ids[i] });
    requestAnimationFrame(() => document.getElementById(`ev-${ids[i]}`)?.scrollIntoView({ behavior: "smooth", block: "center" }));
  };
  const viewConsultation = () => { setLocated(null); document.getElementById("sealed-events")?.scrollIntoView({ behavior: "smooth", block: "start" }); };
  const save = () => record && run("save", async () => {
    const session = record.session_id;
    let result: { revision: number; notice: string };
    try {
      result = await mutate<{ revision: number; notice: string }>(`score-review:${session}`, "POST", `/api/teacher/scores/${enc(session)}`, {
        owner_id: record.owner_id, appeal_id: record.appeals.find((a) => a.status === "pending")?.appeal_id,
        expected_revision: record.current_revision, reason, confirmed,
        items: decisions.map((d) => ({ ...d, score: Number(d.score) })),
      });
    } catch (e) {
      if (activeSession.current !== session) return;
      if (e instanceof ApiError && e.status === 409) setConflict(true);
      throw e;
    }
    if (activeSession.current !== session) return;
    try { sessionStorage.removeItem(draftKey(record)); } catch { /* storage disabled */ }
    window.dispatchEvent(new Event("review:saved"));
    setSaved({ session_id: session, text: `已保存评分裁定第 ${result.revision} 版。${result.notice}` });
    const refreshed = await load(record.owner_id, session);
    if (activeSession.current !== session) return;
    if (refreshed === false) setSaved({ session_id: session, stale: true, text: `已保存评分裁定第 ${result.revision} 版，但页面刷新失败，请重新载入确认。` });
  });

  const pending = record?.appeals.find(a => a.status === "pending");
  const queue = (record?.original_score.items || []).flatMap(item => {
    const disputed = pending?.item_ids.includes(item.item_id);
    const missing = item.score > 0 && !item.evidence_event_ids.some(id => events.some(e => e.id === id));
    const partial = item.score > 0 && item.score < item.max_score;
    const rank = disputed ? 0 : missing ? 1 : item.reason.includes("复核") ? 2 : partial ? 3 : item.score < item.max_score ? 4 : -1;
    return rank < 0 ? [] : [{ item, rank, label: ["学生异议", "得分缺少可定位证据", "需人工判断", "部分得分", "未得分"][rank] }];
  }).sort((a,b) => a.rank - b.rank);
  const back = () => navigate(reviewReturn(params));
  const stash = () => {
    if (!record) return;
    try {
      sessionStorage.setItem(draftKey(record), JSON.stringify({ decisions, selectedItem, reason }));
      back();
    } catch { setError("浏览器无法暂存，请保留此页并完成裁定。"); }
  };
  const adjust = (value: number) => {
    setEditingScore("");
    if (original) update(selectedIndex, { score: Math.min(original.max_score, Math.max(0, Math.round(value * 10) / 10)) });
  };
  const appeals = record?.appeals.filter(a => a.item_ids.includes(selectedItem)) || [];
  const disputed = pending?.item_ids.includes(selectedItem);
  const references = original?.evidence_event_ids || [];
  const lastRoute = selectedItem === "assess" && record?.events.slice().reverse().find(e =>
    references.includes(e.event_id) && typeof e.treatment_id === "string" && ["assess", "consult", "handoff"].includes(e.treatment_id)
    && record.treatment_evidence[e.treatment_id]?.已执行);
  const treatment = record?.treatment_evidence[lastRoute && typeof lastRoute.treatment_id === "string" ? lastRoute.treatment_id : selectedItem];
  const focusIds = references.length ? references : appeals.flatMap(a => a.evidence_event_ids);
  const evidence = record?.events.filter(e => focusIds.includes(e.event_id)) || [];
  const history = useRef<HTMLDetailsElement>(null);
  const lookup = <Lookup pick={record || params.has("session") ? undefined : "score"} params={params} onLoad={load} title="载入封存训练" />;
  return <div className="stack-lg score-review-page">
    <h1 className={record ? "sr-only" : ""}>评分复核</h1>
    {toolsHost && createPortal(<>
      {record && <button className="header-icon" aria-label="历次裁定" title="历次裁定" onClick={() => {
        if (history.current) { history.current.open = true; history.current.scrollIntoView({block:"center"}); }
      }}><Icon name="history"/></button>}
      {conflict && <button className="btn" onClick={() => record && load(record.owner_id, record.session_id)}>版本冲突 · 重新载入</button>}
      <button className="btn back-todo" aria-label={params.get("class_id") ? "返回待办（保留班级）" : "返回待办"} onClick={back}><Icon name="arrow"/>{params.get("class_id") ? "返回班级待办" : "返回待办"}</button>
    </>, toolsHost)}
    <details className={record ? "lookup-loaded fold" : "lookup-open"} open={!record}>
      <summary>查找其他封存训练</summary>{lookup}
    </details>
    {error && <Msg tone="bad">{error}</Msg>}
    {draftNotice && <Msg tone="warn">{draftNotice}</Msg>}
    {saved && <Msg tone={saved.stale ? "warn" : "ok"}>{saved.text}</Msg>}
    {record && <>
      <section className="case-strip" aria-label="封存训练摘要">
        <Fact icon="user" label="学生" value={record.display_name && record.display_name !== record.owner_id ? record.display_name : "学生 · " + record.owner_id.slice(0, 6)}/>
        <Fact icon="classes" label="班级" value={record.class_name || "未关联班级"}/>
        <Fact icon="tasks" label="病例" value={`${record.case.public_id} · v${record.case.version}`} title={record.case.title}/>
        <Fact icon="lock" label="训练状态" value="训练已封存"/>
        <Fact icon="chart" label="原规则分" value={`${fmt(record.original_score.total_score)}/${fmt(record.original_score.max_score)}`}/>
        <Fact icon="todo" label="当前待办" value={pending ? "异议待处理" : record.current_revision ? "已裁定" : "待复核"} warn={!!pending}/>
      </section>
      {record.events.some(e => e.review_reason) && <section className="review-focus">
        <strong>优先核实问答 · 区分漏答和漏问</strong>
        {record.events.filter(e => e.review_reason).map(e => <p key={e.event_id}>
          <button type="button" className="btn btn-sm" onClick={() => locateEvidence(selectedItem, [e.event_id], 0)}>
            第 {e.seq} 次 · {String(e.review_reason)}</button> {e.question} → {e.answer}
        </p>)}
      </section>}
      {queue.length > 0 && <details className="coach">
        <summary>重点复核 · {queue.length} 项（按原始评分与待处理异议筛选）</summary>
        {queue.map(({item, label}) => <button className="btn btn-sm" key={item.item_id}
          aria-pressed={item.item_id === selectedItem} onClick={() => {
            const ids = [...item.evidence_event_ids, ...(pending?.item_ids.includes(item.item_id) ? pending.evidence_event_ids : [])]
              .filter(id => events.some(e => e.id === id));
            if (ids.length) locateEvidence(item.item_id, ids, 0);
            else { setLocated(null); setCollapsed(false); setSelectedItem(item.item_id); }
          }}>{label} · {descriptions[item.item_id] || item.stage}（{fmt(item.score)}/{fmt(item.max_score)}）</button>)}
        <p className="small">讲评建议：{queue.slice(0, 3).map(({item}) => item.stage + "：" + (item.improvement || item.reason)).join(" ")}</p>
      </details>}
      <div className="adjudicate">
        <Panel className="stage-rail" title="五环节评分" actions={<Hint text="展开环节选择评分项。这里显示封存时的原规则分。"/>}>
          {STAGES.map((stage, index) => {
            const items = record.original_score.items.filter(item => item.stage === stage);
            const active = original?.stage === stage && !collapsed;
            const score = items.reduce((sum,i) => sum + i.score,0);
            const max = items.reduce((sum,i) => sum + i.max_score,0);
            return <section key={stage} className={active ? "open" : ""}>
              <button className="stage-toggle" aria-expanded={active} disabled={!items.length} onClick={() => {
                setCollapsed(active);
                if (original?.stage !== stage) setSelectedItem(items.find(i => pending?.item_ids.includes(i.item_id))?.item_id || items[0].item_id);
              }}><i>{index+1}</i>{stage}<b>{fmt(score)}/{fmt(max)}</b>{items.some(i => pending?.item_ids.includes(i.item_id)) && <em aria-label="含异议"/>}<Icon name="chevron"/></button>
              {active && items.map(item => <button className="criterion" key={item.item_id} aria-pressed={item.item_id === selectedItem}
                onClick={() => setSelectedItem(item.item_id)} title={`原始分 ${item.score}/${item.max_score}`}>{descriptions[item.item_id] || item.item_id}</button>)}
            </section>;
          })}
          <div className="summary-score">当前裁定合计 <strong className="teal">{fmt(total)} / {fmt(record.original_score.max_score)}</strong></div>
        </Panel>
        <Panel className="evidence-desk" title="评分项与原始证据" actions={<Hint text="原始判分与教师引用分别保留。选择事件可定位到完整记录。"/>}>
          {original && decision && <>
            <article className="reason-box">
              <div><i>{STAGES.findIndex(s => s === original.stage) + 1}</i><strong>{original.stage} · {descriptions[selectedItem] || selectedItem}</strong>
                <span>原始分</span><b>{fmt(original.score)}<small>/{fmt(original.max_score)}</small></b>
                {original.score < original.max_score && <em>失分点</em>}</div>
              <p>判分理由：{original.reason || "未提供判分理由"}</p>
              {original.improvement && <details><summary>改进建议</summary>{original.improvement}</details>}
            </article>
            <article className="source-box">
              <div className="spread"><h3><Icon name="feedback"/>{references.length || !evidence.length ? "原始证据" : "学生引用证据"}</h3>
                <span>证据定位 · {evidence.some(e => e.question) ? "问诊对话" : "训练记录"}</span></div>
              <div className="dialogue" key={selectedItem}>{evidence.map(e => <button key={e.event_id} onClick={() => locateEvidence(selectedItem,[e.event_id],0)} aria-label={`定位证据 ${e.seq}`}>
                <Speech event={e} text={e.question || e.exam || ACTION[e.action] || "训练记录"}/>
                {e.answer && <Speech patient event={e} text={e.answer}/>}
                {e.exam_results?.map(r =>
                  <span key={r.name} className="review-report">回报：{r.name} · {r.result}</span>)}
                {e.rationale && <span className="review-report">处置依据：{String(e.rationale)}</span>}
              </button>)}
              {!evidence.length && <p>本项没有引用封存前事件，可查阅完整记录。</p>}</div>
              <button className="btn context-btn" onClick={viewConsultation}><Icon name="search"/>查看完整问诊上下文</button>
            </article>
            {appeals.map(a => <Panel key={a.appeal_id} className="objection" title="学生异议" actions={<time>{new Date(a.created_at * 1000).toLocaleString("zh-CN",{month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit"})}</time>}>
              <p>{a.message}</p>
              {a.resolved_revision != null && <p>已由第 {a.resolved_revision} 版裁定处理</p>}
              {a.evidence_event_ids.map(id => {
                const ev = record.events.find(e => e.event_id === id);
                return ev && <div key={id} className="dispute-ref">关联证据： <button onClick={() => locateEvidence(selectedItem,[id],0)}>事件 #{ev.seq}</button> · 第 {ev.sim_time} 分钟
                  <blockquote>{ev.question || ev.exam || digestLabel(ev)} {ev.answer}</blockquote></div>;
              })}
              {a.evidence_event_ids.length > 0 && <button className="link-evidence" onClick={() => locateEvidence(selectedItem,a.evidence_event_ids,0)}>查看证据详情 ›</button>}
            </Panel>)}
            {pending && !disputed && <button className="btn" onClick={() => { setCollapsed(false); setSelectedItem(pending.item_ids[0]); }}>返回学生异议</button>}
          </>}
        </Panel>
        <Panel title="教师裁定" className="ruling" actions={<Hint text="保存整份评分会同时处理本次待办异议。暂存仅在当前浏览器标签页有效。"/>}>
          {original && decision && <fieldset className="decision-form" disabled={busy !== null}>
            <div className="points">裁定得分
              <button aria-label="减少一分" disabled={decision.score <= 0} onClick={() => adjust(decision.score-1)}>−</button>
              <span><input id="decision-points" aria-label="裁定得分" type="number" step={0.1} min={0} max={original.max_score} value={decision.score} onChange={e => adjust(Number(e.target.value))}/> / {original.max_score}</span>
              <button aria-label="增加一分" disabled={decision.score >= original.max_score} onClick={() => adjust(decision.score+1)}>＋</button>
            </div>
            <label>裁定结论<select className="input" value={editingScore === selectedItem ? "adjust" : decision.score === original.score ? "keep" : decision.score === original.max_score ? "full" : "adjust"}
              onChange={e => {
                setEditingScore("");
                if (e.target.value === "keep") adjust(original.score);
                else if (e.target.value === "full") adjust(original.max_score);
                else { setEditingScore(selectedItem); document.getElementById("decision-points")?.focus(); }
              }}>
              <option value="keep">维持原判</option>
              {original.score < original.max_score && <option value="full">{disputed ? "支持异议 · 调至满分" : "调至满分"}</option>}
              <option value="adjust">调整得分</option>
            </select></label>
            <label>对学生可见说明<div className="counted"><textarea className="textarea" maxLength={600} value={decision.reason} onChange={e => update(selectedIndex, { reason:e.target.value })}/><small>{decision.reason.length}/600</small></div></label>
            <label>内部复核备注（必填）<div className="counted"><textarea aria-label="整体裁定原因（仅教师可见）" className="textarea" maxLength={1000} value={reason} onChange={e => setReason(e.target.value)}/><small>{reason.length}/1000</small></div></label>
            <div className="safety"><Icon name="score"/>保存后生成裁定版本 v{record.current_revision + 1}，保留原始评分与证据。</div>
            <label className="check"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)}/>我已逐项核对分数、封存前事件和适用量表</label>
            {decisions.some(d => !d.reason.trim()) && <button className="btn" onClick={() => {
              setCollapsed(false); setSelectedItem(decisions.find(d => !d.reason.trim())!.item_id);
            }}>补填缺失的学生说明</button>}
            <div className="save-row"><button className="btn btn-primary" aria-label="保存评分裁定" disabled={!confirmed || !reason.trim() || decisions.some(d => !d.reason.trim()) || conflict} onClick={save}><Icon name="tasks"/>{busy ? "保存中…" : "保存裁定"}</button>
              <button className="btn" onClick={stash}>暂存并返回</button></div>
          </fieldset>}
        </Panel>
      </div>
      {original && decision && <div className="stack">
            <details className="fold"><summary>引用证据 {decision.evidence_event_ids.length} 条</summary><div><Pick label="选择封存前事件" items={events} value={decision.evidence_event_ids} onChange={(v) => update(selectedIndex, { evidence_event_ids: v })}/></div></details>
            {original.stage === "治疗" && treatment && <div className="treatment-evidence"><strong>处置证据</strong><p>{treatment.已执行 ? `已执行「${treatment.处置}」` : `未见「${treatment.处置}」执行记录`}</p></div>}
            {original.stage === "治疗" && record.events.filter(e=>e.rationale || e.treatment_id === "consult" || e.treatment_id === "handoff").map(e=><p key={e.event_id}>{digestLabel(e)}</p>)}
            {original.stage === "治疗" && record.model_comments["治疗"] && <p className="faint">模型原评语：{record.model_comments["治疗"]}</p>}
      </div>}
          {pathway && <Panel title="处置路径复核" actions={<span className="tag">教学参考 · 不自动改分</span>}>
            <div className="stack">
              <p>{pathway.summary}</p>
              <div className="row">{pathway.evidence.map(e => <button className="btn" key={e.event_id}
                onClick={() => locateEvidence(pathway.item_id, [e.event_id], 0)}>
                #{e.seq} · {e.minute} 分 · {e.label}
              </button>)}</div>
              <p>{pathway.exception}</p>
              <a href={pathway.url} target="_blank" rel="noopener noreferrer">查看依据：{pathway.source}</a>
            </div>
          </Panel>}
          <Panel title={`封存前事件（${record.events.length}）`} className="sealed-events-panel">
            <div className="stack sealed-events" id="sealed-events">{record.events.map((event) => <div key={event.event_id} id={`ev-${event.event_id}`} className={`event-row ${located?.eventId === event.event_id ? "ev-located" : ""}`}><strong>{digestLabel(event)}</strong>{event.answer && <p>答：{event.demeanor && <small className="patient-cue">{event.demeanor}</small>}{event.answer}</p>}{event.exam_results?.map((r) => <p key={r.name}>回报：{r.name}：{r.result}</p>)}{(event.clinical_updates as string[] | undefined)?.map((u) => <p className="warn-text" key={u}>{u}</p>)}</div>)}</div>
          </Panel>
      <div className="review-secondary">
        <Panel title="学生提交"><dl className="kv"><dt>诊断</dt><dd>{String((record.submissions.diagnosis as { diagnosis?: string } | null)?.diagnosis || "未提交")}</dd><dt>病历</dt><dd className="prewrap">{record.case_notes || "未填写"}</dd></dl></Panel>
        <div className="stack">
          {record.effective_config && <ModelActivity config={record.effective_config}/>}
          {record.assessment_conditions && <details className="fold"><summary>考核条件与实际模型配置（开训时冻结）</summary><div><JsonView value={{ assessment: record.assessment_conditions, effective: record.effective_config }}/></div></details>}
          <details ref={history} className="fold"><summary>历次裁定与原始数据（只读）</summary><div><JsonView value={{ reviews: record.reviews, submissions: record.submissions }}/></div></details>
        </div>
      </div>
    </>}
  </div>;
}

function Fact({ icon, label, value, title, warn }: {icon: IconName; label:string; value:string; title?:string; warn?:boolean}) {
  return <div className={warn ? "urgent" : ""} title={title || value}><Icon name={icon}/><div><span>{label}</span><strong>{value}</strong></div></div>;
}

function Hint({ text }: {text:string}) {
  return <details className="hint"><summary aria-label="查看说明">i</summary><p>{text}</p></details>;
}

function Speech({ event, text, patient }: {event:Digest; text:string; patient?:boolean}) {
  return <div className={patient ? "utterance patient" : "utterance"}><Icon name="user"/>
    <div>事件 #{event.seq} · 第 {event.sim_time} 分钟 · {patient ? "数字病人" : event.question ? "学生" : "训练事件"}
      <p>{text}</p></div></div>;
}
