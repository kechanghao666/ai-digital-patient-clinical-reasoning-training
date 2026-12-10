import { useMemo, useState } from "react";
import { enc, get, getOptional, mutate, type Identity } from "../api";
import { navigate } from "../App";
import type { Appeal, CaseSummary, Coverage, ScoreSnapshot, SessionDetail, SessionSummary, TrainingEvent } from "../types";
import { STAGES } from "../types";
import { Bar, fmt, Loading, Msg, Panel, Pick, toneFor, useAction, useLoad } from "../ui";

interface Feedback {
  source: string; review_status: string; notice: string; review_revision?: number;
  items: { stage: string; comment: string; improvement?: string; basis_ids: string[] }[];
  teaching_basis: { basis_id: string; title: string; sources: string[]; revision: number | null }[];
  basis_provenance?: string; basis_coverage?: { missing_clinical_stages?: string[] };
}
interface Adjudication { revision: number; reviewed_score: ScoreSnapshot; notice: string; }

// 失分 → 再练：后端按能力依据（同名量表项/同病史域+共同学习目标）给出的配对或缺口。
interface PracticePair {
  public_id: string; version: number; title: string; chief_complaint: string; review_status: string;
  matched_item: { item_id: string; stage: string; description: string; max_score: number };
  match_reason: string; match_evidence: string;
}
interface PracticeTarget {
  item_id: string; stage: string; description: string; lost_points: number;
  reason: string; pair: PracticePair | null;
}
interface PracticeTargets { targets: PracticeTarget[]; notice: string; }

// 两次训练对照：可比项与不可比项分列，教师裁定版本各自标注。
interface ComparisonRow {
  item_id: string; other_item_id?: string; stage: string; description: string;
  current_score: number; current_max: number; other_score?: number; other_max?: number;
  side?: "other"; current_reviewed?: number; other_reviewed?: number;
  current_evidence?: {seq: number; action: string; question?: string}[];
  other_evidence?: {seq: number; action: string; question?: string}[];
  reason?: string;
}
interface PracticeComparison {
  current: { case: CaseSummary; session_id: string; total: number; max: number; adjudication_revision: number };
  other: { case: CaseSummary; session_id: string; total: number; max: number; adjudication_revision: number };
  comparable_items: ComparisonRow[]; not_comparable_items: ComparisonRow[]; notice: string;
}

// 反馈发布状态：学生对“已封存 / 反馈待复核 / 教师已发布”的区分。
const FEEDBACK_STATUS: Record<string, [string, string]> = {
  none: ["已提交·反馈未生成", ""],
  pending_teacher_review: ["反馈待教师复核", "warn"],
  teacher_reviewed: ["教师已发布反馈", "ok"],
  local_rules: ["系统规则反馈", "info"],
};

