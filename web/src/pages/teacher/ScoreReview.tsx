import { reviewReturn } from "./reviewNavigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, enc, get, mutate } from "../../api";
import { navigate } from "../../App";
import type { Appeal, AssessmentConditions, EffectiveConfig, ScoreSnapshot } from "../../types";
import { STAGES } from "../../types";
import { Pick, JsonView, Msg, Panel, fmt, useAction } from "../../ui";

export interface Digest { event_id: string; seq: number; action: string; sim_time: number; question?: string; answer?: string; exam?: string; [k: string]: unknown; }
interface TreatmentEvidence {
  处置: string; 已执行: boolean; 执行时间分: number | null;
  关联检查: string | null;
  相关已回报检查: { 检查: string; 结果: string; 回报时间分: number; event_id: string }[];
  封存时间分: number;
}
interface Record_ {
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

export const digestLabel = (e: Digest) => {
  const results = e.exam_results as { name: string }[] | undefined;
  if (e.question) return `#${e.seq}　${e.sim_time}分　问诊：${e.question}`;
  if (e.exam) return `#${e.seq}　${e.sim_time}分　检查：${e.exam}`;
  if (results && results.length) return `#${e.seq}　${e.sim_time}分　回报`;
  return `#${e.seq}　${e.sim_time}分　${e.action}`;
};

export function Lookup({ params, onLoad, title }: { params: URLSearchParams; onLoad: (owner: string, session: string) => void; title: string }) {
  const [owner, setOwner] = useState(params.get("owner") || "");
  const [session, setSession] = useState(params.get("session") || "");
  useEffect(() => { if (params.get("owner") && params.get("session")) onLoad(params.get("owner")!, params.get("session")!); }, []); // eslint-disable-line
  const submit = (e: FormEvent) => { e.preventDefault(); if (owner.trim() && session.trim()) onLoad(owner.trim(), session.trim()); };
  return <Panel title={title}><form className="row lookup-form" onSubmit={submit}>
    <label className="field grow"><span>学生账号编号</span><input className="input mono" value={owner} onChange={(e) => setOwner(e.target.value)} /></label>
    <label className="field grow"><span>训练编号</span><input className="input mono" value={session} onChange={(e) => setSession(e.target.value)} /></label>
    <button className="btn btn-primary" disabled={!owner.trim() || !session.trim()}>载入训练</button>
    <button type="button" className="btn" onClick={() => navigate("/teacher/todo")}>从待办选择</button>
  </form></Panel>;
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
      setSelectedItem(r.appeals.find(a => a.status === "pending")?.item_ids[0] || current.items[0]?.item_id || "");
      setReason(""); setConfirmed(false);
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
    setSelectedItem(itemId);
    setLocated({ itemId, eventId: ids[i] });
    requestAnimationFrame(() => document.getElementById(`ev-${ids[i]}`)?.scrollIntoView({ behavior: "smooth", block: "center" }));
  };
  const locatedIndex = (d: Decision) => located?.itemId === d.item_id ? d.evidence_event_ids.indexOf(located.eventId) : -1;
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
      throw e;
    }
    if (activeSession.current !== session) return;
    setSaved({ session_id: session, text: `已保存评分裁定第 ${result.revision} 版。${result.notice}` });
    const refreshed = await load(record.owner_id, session);
    if (activeSession.current !== session) return;
    if (refreshed === false) setSaved({ session_id: session, stale: true, text: `已保存评分裁定第 ${result.revision} 版，但页面刷新失败，请重新载入确认。` });
  });

  return <div className="stack-lg score-review-page">
    <div className="page-title"><div><h1>评分复核</h1><p className="page-subtitle">对照原始评分、真实事件与学生异议，形成独立教师裁定版本。</p></div><div className="row"><span className="tag">原始评分永久保留</span><button className="btn" onClick={() => navigate(reviewReturn(params))}>返回待办{params.get("class_id") ? "（保留班级）" : ""}</button></div></div>
    <Lookup params={params} onLoad={load} title="载入封存训练" />
    {error && <Msg tone="bad">{error}</Msg>}
    {saved && <Msg tone={saved.stale ? "warn" : "ok"}>{saved.text}</Msg>}
    {record && <>
      <section className="student-summary">
        <div className="summary-person"><span className="summary-avatar">{record.owner_id.slice(0, 1).toUpperCase()}</span><div><strong>学生 {record.owner_id}</strong><span>训练 {record.session_id.slice(0, 12)}</span></div></div>
        <div className="summary-case"><span>当前病例</span><strong>{record.case.public_id} · {record.case.title}</strong><small>版本 v{record.case.version} · 训练已封存</small></div>
        <div className="summary-score"><span>原规则分</span><strong>{fmt(record.original_score.total_score)}<small> / {fmt(record.original_score.max_score)}</small></strong></div>
        <div className="summary-score"><span>当前裁定</span><strong className="teal">{fmt(total)}<small> / {fmt(record.original_score.max_score)}</small></strong></div>
        <span className={`status ${record.appeals.some((a) => a.status === "pending") ? "warn" : "ok"}`}>{record.appeals.some((a) => a.status === "pending") ? "异议待处理" : `已有 ${record.current_revision} 版裁定`}</span>
      </section>
      <div className="review-workbench">
        <Panel title="五环节评分" flush className="rubric-navigation">
          <div className="stage-score-list">{STAGES.map((stage) => {
            const originals = record.original_score.items.filter((i) => i.stage === stage);
            const originalScore = originals.reduce((n, i) => n + i.score, 0);
            const maxScore = originals.reduce((n, i) => n + i.max_score, 0);
            const currentScore = decisions.filter((d) => originals.some((i) => i.item_id === d.item_id)).reduce((n, d) => n + Number(d.score || 0), 0);
            const active = original?.stage === stage;
            return <div className={`stage-score-group ${active ? "active" : ""}`} key={stage}>
              <button className="stage-score-head" onClick={() => { const first = originals[0]; if (first) setSelectedItem(first.item_id); }}><span><i/>{stage}</span><strong>{fmt(originalScore)}<small> / {fmt(maxScore)}</small></strong></button>
              <div className="stage-progress"><i style={{ width: `${maxScore ? Math.min(100, originalScore / maxScore * 100) : 0}%` }}/></div>
              {active && <div className="rubric-item-list">{originals.map((item) => <button key={item.item_id} className={item.item_id === selectedItem ? "selected" : ""} onClick={() => setSelectedItem(item.item_id)}><span>{descriptions[item.item_id] || item.item_id}</span><b>{item.score}/{item.max_score}</b></button>)}</div>}
              {active && <div className="stage-current">裁定 {fmt(currentScore)} / {fmt(maxScore)}</div>}
            </div>;
          })}</div>
          <div className="rubric-total"><span>原规则总分</span><strong>{fmt(record.original_score.total_score)}<small> / {fmt(record.original_score.max_score)}</small></strong></div>
        </Panel>

        <div className="review-evidence-column">
          <Panel title={original ? `${original.stage} · ${descriptions[original.item_id] || original.item_id}` : "评分项"} actions={original && <span className="tag">原分 {original.score} / {original.max_score}</span>}>
            {original && decision ? <div className="stack">
              <div className={`original-rationale ${original.hit ? "hit" : "miss"}`}><strong>{original.hit ? "系统判分依据" : "失分原因"}</strong><p>{original.reason || "未提供判分理由"}</p>{original.improvement && <span>改进建议：{original.improvement}</span>}</div>
              <div className="evidence-heading"><strong>原始事件证据</strong><span>{decision.evidence_event_ids.length} 条已引用</span></div>
              <div className="selected-evidence-list">{decision.evidence_event_ids.length ? decision.evidence_event_ids.map((id, index) => {
                const event = record.events.find((e) => e.event_id === id);
                if (!event) return null;
                return <button aria-label={`定位证据 ${index + 1}`} className={`evidence-snippet ${located?.eventId === id ? "active" : ""}`} key={id} onClick={() => locateEvidence(decision.item_id, decision.evidence_event_ids, index)}><span>事件 #{event.seq} · {event.sim_time} 分</span><strong>{event.question || event.exam || event.action}</strong>{event.answer && <p>患者：{event.answer}</p>}</button>;
              }) : <div className="empty">本项尚未引用证据。{!original.hit && "可查看封存前事件补充依据。"}<div><button className="btn" onClick={viewConsultation}>查看完整记录</button></div></div>}</div>
              {decision.evidence_event_ids.length > 1 && <div className="row"><button className="btn" onClick={() => locateEvidence(decision.item_id, decision.evidence_event_ids, locatedIndex(decision) - 1)}>上一条证据</button><button className="btn" onClick={() => locateEvidence(decision.item_id, decision.evidence_event_ids, locatedIndex(decision) + 1)}>下一条证据</button><span className="faint">{Math.max(1, locatedIndex(decision) + 1)} / {decision.evidence_event_ids.length}</span></div>}
            </div> : <div className="empty">请选择左侧评分项。</div>}
          </Panel>
          {record.appeals.length > 0 && <Panel title="学生异议" actions={<span className={`status ${record.appeals.some((a) => a.status === "pending") ? "warn" : "ok"}`}>{record.appeals.some((a) => a.status === "pending") ? "待处理" : "已处理"}</span>}>
            <div className="appeal-list">{record.appeals.map((appeal) => <article key={appeal.appeal_id}><div className="spread"><strong>异议 #{appeal.appeal_id}</strong><span className="faint">{appeal.item_ids.join("、")}</span></div><p>{appeal.message}</p>{appeal.resolved_revision != null && <p>已由第 {appeal.resolved_revision} 版裁定处理</p>}{appeal.evidence_event_ids.length > 0 && <button className="btn" onClick={() => locateEvidence(appeal.item_ids[0], appeal.evidence_event_ids, 0)}>定位学生证据</button>}</article>)}</div>
          </Panel>}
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
            <div className="stack sealed-events" id="sealed-events">{record.events.map((event) => <div key={event.event_id} id={`ev-${event.event_id}`} className={`event-row ${located?.eventId === event.event_id ? "ev-located" : ""}`}><strong>{digestLabel(event)}</strong>{event.answer && <p>答：{event.answer}</p>}{(event.exam_results as { name: string; result: string }[] | undefined)?.map((r) => <p key={r.name}>回报：{r.name}：{r.result}</p>)}{(event.clinical_updates as string[] | undefined)?.map((u) => <p className="warn-text" key={u}>{u}</p>)}</div>)}</div>
          </Panel>
        </div>

        <Panel title="教师裁定" actions={<span className="tag">v{record.current_revision + 1}</span>} className="decision-panel">
          {original && decision ? <div className="stack decision-form">
            <div className="decision-item-name"><span>当前评分项</span><strong>{descriptions[original.item_id] || original.item_id}</strong><small>{original.stage} · 原始得分 {original.score}/{original.max_score}</small></div>
            <label className="field"><span>裁定得分（0–{original.max_score}）</span><div className="score-input"><input className="input num" type="number" step={0.1} min={0} max={original.max_score} value={decision.score} onChange={(e) => update(selectedIndex, { score: Math.min(original.max_score, Math.max(0, Number(e.target.value))) })}/><span>/ {original.max_score}</span></div></label>
            <label className="field"><span>对学生可见说明</span><textarea className="textarea" maxLength={600} value={decision.reason} onChange={(e) => update(selectedIndex, { reason: e.target.value })} placeholder="说明得分依据与需要改进之处"/></label>
            <details className="fold"><summary>引用证据 {decision.evidence_event_ids.length} 条</summary><div><Pick label="选择封存前事件" items={events} value={decision.evidence_event_ids} onChange={(v) => update(selectedIndex, { evidence_event_ids: v })}/></div></details>
            {original.stage === "治疗" && record.treatment_evidence[original.item_id] && <div className="treatment-evidence"><strong>处置证据</strong><p>{record.treatment_evidence[original.item_id].已执行 ? `已执行「${record.treatment_evidence[original.item_id].处置}」` : `未见「${record.treatment_evidence[original.item_id].处置}」执行记录`}</p></div>}
            {original.stage === "治疗" && record.model_comments["治疗"] && <p className="faint">模型原评语：{record.model_comments["治疗"]}</p>}
            <div className="version-safety"><strong>独立版本保存</strong><p>保存后生成裁定 v{record.current_revision + 1}，不覆盖原始评分；分项说明对学生可见，请勿泄露参考诊断。</p></div>
            <label className="field"><span>整体裁定原因（仅教师可见）</span><textarea className="textarea" maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="说明本次裁定的整体依据"/></label>
            <label className="check"><input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)}/>我已逐项核对分数、封存前事件和适用量表</label>
            <button className="btn btn-primary btn-lg" disabled={!confirmed || !reason.trim() || busy !== null} onClick={save}>{busy ? "正在保存裁定…" : "保存评分裁定"}</button>
          </div> : <div className="empty">选择评分项后进行裁定。</div>}
        </Panel>
      </div>
      <div className="review-secondary">
        <Panel title="学生提交"><dl className="kv"><dt>诊断</dt><dd>{String((record.submissions.diagnosis as { diagnosis?: string } | null)?.diagnosis || "未提交")}</dd><dt>病历</dt><dd className="prewrap">{record.case_notes || "未填写"}</dd></dl></Panel>
        <div className="stack">
          {record.assessment_conditions && <details className="fold"><summary>考核条件与实际模型配置（开训时冻结）</summary><div><JsonView value={{ assessment: record.assessment_conditions, effective: record.effective_config }}/></div></details>}
          <details className="fold"><summary>历次裁定与原始数据（只读）</summary><div><JsonView value={{ reviews: record.reviews, submissions: record.submissions }}/></div></details>
        </div>
      </div>
    </>}
  </div>;
}