export function Review({ data, identity }: { data: SessionDetail; identity: Identity }) {
  const sid = data.state.session_id;
  const base = `/api/sessions/${enc(sid)}`;
  const { data: loaded, error, reload } = useLoad(async () => {
    const [score, adjudication, feedback] = await Promise.all([
      get<ScoreSnapshot>(`${base}/score`), getOptional<Adjudication>(`${base}/score-review`),
      getOptional<Feedback>(`${base}/feedback`).catch(() => null),
    ]);
    return { score, adjudication, feedback };
  }, [sid]);
  const { data: appealsData, error: appealError, reload: reloadAppeals } = useLoad(
    () => get<{ appeals: Appeal[] }>(`${base}/appeals`), [sid]);

  const { data: trainings, error: historyError, reload: reloadHistory } = useLoad(() => get<SessionSummary[]>("/api/sessions"), [sid]);
  const { data: practice, error: targetError, reload: reloadTargets } = useLoad(
    () => get<PracticeTargets>(`${base}/practice-targets`), [sid]);
  const [comparison, setComparison] = useState<PracticeComparison | null>(null);
  const [selected, setSelected] = useState("");
  const origin = trainings?.find((s) => s.session_id === sid)?.practice_origin;
  const children = trainings?.filter((s) => s.practice_origin === sid && s.sealed) || [];
  const candidateOther = children.find((s) => s.session_id === selected) || children[0];
  const { busy, run } = useAction();
  const [generated, setGenerated] = useState<Feedback | null>(null);
  const [appealFor, setAppealFor] = useState<string | null>(null);
  const [appealText, setAppealText] = useState("");
  const [appealEvents, setAppealEvents] = useState<string[]>([]);
  if (!loaded) return <Loading error={error} onRetry={reload} />;
  const { score, adjudication } = loaded;
  const feedback = generated || loaded.feedback;
  const appeals = appealsData?.appeals || [];
  const pendingAppeal = appeals.some((a) => a.status === "pending");
  const feedbackKey = feedback
    ? (feedback.source === "nexent" ? "pending_teacher_review"
      : feedback.source === "teacher_review" ? "teacher_reviewed" : "local_rules")
    : "none";
  const [feedbackLabel, feedbackTone] = FEEDBACK_STATUS[feedbackKey] || FEEDBACK_STATUS.none;
  const stages = STAGES.map((stage) => {
    const items = score.items.filter((i) => i.stage === stage);
    const got = items.reduce((s, i) => s + i.score, 0), max = items.reduce((s, i) => s + i.max_score, 0);
    return { stage, got, max, ratio: max ? got / max : null };
  });
  const coverage = data.history_coverage;
  const evidenceOptions = data.state.events.slice(0, data.state.seal_seq ?? undefined)
    .map((e) => ({
      id: e.event_id,
      label: e.action === "ask"
        ? `#${e.seq} 问：${e.intent || ""}`
        : `#${e.seq} ${e.action === "order_exam" ? "开单" : (e.result.exam_results || []).length ? "回报" : "记录"}`,
    }));
  const lost = score.items.filter((i) => i.score < i.max_score);
  // 优先练习目标：改由后端 practice-targets 按能力依据给出配对或缺口（见下方面板）。
  const submitAppeal = () => appealFor && run("appeal", async () => {
    await mutate(`${sid}:appeal`, "POST", `${base}/appeal`, {
      item_ids: [appealFor], message: appealText.trim(), evidence_event_ids: appealEvents,
    });
    setAppealFor(null); setAppealText(""); setAppealEvents([]);
    await reloadAppeals();
  }, "异议已提交给教师，教师裁定后在本页显示结论");
  return (
    <div className="stack">
      <Panel title="临床思维评分" actions={score.status === "needs_review" ? <span className="status warn">部分项目待教师复核</span> : score.status === "failed" ? <span className="status bad">评分失败</span> : <span className="status ok">已评分</span>}>
        <div className="score-top">
          <div className="score-total"><b>{fmt(score.total_score)}</b> <span>/ {fmt(score.max_score)}</span>
            <div className="faint">规则评分{adjudication ? `　教师裁定 ${fmt(adjudication.reviewed_score.total_score)}` : ""}</div></div>
          <div>{stages.filter((s) => s.max > 0).map((s) => (
            <div key={s.stage} className="stage"><span>{s.stage}</span><Bar value={s.ratio || 0} tone={toneFor(s.ratio)} /><span className="num faint" style={{ textAlign: "right" }}>{fmt(s.got)} / {fmt(s.max)}</span></div>))}</div>
        </div>
      </Panel>
      <Panel title="扣分点与改进建议" actions={<span className={`status ${feedbackTone}`}>{feedbackLabel}</span>} flush>
        <div className="table-wrap"><table className="table">
          <thead><tr><th>环节</th><th className="num">得分</th><th>说明</th><th>改进建议</th><th /></tr></thead>
          <tbody>{lost.map((i) => (
            <tr key={i.item_id}>
              <td style={{ whiteSpace: "nowrap" }}>{i.stage}</td>
              <td className="num"><span className={`status ${i.score >= i.max_score ? "ok" : i.score > 0 ? "warn" : "bad"}`}>{fmt(i.score)}/{fmt(i.max_score)}</span></td>
              <td>{i.reason}</td><td className="muted">{i.improvement || "—"}</td>
              <td className="num" style={{ whiteSpace: "nowrap" }}>
                <button className="btn" disabled={busy !== null || !appealsData || pendingAppeal || appealFor !== null}
                  onClick={() => { setAppealFor(i.item_id); setAppealText(""); setAppealEvents([...i.evidence_event_ids]); }}>提异议</button>
              </td>
            </tr>))}
          {lost.length === 0 && <tr><td colSpan={5} className="muted">本项训练无失分项。</td></tr>}
        </tbody></table></div>
        {appealFor && (
          <div className="stack" style={{ padding: "10px 16px" }}>
            <div className="spread"><b>对失分项 {appealFor} 提出异议</b>
              <button className="btn" onClick={() => setAppealFor(null)}>取消</button></div>
            <label className="field"><span>异议说明（教师复核时可见）</span>
              <textarea className="textarea" style={{ minHeight: 90 }} maxLength={1000} value={appealText}
                onChange={(e) => setAppealText(e.target.value)}
                placeholder="例如：我分两轮询问了气短和呼吸困难，请老师核对封存前的问答记录。" /></label>
            <Pick label="引用证据（封存范围内的训练记录）" items={evidenceOptions} value={appealEvents}
              onChange={setAppealEvents} disabled={false} />
            <div className="row">
              <button className="btn btn-primary" disabled={busy !== null || !appealText.trim()}
                onClick={submitAppeal}>提交异议</button>
              <span className="faint">提交后原封存评分保持不变；教师裁定后在本页显示结论。</span>
            </div>
          </div>
        )}
        {pendingAppeal && <div style={{ padding: "0 16px 10px" }}><Msg tone="warn">
          已有待教师处理的异议（见下方「我的异议」），教师裁定前不能再提交新的异议。</Msg></div>}
      </Panel>
      {appealError && <Loading error={appealError} onRetry={reloadAppeals} />}
      {appeals.length > 0 && (
        <Panel title="我的异议" flush>
          <div className="table-wrap"><table className="table">
            <thead><tr><th className="num">#</th><th>涉及评分项</th><th>异议说明</th><th>证据</th><th>状态</th></tr></thead>
            <tbody>{appeals.map((a) => (
              <tr key={a.appeal_id}>
                <td className="num">{a.appeal_id}</td>
                <td className="mono">{a.item_ids.join("、")}</td>
                <td>{a.message}</td>
                <td className="num">{a.evidence_event_ids.length} 条</td>
                <td>{a.status === "resolved"
                  ? <><span className="status ok">已由教师裁定第 {a.resolved_revision} 版处理</span>
                      {a.decisions?.map((d) => <div key={d.item_id}>{d.item_id} {fmt(d.score)}/{fmt(d.max_score)}　{d.reason}</div>)}</>
                  : <span className="status warn">待教师处理</span>}</td>
              </tr>))}
          </tbody></table></div>
        </Panel>
      )}
      <div className="work half">
        <Panel title={`问诊结构 ${coverage.covered}/${coverage.total}`}>
          <div className="stack small">
            <div>{coverage.domains.map((d) => <span key={d.domain} style={{ marginRight: 12, color: d.asked ? "var(--ok)" : "var(--ink-3)" }}>{d.asked ? "✓" : "○"} {d.label}</span>)}</div>
            <div className="muted">现病史：{coverage.hpi_elements.map((e) => `${e.asked ? "✓" : "○"}${e.label}`).join("  ")}</div>
            {(coverage as Coverage & { hint_denied?: boolean; notice?: string }).hint_denied && (
              <div className="faint">正式考核口径：本训练开训时已关闭问诊结构提示（服务端执行）。</div>
            )}
            {!coverage.domains.some(d => !d.asked) && <div className="faint">各问诊结构域均已覆盖。</div>}
            {coverage.domains.filter((d) => !d.asked).map((d) => <div key={d.domain}><b style={{ fontWeight: 600 }}>{d.label}</b>：<span className="muted">{d.hint}</span></div>)}
          </div>
        </Panel>
        <Panel title="教师裁定">
          {adjudication ? (
            <div className="stack small">
              <div>第 {adjudication.revision} 版：{fmt(adjudication.reviewed_score.total_score)} / {fmt(adjudication.reviewed_score.max_score)}（原规则评分保留）</div>
              {adjudication.reviewed_score.items.map((i) => <div key={i.item_id}><b style={{ fontWeight: 600 }}>{i.stage}</b> {fmt(i.score)}/{fmt(i.max_score)} <span className="muted">{i.reason}</span></div>)}
            </div>
          ) : <p className="small muted">暂无。可在上方失分项直接「提异议」，教师会在待办中看到并复核。</p>}
          <details className="fold" style={{ marginTop: 10 }}><summary>复核所需信息</summary>
            <div className="mono small">账号：{identity.user.username}<br />账号编号：{identity.user.id}<br />训练编号：{sid}</div></details>
        </Panel>
      </div>
      {data.assessment && data.assessment.recorded && (
        <Panel title="本次考核条件（开训时冻结）" actions={<span className="faint">{data.assessment.hint_policy_label}</span>}>
          <div className="stack small">
            <div>病例：<b>{data.assessment.case.public_id} v{data.assessment.case.version}</b>（{data.assessment.case.title}）
              {data.assessment.assignment.id && <span className="faint">　任务：{data.assessment.assignment.title}</span>}</div>
            <div className="faint">量表指纹 {data.assessment.rubric_fingerprint}</div>
            <div className="faint">
              模型（开训选定）：{data.assessment.model.mode}
              {data.assessment.model.patient_agent_name ? ` · ${data.assessment.model.patient_agent_name}` : ""}
              {data.assessment.model.feedback_agent_name ? ` · ${data.assessment.model.feedback_agent_name}` : ""}
            </div>
          </div>
        </Panel>
      )}
      {data.assessment && !data.assessment.recorded && (
        <Panel title="考核条件" actions={<span className="status warn">当时未记录</span>}>
          <p className="small muted">本训练开早于考核条件记录：任务、量表指纹与当时模型均显示「当时未记录」；
            不会用今天的默认配置补写历史。原分与封存事件保持原样。</p>
        </Panel>
      )}
      {(() => {
        // 优先练习目标改由后端按能力依据给出配对或缺口；旧的纯亚专科匹配已废弃。
        if (!practice) return <Loading error={targetError} onRetry={reloadTargets} />;
        return (
          <Panel title="优先练习目标" actions={<span className="faint">依据本次训练的失分证据</span>}>
            <div className="stack small">
              {origin && <button type="button" className="btn" onClick={() => navigate(`/training/${origin}`)}>返回原训练并对照</button>}
              {historyError && <Loading error={historyError} onRetry={reloadHistory}/>}
              {!lost.length && <div>本次训练无失分项。</div>}
              {practice.targets.map((t) => (
                <div key={t.item_id}>
                  <b style={{ fontWeight: 600 }}>{t.stage}　{t.description}</b>（失分 {fmt(t.lost_points)} 分）
                  {t.reason && <span className="muted">　判定说明：{t.reason}</span>}
                  {t.pair ? (
                    <div>
                      建议配对再练：<b>{t.pair.public_id} {t.pair.title}</b>（主诉：{t.pair.chief_complaint}）。
                      <span className="muted">同能力依据：{t.pair.match_evidence}</span>
                      <button type="button" className="btn-link btn" disabled={busy !== null} onClick={() => run("practice", async () => {
                        const created = await mutate<{ session_id: string }>(`${sid}:practice:${t.item_id}:${t.pair!.public_id}:${t.pair!.version}`, "POST", `${base}/practice?item_id=${enc(t.item_id)}&public_id=${enc(t.pair!.public_id)}&version=${t.pair!.version}`, {});
                        navigate(`/training/${created.session_id}`);
                      })}>开始配对训练</button>，
                      完成后回到本页点「对照两次表现」。
                    </div>
                  ) : (
                    <div className="muted">配对缺口：当前目录没有与「{t.description}」有可核对同能力依据的其他已发布病例；
                      仅同科室不构成配对，也不以同一病例重练冒充。可到
                      <button type="button" className="btn-link btn" onClick={() => navigate("/library")}>病例库</button>
                      自主选择其他病例练习。</div>
                  )}
                </div>
              ))}
              <p className="faint" style={{ margin: 0 }}>{practice.notice}</p>
              <div>
                {children.length > 1 && <select aria-label="选择再练记录" value={candidateOther?.session_id || ""} onChange={e => { setSelected(e.target.value); setComparison(null); }}>
                  {children.map(s => <option key={s.session_id} value={s.session_id}>{s.case.public_id} v{s.case.version} · {s.summary_id}</option>)}</select>}
                <button type="button" className="btn" disabled={busy !== null || !candidateOther}
                  onClick={() => run("cmp", async () => {
                    setComparison(await get<PracticeComparison>(`${base}/practice-comparison?other=${enc(candidateOther!.session_id)}`));
                  })}>{comparison ? "重新对照" : "对照两次表现"}</button>
                {comparison && <button type="button" className="btn" onClick={() => setComparison(null)}>收起对照</button>}
                {candidateOther && <span className="faint">　候选：{candidateOther.case.public_id} v{candidateOther.case.version}（{candidateOther.case.title}）</span>}
              </div>
              {comparison?.current.session_id === sid && comparison.other.session_id === candidateOther?.session_id && <ComparisonView comparison={comparison} currentSession={sid} />}
            </div>
          </Panel>
        );
      })()}
      <Panel title="分环节反馈" actions={<>
        <button className="btn" disabled={busy !== null} onClick={() => { setGenerated(null); reload(); }}>刷新</button>
        <button className="btn btn-primary" disabled={busy !== null || (!!feedback && feedback.source !== "nexent")}
          onClick={() => run("fb", async () => setGenerated(await mutate<Feedback>(`${sid}:feedback`, "POST", `${base}/feedback`, {})), "反馈已生成")}>
          {busy === "fb" ? "生成中…" : "生成反馈"}</button></>}>
        {!feedback && <p className="small muted">尚未生成。</p>}
        {feedback?.source === "nexent" && <Msg tone="warn">模型反馈已生成，教师复核后可见。</Msg>}
        {feedback && feedback.source !== "nexent" && <FeedbackView feedback={feedback} />}
      </Panel>
      <Panel title="操作回放"><Replay data={data} /></Panel>
    </div>
  );
}

// 两次训练逐项对照：可比项并排显示，不可比项单独列出且注明原因，不给出暗示性总分排名。
function ComparisonView({ comparison, currentSession }: { comparison: PracticeComparison; currentSession: string }) {
  const side = (label: string, info: PracticeComparison["current"]) => (
    <div><b>{info.case.public_id} v{info.case.version}</b>（{info.case.title}）
      <div className="muted">{label}　{fmt(info.total)}/{fmt(info.max)} 分　
        裁定版本 {info.adjudication_revision || "无"}　
        <span className="mono small">训练号 {info.session_id === currentSession ? "本页" : info.session_id.slice(0, 8)}</span></div></div>
  );
  return (
    <div className="stack small" style={{ borderTop: "1px solid var(--line-2)", paddingTop: 8 }}>
      <div className="row" style={{ gap: 24, flexWrap: "wrap" }}>
        {side("本次失分训练", comparison.current)}{side("配对再练训练", comparison.other)}
      </div>
      {comparison.comparable_items.length > 0 ? (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>可比评分项</th><th className="num">本次</th><th className="num">再练</th></tr></thead>
          <tbody>{comparison.comparable_items.map((row) => (
            <tr key={row.item_id}>
              <td>{row.description}<div className="faint mono">{row.item_id} ↔ {row.other_item_id}</div></td>
              <td className="num"><span className={`status ${row.current_score >= row.current_max ? "ok" : row.current_score > 0 ? "warn" : "bad"}`}>{fmt(row.current_score)}/{fmt(row.current_max)}</span>{row.current_reviewed != null && <div>教师裁定 {fmt(row.current_reviewed)}</div>}
                {row.current_evidence?.map(e => <div key={e.seq} className="faint">#{e.seq} {e.question || ACTION[e.action] || e.action}</div>)}</td>
              <td className="num"><span className={`status ${row.other_score! >= row.other_max! ? "ok" : row.other_score! > 0 ? "warn" : "bad"}`}>{fmt(row.other_score!)}/{fmt(row.other_max!)}</span>{row.other_reviewed != null && <div>教师裁定 {fmt(row.other_reviewed)}</div>}
                {row.other_evidence?.map(e => <div key={e.seq} className="faint">#{e.seq} {e.question || ACTION[e.action] || e.action}</div>)}</td>
            </tr>))}
          </tbody></table></div>
      ) : <div className="muted">两病例量表没有同名评分项，无可比项。</div>}
      {comparison.not_comparable_items.length > 0 && (
        <details className="fold"><summary>不可比项 {comparison.not_comparable_items.length} 条（量表不同，只列不计分）</summary>
          <ul className="small muted" style={{ margin: 0, paddingLeft: 18 }}>
            {comparison.not_comparable_items.map((row) => (
              <li key={`${row.side || "current"}:${row.item_id}`}>{row.stage}　{row.description}：{row.side === "other" ? `再练 ${fmt(row.other_score!)}/${fmt(row.other_max!)}` : `本次 ${fmt(row.current_score)}/${fmt(row.current_max)}`}——{row.reason}</li>))}
          </ul>
        </details>
      )}
      <p className="faint" style={{ margin: 0 }}>{comparison.notice}</p>
    </div>
  );
}

function FeedbackView({ feedback }: { feedback: Feedback }) {
  const basis = Object.fromEntries(feedback.teaching_basis.map((b) => [b.basis_id, b]));
  return (
    <div className="stack">
      {feedback.review_revision ? <Msg tone="ok">教师复核第 {feedback.review_revision} 版</Msg> : null}
      {feedback.basis_coverage?.missing_clinical_stages?.length ? <Msg tone="warn">未检索到依据的环节：{feedback.basis_coverage.missing_clinical_stages.join("、")}</Msg> : null}
      <table className="table"><tbody>{feedback.items.map((item) => (
        <tr key={item.stage}>
          <td style={{ width: 80, fontWeight: 600 }}>{item.stage}</td>
          <td><div>{item.comment.replace(/（已找到符合条件的事件证据）/g, "")}</div>
            {item.improvement && !item.improvement.startsWith("保持当前做法") && <div className="muted">建议：{item.improvement}</div>}
            {item.basis_ids.filter((id) => !(basis[id]?.sources || []).some((s) => s.includes("项目自拟"))).length > 0 && <div className="faint">依据：{item.basis_ids.filter((id) => !(basis[id]?.sources || []).some((s) => s.includes("项目自拟"))).map((id) => {
              const b = basis[id];
              return b ? `${b.title}${b.sources.length ? `（${b.sources.join("；")}）` : ""}` : id;
            }).join("；")}</div>}</td>
        </tr>))}</tbody></table>
      <p className="faint">{feedback.notice}</p>
    </div>
  );
}

const ACTION: Record<string, string> = {
  ask: "问诊", order_exam: "开单", wait: "时间推进", submit_differential: "鉴别诊断", submit_diagnosis: "诊断",
  plan_treatment: "处置计划", execute_treatment: "执行处置", update_notes: "保存病历", seal: "提交",
};

export function Replay({ data }: { data: SessionDetail }) {
  const [filter, setFilter] = useState("");
  const labels = useMemo(() => ({
    ddx: Object.fromEntries(data.options.differentials.map((d) => [d.candidate_id, d.label])),
    tx: Object.fromEntries(data.options.treatments.map((t) => [t.treatment_id, t.name])),
  }), [data]);
  if (!data.state.events.length) return <p className="small muted">尚无记录</p>;
  const kinds = [...new Set(data.state.events.map((e) => e.action))];
  const events = data.state.events.filter((e) => !filter || e.action === filter);
  const ordered = data.state.events.filter((e) => e.action === "order_exam");
  return (
    <div className="stack">
      <select className="select" style={{ width: 160 }} value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="筛选操作">
        <option value="">全部操作（{data.state.events.length}）</option>
        {kinds.map((k) => <option key={k} value={k}>{ACTION[k] || k}</option>)}
      </select>
      <div className="timeline">{events.map((e) => <Item key={e.event_id} event={e} labels={labels}
        examName={e.action === "order_exam" ? data.state.orders[ordered.indexOf(e)]?.exam_name : undefined} />)}</div>
    </div>
  );
}

function Item({ event: e, labels, examName }: { event: TrainingEvent; labels: { ddx: Record<string, string>; tx: Record<string, string> }; examName?: string }) {
  const r = e.result;
  return (
    <div className="item">
      <div className="when">#{e.seq}　{e.sim_time}分</div>
      <div className="stack" style={{ gap: 1 }}>
        {e.action === "ask" ? <><span><span className="faint">问 </span>{e.intent}</span><span className="muted"><span className="faint">答 </span>{r.answer}</span></>
          : <b style={{ fontWeight: 600 }}>{ACTION[e.action] || e.action}{examName ? `：${examName}` : ""}</b>}
        {r.advanced_minutes !== undefined && <span className="muted">推进 {r.advanced_minutes} 分钟</span>}
        {(r.exam_results || []).map((x, i) => <span key={i}>{x.name}：<span className="muted">{x.result}</span></span>)}
        {r.diagnosis && <span>{r.diagnosis}</span>}
        {(r.candidates || []).map((c) => <span key={c.candidate_id}>{labels.ddx[c.candidate_id] || "候选"}：<span className="muted">支持 {c.supporting_evidence.join("；") || "—"}；不支持 {c.opposing_evidence.join("；") || "—"}</span></span>)}
        {r.treatment && <span>{labels.tx[r.treatment.treatment_id] || "处置"}（{r.executed ? "已执行" : "计划"}）</span>}
        {(r.clinical_updates || []).map((u, i) => <span key={i} style={{ color: "var(--bad)" }}>病情变化：{u}</span>)}
      </div>
    </div>
  );
}
