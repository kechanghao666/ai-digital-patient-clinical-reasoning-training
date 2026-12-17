import { Icon } from "../icons";
import { evidenceOption, useExamNames } from "./trainingEvents";
import { preferredEffort, preferredMinutes, profileKey, waitOptions } from "../preferences";
import { useVoice } from "./Voice";
import { Monitor } from "./PatientMonitor";
import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ApiError, enc, get, mutate, type Identity } from "../api";
import { navigate, setUnsavedGuard } from "../App";
import type { DifferentialDraft, Order, SessionDetail, TrainingEvent } from "../types";
import { ORDER_STATE, type CatalogExam } from "../types";
import { Loading, Msg, Panel, Pick, useAction, useLoad } from "../ui";
import { Replay, Review } from "./Review";

type Tab = "intake" | "reasoning" | "treatment" | "review";
interface DdxDraft { support: string; oppose: string; events: string[]; }
type Run = ReturnType<typeof useAction>["run"];
const FALLBACK = "我不太确定您的问题，能否换一种方式询问？";
const NOTE_TEMPLATE = "主诉：\n现病史：\n既往史：\n个人史/家族史：\n辅助检查：\n初步诊断：\n鉴别诊断：\n处理计划：";

function drafts(detail: SessionDetail) {
  const saved = detail.state.submissions;
  const ddx: Record<string, DdxDraft> = {};
  for (const c of saved.differential || []) {
    ddx[c.candidate_id] = { support: c.supporting_evidence.join("、"), oppose: c.opposing_evidence.join("、"), events: [...c.evidence_event_ids] };
  }
  return { notes: detail.state.case_notes || "", diagnosis: saved.diagnosis || "", ddx };
}
const key = (d: Record<string, DdxDraft>) =>
  JSON.stringify(Object.keys(d).sort().map((k) => [k, d[k].support.trim(), d[k].oppose.trim(), [...d[k].events].sort()]));

export function Training({ sessionId, identity }: { sessionId: string; identity: Identity }) {
  const { data, error, reload, setData } = useLoad(() => get<SessionDetail>(`/api/sessions/${enc(sessionId)}`), [sessionId]);
  const [tab, setTab] = useState<Tab | null>(null);
  const [notes, setNotes] = useState("");
  const [diagnosis, setDiagnosis] = useState("");
  const [ddx, setDdx] = useState<Record<string, DdxDraft>>({});
  const [loadedFor, setLoadedFor] = useState<string | null>(null);
  const [introSeen, setIntroSeen] = useState(() => {
    try { return sessionStorage.getItem("clinic.introSeen") === "1"; } catch { return false; }
  });
  const { busy, run } = useAction();
  const activeSession = useRef(sessionId);
  activeSession.current = sessionId;
  useEffect(() => { activeSession.current = sessionId; return () => { activeSession.current = ""; }; }, [sessionId]);
  const isActive = (askedSession: string) => activeSession.current === askedSession;
  const recoveryKey = profileKey("work:" + sessionId);
  const [recovery, setRecovery] = useState<ReturnType<typeof drafts> | null>(null);
  const [storageError, setStorageError] = useState(false);
  const onSavedAsk = (askedSession: string, event: TrainingEvent) => {
    if (!isActive(askedSession)) return false;
    setData((current) => {
      if (!isActive(askedSession) || !current || current.state.session_id !== askedSession) return current;
      // The POST event is already saved and student-filtered by the server. Merge only that event;
      // refreshed state remains responsible for scores, clinical state and every other projection.
      if (current.state.events.some((e) => e.event_id === event.event_id || e.request_id === event.request_id)) return current;
      const events = [...current.state.events, event].sort((a, b) => a.seq - b.seq);
      return { ...current, state: { ...current.state, events } };
    });
    return true;
  };

  useEffect(() => {
    if (data && loadedFor !== data.state.session_id) {
      const d = drafts(data);
      setNotes(d.notes); setDiagnosis(d.diagnosis); setDdx(d.ddx);
      try {
        const raw = sessionStorage.getItem(recoveryKey);
        const backup = raw ? JSON.parse(raw) : null;
        const candidate = backup?.work;
        setRecovery(!data.state.sealed && candidate && typeof candidate.notes === "string" && typeof candidate.diagnosis === "string"
          && candidate.ddx && Object.values(candidate.ddx as Record<string,DdxDraft>).every(c => c && typeof c.support === "string" && typeof c.oppose === "string" && Array.isArray(c.events))
          && JSON.stringify(candidate) !== JSON.stringify(d) ? candidate : null);
      } catch { setStorageError(true); }
      setLoadedFor(data.state.session_id);
      setTab((t) => t ?? (data.state.sealed ? "review" : "intake"));
    }
  }, [data, loadedFor]);

  const saved = data ? drafts(data) : null;
  const sealed = !!data?.state.sealed;
  const dirty = {
    notes: !!saved && !sealed && notes !== saved.notes,
    diagnosis: !!saved && !sealed && diagnosis.trim() !== saved.diagnosis.trim(),
    ddx: !!saved && !sealed && key(ddx) !== key(saved.ddx),
  };
  useEffect(() => {
    if (!data || loadedFor !== sessionId || data.state.session_id !== sessionId || !recoveryKey || recovery) return;
    try {
      if (sealed || !(dirty.notes || dirty.diagnosis || dirty.ddx)) sessionStorage.removeItem(recoveryKey);
      else sessionStorage.setItem(recoveryKey, JSON.stringify({ work: { notes, diagnosis, ddx } }));
    } catch { setStorageError(true); }
  }, [loadedFor, sessionId, recoveryKey, recovery, sealed, notes, diagnosis, ddx, dirty.notes, dirty.diagnosis, dirty.ddx]);
  const pending = [dirty.notes && "病历", dirty.ddx && "鉴别诊断", dirty.diagnosis && "诊断"].filter(Boolean) as string[];
  useEffect(() => {
    setUnsavedGuard(() => pending.length === 0 || window.confirm(`${pending.join("、")}尚未保存，确定离开？`));
    const before = (e: BeforeUnloadEvent) => { if (pending.length) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", before);
    return () => { setUnsavedGuard(null); window.removeEventListener("beforeunload", before); };
  }, [pending.join()]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!data || !saved) return <Loading error={error} onRetry={reload} />;
  const { state, options } = data;
  const base = `/api/sessions/${enc(sessionId)}`;
  const act = (k: string, action: string, payload: Record<string, unknown>, ok?: string) =>
    run(k, async () => { await mutate(`${sessionId}:${action}`, "POST", `${base}/action`, { action, payload }); await reload(); }, ok);
  const evidence = state.events
    .filter((e) => e.action === "ask" || (e.result.exam_results || []).length || (e.result.clinical_updates || []).length)
    .map(evidenceOption);

  return (
    <div className="stack-lg training-page">
      <div className="page-title"><div><h1>临床思维训练</h1><p className="page-subtitle">完成问诊、检查、诊断与处置，所有关键操作将形成可复核证据。</p></div><button className="btn" onClick={() => navigate("/trainings")}>训练记录</button></div>
      {storageError && <Msg tone="warn">浏览器无法暂存草稿，请及时保存至训练记录。</Msg>}
      {recovery && !sealed && <Msg tone="warn">本标签页有未保存草稿，恢复将替换当前编辑框，不会自动提交。
        <button className="btn" onClick={() => {setNotes(recovery.notes); setDiagnosis(recovery.diagnosis); setDdx(recovery.ddx); setRecovery(null); setTab("reasoning");}}>恢复病历与诊断草稿</button>
        <button className="btn" onClick={() => setRecovery(null)}>丢弃旧草稿</button>
      </Msg>}
      <Monitor data={data} sealed={sealed} />
      {(state.latest_updates ?? state.clinical_updates.slice(-1)).map((u, i) => <div key={i} className={`alert-line${state.clinical_state.startsWith("deteriorat") ? "" : " course-note"}`} role={state.clinical_state.startsWith("deteriorat") ? "alert" : "status"}>病程更新：{u}</div>)}
      {data.history_coverage.hint_denied && !sealed && (
        <Msg tone="warn">
          正式考核{data.assessment?.recorded
            ? `（${data.assessment.case.public_id} v${data.assessment.case.version}）` : ""}：开训时已关闭问诊结构提示，
          提问范围由你自主决定；条件在开训时冻结，续训沿用。
        </Msg>
      )}
      {!sealed && !introSeen && state.events.length === 0 && <Msg tone="info" >
        可从训练记录续训，提交评分后锁定。
        <button type="button" className="btn-link btn" style={{ marginLeft: 8 }}
          onClick={() => { setIntroSeen(true); try { sessionStorage.setItem("clinic.introSeen", "1"); } catch { /* ignore */ } }}>知道了</button>
      </Msg>}

      <section className="phase-rail" role="tablist" aria-label="训练阶段">
        {([
          ["intake", "问诊与检查"], ["reasoning", "病历与诊断"], ["treatment", "处置与提交"], ["review", "评分与复盘"],
        ] as [Tab, string][]).map(([id, label], index) => {
          const currentIndex = ["intake", "reasoning", "treatment", "review"].indexOf(tab || "intake");
          return <button key={id} role="tab" aria-selected={index === currentIndex} className={`phase-step ${index === currentIndex ? "active" : index < currentIndex ? "done" : ""}`} aria-current={index === currentIndex ? "step" : undefined} onClick={() => setTab(id)}><i>{index + 1}</i><span>{label}{id === "reasoning" && pending.length > 0 ? " · 未保存" : ""}</span></button>;
        })}
      </section>

      {tab === "intake" && <Intake key={sessionId} data={data} sealed={sealed} busy={busy} run={run} reload={reload} act={act} sessionId={sessionId}
        isActive={isActive} onSavedAsk={onSavedAsk} />}

      {tab === "reasoning" && (
        <div className="work half">
          <Panel title="病历记录" actions={<>
            {dirty.notes && <span className="faint">未保存</span>}
            {!sealed && !notes && <button className="btn" onClick={() => setNotes(NOTE_TEMPLATE)}>插入模板</button>}
            <button className="btn btn-primary" disabled={sealed || !dirty.notes || busy !== null} onClick={() => act("notes", "update_notes", { notes }, "病历已保存")}>保存</button></>}>
            <textarea className="textarea" style={{ minHeight: 420, fontSize: 13.5 }} value={notes} disabled={sealed} onChange={(e) => setNotes(e.target.value)} aria-label="病历记录" />
          </Panel>
          <div className="stack">
            <Panel title="鉴别诊断" actions={<>
              {dirty.ddx && <span className="faint">未提交</span>}
              <button className="btn btn-primary" disabled={sealed || !dirty.ddx || busy !== null}
                onClick={() => run("ddx", async () => {
                  const candidates: DifferentialDraft[] = Object.entries(ddx).map(([id, d]) => ({
                    candidate_id: id, supporting_evidence: d.support.trim() ? [d.support.trim()] : [],
                    opposing_evidence: d.oppose.trim() ? [d.oppose.trim()] : [], evidence_event_ids: d.events }));
                  await mutate(`${sessionId}:ddx`, "POST", `${base}/differential`, { candidates });
                  await reload();
                }, "鉴别诊断已提交")}>提交</button></>}>
              <div className="stack">
                {options.differentials.map((o) => {
                  const d = ddx[o.candidate_id];
                  const set = (patch: Partial<DdxDraft>) => setDdx({ ...ddx, [o.candidate_id]: { ...d, ...patch } });
                  return (
                    <div key={o.candidate_id} className={d ? "ddx" : ""}>
                      <label className="check"><input type="checkbox" disabled={sealed} checked={!!d}
                        onChange={(e) => setDdx((all) => { const next = { ...all }; if (e.target.checked) next[o.candidate_id] = { support: "", oppose: "", events: [] }; else delete next[o.candidate_id]; return next; })} />
                        <span style={{ fontWeight: d ? 600 : 400 }}>{o.label}</span></label>
                      {d && <>
                        <div className="form-grid">
                          <label className="field"><span>支持点</span><input className="input" disabled={sealed} value={d.support} onChange={(e) => set({ support: e.target.value })} /></label>
                          <label className="field"><span>不支持点</span><input className="input" disabled={sealed} value={d.oppose} onChange={(e) => set({ oppose: e.target.value })} /></label>
                        </div>
                        <Pick label="依据记录" items={evidence} value={d.events} disabled={sealed} onChange={(events) => set({ events })} />
                      </>}
                    </div>
                  );
                })}
                <p className="faint">勾选某项后，填写支持点、不支持点，并选出对应的问诊或检查记录。</p>
              </div>
            </Panel>
            <Panel title="诊断" actions={<>
              {dirty.diagnosis && <span className="faint">未提交</span>}
              <button className="btn btn-primary" disabled={sealed || !diagnosis.trim() || !dirty.diagnosis || busy !== null}
                onClick={() => run("dx", async () => { await mutate(`${sessionId}:dx`, "POST", `${base}/diagnosis`, { diagnosis: diagnosis.trim() }); await reload(); }, "诊断已提交")}>提交</button></>}>
              <label className="control-caption" htmlFor="primary-diagnosis">主要诊断</label><input id="primary-diagnosis" className="input" disabled={sealed} value={diagnosis} onChange={(e) => setDiagnosis(e.target.value)} aria-label="主要诊断" />
            </Panel>
          </div>
        </div>
      )}

      {tab === "treatment" && <Treatment data={data} sealed={sealed} busy={busy} run={run} reload={reload} pending={pending}
        sessionId={sessionId} onSealed={(next) => { setData(next); setTab("review"); }} />}

      {tab === "review" && (sealed ? <Review data={data} identity={identity} />
        : <div className="stack"><Msg>提交训练后生成评分。下面是目前的操作记录。</Msg><Panel title="操作记录"><Replay data={data} /></Panel></div>)}
    </div>
  );
}

const lead = (m: number) => m === 0 ? "即时" : m < 60 ? `${m}分钟` : m < 1440 ? `${+(m / 60).toFixed(1)}小时` : `${Math.round(m / 1440)}天`;

// Server classification of a reported order, phrased for the student. A neutral medical tone:
// "正常" reflects the case's own explicit negative value, never a medical verdict on the patient.
const CLASSIFICATION: Record<string, { label: string; tone: string }> = {
  normal: { label: "已回报·参考范围内", tone: "ok" },
  abnormal: { label: "已回报·异常所见", tone: "bad" },
  undeterminable: { label: "已回报·无法自动判定正常或异常", tone: "warn" },
  not_provided: { label: "病例未提供", tone: "warn" },
};

function nextArrival(orders: Order[]): { name: string; at: number } | null {
  const pending = orders.filter((o) => o.state === "pending");
  if (!pending.length) return null;
  const next = pending.reduce((a, b) => (a.return_sim_time <= b.return_sim_time ? a : b));
  return { name: next.exam_name, at: next.return_sim_time };
}

const ExamCatalog = memo(function ExamCatalog({ exams, active, disabled, onOrder, instant }: {
  instant: boolean; exams: CatalogExam[]; active: Set<string>; disabled: boolean; onOrder: (exam: CatalogExam) => void;
}) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("全部");
  const categories = ["全部", ...Array.from(new Set(exams.map((e) => e.category)))];
  const search = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const q = query.trim().toLowerCase();
  useLayoutEffect(() => { list.current?.scrollTo(0, 0); }, [q, category]);
  const shown = exams.filter((e) => (category === "全部" || e.category === category) && (!q || e.name.toLowerCase().includes(q)));
  return (
    <>
      <div className="catalog-tools">
        <label htmlFor="exam-search">检索检查</label><input id="exam-search" type="search" ref={search} className="input" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="检索检查" />
        <select className="select" aria-label="检查分类" value={category} onChange={e => setCategory(e.target.value)}>
          {categories.map(c => <option key={c} value={c}>{c === "全部" ? "全部分类" : c}</option>)}
        </select>
        <span role="status" className="faint num">{shown.length} 项</span>
      </div>
      <div className="catalog-list" ref={list}>
        {shown.length === 0 ? <div className="empty empty-action">
          <p>当前分类下没有匹配的检查。</p>
          <button className="btn" onClick={() => { setQuery(""); setCategory("全部"); search.current?.focus(); }}>清除筛选</button>
        </div> : shown.map((e) => (
          <div key={e.exam_id} className="cat-row">
            <div style={{ minWidth: 0 }}><span className="cat-name">{e.name}</span><span className="cat-sub">{e.category}</span></div>
            <span className="cost">¥{e.cost}</span>
            <span className="lead">{instant ? "即时" : lead(e.minutes)}</span>
            {active.has(e.exam_id) ? <span className="done">已开</span>
              : <button className="btn btn-sm" disabled={disabled} onClick={() => onOrder(e)}>开单</button>}
          </div>
        ))}
      </div>
    </>
  );
});

function Intake({ data, sealed, busy, run, reload, act, sessionId, isActive, onSavedAsk }: {
  data: SessionDetail; sealed: boolean; busy: string | null; run: Run; reload: () => Promise<boolean | null>;
  act: (k: string, action: string, payload: Record<string, unknown>, ok?: string) => Promise<unknown>; sessionId: string;
  isActive: (askedSession: string) => boolean; onSavedAsk: (askedSession: string, event: TrainingEvent) => boolean;
}) {
  const { state, options, history_coverage: coverage } = data;
  const [effort, setEffort] = useState(() => preferredEffort(data.reasoning_efforts));
  const draftKey = `clinic.askDraft:${sessionId}`;
  const [question, setQuestion] = useState(() => {
    try { return sessionStorage.getItem(draftKey) || ""; } catch { return ""; }
  });
  const [askError, setAskError] = useState<{ reason: string; unconfirmed: boolean } | null>(null);
  const [refreshFailed, setRefreshFailed] = useState(false);
  const [minutes, setMinutes] = useState(preferredMinutes);
  const active = useMemo(() => new Set(state.orders.filter((o) => o.state === "pending" || o.state === "ready").map((o) => o.catalog_id || "")), [state.orders]);
  const instant = data.instant_reports ?? !data.history_coverage?.hint_denied;
  const orderExam = useCallback((e: CatalogExam) => act("order", "order_exam", { exam_id: e.exam_id, ...(instant ? {instant: true} : {}) }, `${instant ? "已回报" : "已开单"}：${e.name}`), [act, instant]);
  const [showCoverage, setShowCoverage] = useState(() => !window.matchMedia("(max-width: 700px)").matches);
  const [dialogOnly, setDialogOnly] = useState(false);
  const [slowTurn, setSlowTurn] = useState(false);
  useEffect(() => {
    setSlowTurn(false);
    if (busy !== "ask") return;
    const timer = window.setTimeout(() => setSlowTurn(true), 5000);
    return () => clearTimeout(timer);
  }, [busy]);
  const [latency, setLatency] = useState<number | null>(null);
  const reports = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (reports.current) reports.current.scrollTop = 0;
  }, [sessionId, state.orders.length]);
  const log = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    // The disabled send button loses focus during the request. Restore the
    // input for keyboard retry only if the learner hasn't focused another control.
    if (askError && !busy && document.activeElement === document.body) input.current?.focus();
  }, [askError, busy]);
  const [readingHistory, setReadingHistory] = useState(false);
  const scrollLatest = useCallback(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, []);
  useLayoutEffect(() => {
    const field = input.current;
    if (!field) return;
    field.style.height = "auto";
    field.style.height = `${field.scrollHeight + 2}px`;
  }, [question]);
  useLayoutEffect(() => {
    if (readingHistory || !log.current) return;
    scrollLatest();
    // The log can shrink when a long question wraps or voice controls appear.
    const observer = new ResizeObserver(scrollLatest);
    observer.observe(log.current);
    return () => observer.disconnect();
  }, [readingHistory, scrollLatest, state.events.length, busy]);
  useEffect(() => {
    try {
      if (sealed || !question) sessionStorage.removeItem(draftKey);
      else sessionStorage.setItem(draftKey, question);
    } catch { /* storage may be unavailable in restricted contexts */ }
  }, [draftKey, question, sealed]);
  const examNames = useExamNames(state);
  const [queued, setQueued] = useState("");
  const submitted = useRef("");
  const syncing = busy === "ask" && !askError && (latency !== null || (!!question.trim() && question.trim() !== submitted.current));
  const edit = (text: string) => { setQueued(""); setQuestion(text); setAskError(null); };
  const voice = useVoice(sessionId, sealed, { question, edit, busy: busy !== null, send: () => ask() });
  const ask = (retry = false) => {
    const q = retry ? submitted.current : question.trim();
    if (!q || sealed || voice.capturing) return;
    if (syncing) { setQueued(q); return; }
    if (busy) return;
    submitted.current = q;
    setReadingHistory(false);
    voice.beforeSend();
    setAskError(null);
    setLatency(null);
    run("ask", async () => {
      const t = performance.now();
      let saved: { event: TrainingEvent };
      try {
        saved = await mutate<{ event: TrainingEvent }>(`${sessionId}:ask`, "POST", `/api/sessions/${enc(sessionId)}/ask`,
          { question: q, ...(effort && data.reasoning_efforts?.includes(effort) ? { reasoning_effort: effort } : {}) });
      } catch (e) {
        // Keep the draft and the rest of the training state. `mutate` keeps the same request id while the
        // question is unchanged, so retrying the same text can never register a second turn; only an edited
        // question gets a new id. A network-level failure carries no response, so we cannot tell whether the
        // turn reached the server and must not claim it was not recorded. Anything we did parse is the
        // server's own verdict.
        if (!isActive(sessionId)) return;
        voice.stop();
        const api = e instanceof ApiError ? e : null;
        setAskError(api && api.status !== 0
          ? { reason: api.message, unconfirmed: false }
          : { reason: "", unconfirmed: true });
        return;
      }
      // Show only the server's saved, student-visible event, before waiting for the full-record refresh.
      // A late completion for another training is dropped and must not refresh that training over this one.
      if (!onSavedAsk(sessionId, saved.event)) return;
      setLatency(performance.now() - t);
      void voice.play(saved.event, true);
      setQuestion((current) => current.trim() === q ? "" : current);
      setRefreshFailed(false);
      const refreshed = await reload();
      if (isActive(sessionId) && refreshed !== null) setRefreshFailed(refreshed === false);
    });
  };
  useEffect(() => {
    if (!queued || busy) return;
    setQueued("");
    if (queued === question.trim() && isActive(sessionId) && !refreshFailed && !askError && !sealed) ask();
  }, [queued, busy, question, sessionId, refreshFailed, askError, sealed]);
  const reread = () => run("refresh", async () => {
    const refreshed = await reload();
    if (isActive(sessionId) && refreshed !== null) setRefreshFailed(refreshed === false);
  });
  return (
    <div className="work consultation">
      <section className="panel dialog" aria-label="问诊记录">
        <div className="panel-head"><h3>问诊</h3>
          {data.patient_mode && <span className="small" role="status">{data.patient_mode === "spark" ? "星火直连 · 逐条显示来源" : data.patient_mode === "nexent" ? "Nexent 模式 · 逐条显示来源" : data.patient_mode === "incomplete" ? "模型配置不全，请联系教师" : "本地模拟 · 未调用模型"}</span>}
          <div className="row">
            <button type="button" className="btn btn-sm" aria-pressed={dialogOnly}
              onClick={() => { setDialogOnly(!dialogOnly); setReadingHistory(false); }}>仅看对话</button>
            {readingHistory && <button className="btn btn-link" onClick={() => { scrollLatest(); log.current?.focus({ preventScroll: true }); }}>回到最新</button>}
            <span className="faint num" title={latency !== null ? `应答 ${(latency / 1000).toFixed(1)} 秒` : undefined}>已问 {state.events.filter((e) => e.action === "ask").length} 次</span>
          </div>
        </div>
        {!coverage.hint_denied && <div className="coverage" title={coverage.notice}>
          <button type="button" className="btn-link coverage-toggle" aria-expanded={showCoverage}
            onClick={() => setShowCoverage(!showCoverage)}>问诊结构 {coverage.covered}/{coverage.total} · {showCoverage ? "收起" : "展开"}</button>
          {showCoverage && coverage.domains.map((d) => <span key={d.domain} className={d.asked ? "on" : "off"} title={d.asked ? "" : d.hint}>{d.label}</span>)}
        </div>}
        <div className="dialog-log" ref={log} role="log" aria-label="对话与检查记录" tabIndex={0} aria-live="polite"
          onScroll={({ currentTarget: el }) => setReadingHistory(el.scrollHeight - el.clientHeight - el.scrollTop > 32)}>
          {dialogOnly && state.events.length > 0 && !state.events.some(e => e.action === "ask") && <div className="empty">暂无对话，关闭筛选可查看操作记录。</div>}
          {state.events.length === 0 && <div className="empty">尚无记录。{!coverage.hint_denied && "从患者的主诉问起。"}</div>}
          {state.events.filter(e => !dialogOnly || e.action === "ask").map((e) => <Line key={e.event_id} event={e} replay={voice.replay(e)} examName={examNames.get(e.event_id)} />)}
          {busy === "ask" && latency === null && <div className="turn patient"><span className="who">患者</span><span className="text faint">{slowTurn ? "回答比平时慢，提问已保留，无需重复发送。" : "正在回答…"}</span></div>}
        </div>
        {askError && <Msg tone="warn">{question.trim() !== submitted.current ? <>
          上一问“{submitted.current}”未确认。下一问已保留，尚未发送。
          <button type="button" className="btn btn-link" disabled={busy !== null || sealed || voice.capturing}
            onClick={() => ask(true)}>原样重试上一问</button>
        </> : askError.unconfirmed
          ? "未收到本次提问的结果。输入已保留，请先原样重试以确认记录。"
          : `本次提问未取得有效回答（${askError.reason}）。输入已保留，请先原样重试以确认记录。`}</Msg>}
        {refreshFailed && <Msg tone="warn">回答已保存并显示，但训练记录重新读取失败。请重新读取。
          <button type="button" className="btn-link btn" disabled={busy !== null} onClick={reread}>重新读取</button></Msg>}
        {!sealed && !!data.reasoning_efforts?.length && <label className="row">问诊推理强度
          <select className="select" value={effort} disabled={busy !== null || !!askError} onChange={e => setEffort(e.target.value)}>
            <option value="">默认</option>
            {data.reasoning_efforts.map(v => <option key={v} value={v}>{v === "none" ? "关闭" : v === "low" ? "低" : "高"}</option>)}
          </select></label>}
        {voice.controls}
        <form className="composer" onSubmit={(e) => { e.preventDefault(); ask(); }}>
          {syncing && <span role="status" className="sync-note">{queued ? "本轮成功后自动发送，编辑可取消" : "本轮处理中，可输入下一问"}</span>}
          <label className="question-caption" htmlFor="patient-question">{sealed ? "已提交，只读" : "问诊内容 · 回车发送，Shift + 回车换行"}</label>
          <textarea id="patient-question" ref={input} className="input" rows={1} enterKeyHint="send"
            title="回车发送，Shift + 回车换行" onKeyDown={e => {
              if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return;
              e.preventDefault();
              if (!e.repeat) ask();
            }} value={question} disabled={sealed || voice.capturing}
            onChange={(e) => { voice.stop(); edit(e.target.value); }} aria-label="问诊内容" autoComplete="off" />
          <button className="btn btn-primary" disabled={sealed || voice.capturing || !question.trim() || !!queued || (busy !== null && !syncing)}>{queued ? "待发送" : "发送"}</button>
        </form>
      </section>
      <div className="exam-desk">
        <Panel className="exam-request" title="检查申请" flush actions={<span className="faint">{instant ? "即时回报 · 按检查选择计分" : "按模拟时间回报"}</span>}>
          {instant && options.treatments.some(t=>t.treatment_id === "propose") && <p className="small">每单推进 1–12 分钟；问诊和处置也可能推进病程。</p>}
          <ExamCatalog instant={instant} exams={options.exams} active={active} disabled={sealed || busy !== null}
            onOrder={orderExam} />
          <div className="wait-bar">
            <span className="small muted">模拟时间</span>
            <select className="select" value={minutes} disabled={sealed} onChange={(e) => setMinutes(Number(e.target.value))} aria-label="等待分钟">
              {waitOptions.map((m) => <option key={m} value={m}>{m} 分钟</option>)}
            </select>
            <button className="btn" disabled={sealed || busy !== null} onClick={() => act("wait", "wait", { minutes }, `时间推进 ${minutes} 分钟`)}>推进时间</button>
          </div>
        </Panel>
        <Panel className="exam-results" title={`检查结果（${state.orders.length}）`} flush>
          <div className="report-list" ref={reports} role="region" aria-label="检查报告列表" tabIndex={0}>
          {state.orders.length === 0 ? <div className="empty"><Icon name="tasks" size={28}/><strong>暂无检查结果</strong><span>在检查目录中开单后，报告会显示在这里。</span></div> : <>
            {(() => {
              const next = nextArrival(state.orders);
              const advance = next ? Math.min(240, next.at - state.sim_time_minutes) : 0;
              return (
                <div className="wait-bar" role="status">
                  {next
                    ? <span className="small muted">下一份回报：{next.name}，模拟时间 {next.at} 分到达（当前 {state.sim_time_minutes} 分，还需推进 {Math.max(0, next.at - state.sim_time_minutes)} 分；同时到达的回报会一起显示）</span>
                    : <span className="small muted">报告已全部返回，最新报告排在最前。</span>}
                  {advance > 0 && <button className="btn" disabled={sealed || busy !== null}
                    onClick={() => act("wait", "wait", { minutes: advance }, `时间推进 ${advance} 分钟`)}>
                    {advance < next!.at - state.sim_time_minutes ? "先推进 240 分钟" : "推进到下一份回报"}</button>}
                </div>
              );
            })()}
            {[...state.orders].reverse().map((o, i) => {
              const verdict = o.classification ? CLASSIFICATION[o.classification] : null;
              return (
                <div key={state.orders.length - i} className={`order ${o.state} ${verdict?.tone || ""}`}>
                  <div className="spread"><b style={{ fontWeight: 600 }}>{o.exam_name}</b>
                    <span className={`status ${o.state === "ready" ? (verdict ? verdict.tone : "ok") : o.state === "pending" ? "warn" : "bad"}`}>
                      {o.state === "ready" ? (verdict ? verdict.label : ORDER_STATE.ready) : (ORDER_STATE[o.state] || o.state)}
                    </span></div>
                  <div className="meta">{o.report_basis && <span>{o.report_basis} · </span>}采样 {o.sample_sim_time} 分　回报 {o.return_sim_time} 分{o.cost != null && `　¥${o.cost}`}</div>
                  {instant && o.can_repeat && !sealed && <button className="btn btn-sm" disabled={busy !== null}
                    onClick={() => act("order", "order_exam", {exam_id: o.catalog_id, instant: true}, "已复查：" + o.exam_name)}>
                    病情变化后复查{o.exam_name}</button>}
                  {o.report_rows?.length ? <table aria-label={o.exam_name + "模拟报告"}>
                    <thead><tr><th>项目</th><th>结果与单位</th></tr></thead>
                    <tbody>{o.report_rows.map((r, index) =>
                      <tr key={index}><th scope="row">{r.label}</th><td>{r.value}
                        {r.reference && <div className="meta">模拟参考 {r.reference} · <strong>{r.flag}</strong></div>}
                      </td></tr>)}</tbody>
                  </table> : o.result && <div className="result">{o.result}</div>}
                  {o.classification === "undeterminable" && <div className="meta">请结合病史与其他检查判断。</div>}
                </div>
              );
            })}
          </>}
          </div>
        </Panel>
      </div>
    </div>
  );
}

function Line({ event: e, examName, replay }: { event: TrainingEvent; replay: React.ReactNode; examName?: string }) {
  let turns: React.ReactNode = null;
  if (e.action === "ask") {
    const answer = e.result.answer || "";
    turns = <>
      <div className="turn doctor"><span className="who"><Icon name="user"/>医生</span><span className="text">{e.intent}<span className="meta">#{e.seq}　{e.sim_time}分</span></span></div>
      <div className={`turn patient${answer === FALLBACK ? " fallback" : ""}`}><span className="who"><Icon name="user"/>患者{replay}</span><span className="text">{e.result.demeanor && <small className="patient-cue">{e.result.demeanor}</small>}<span className="patient-answer">{answer}</span>{e.result.reply_source && <small className="reply-source">{e.result.reply_source}</small>}</span></div>
    </>;
  }
  const lines: [string, boolean?][] = [];
  if (e.action === "order_exam") lines.push([`${e.sim_time}分 开单：${examName || "检查"}`]);
  if (e.action === "wait") lines.push([`时间推进 ${e.result.advanced_minutes ?? 0} 分钟`]);
  for (const r of e.result.exam_results || []) lines.push([`回报：${r.name}`]);
  for (const u of e.result.clinical_updates || []) lines.push([`病程更新：${u}`, e.state_after?.clinical_state?.startsWith("deteriorat")]);
  const named: Record<string, string> = { execute_treatment: "执行处置", plan_treatment: "记录处置计划", submit_diagnosis: "提交诊断", submit_differential: "提交鉴别诊断", seal: "提交训练" };
  if (named[e.action]) lines.push([named[e.action]]);
  return <>{turns}{lines.map(([t, alert], i) => <div key={i} className={`sys-line${alert ? " alert" : ""}`}>{t}</div>)}</>;
}

function Treatment({ data, sealed, busy, run, reload, pending, sessionId, onSealed }: {
  data: SessionDetail; sealed: boolean; busy: string | null; run: Run; reload: () => Promise<boolean | null>; pending: string[];
  sessionId: string; onSealed: (next: SessionDetail) => void;
}) {
  const { state, options } = data;
  const [choice, setChoice] = useState("");
  const [plans, setPlans] = useState<Record<string,string>>(() => {
    const previous = state.submissions.treatment;
    return previous ? { [previous.treatment_id]: previous.parameters?.rationale ?? "" } : {};
  });
  const plan = plans[choice] || "";
  const invalid = !choice || (choice === "propose" && !plan.trim());
  const [confirm, setConfirm] = useState(false);
  useEffect(() => setConfirm(false), [choice]);
  const base = `/api/sessions/${enc(sessionId)}`;
  const submitted = state.submissions.treatment;
  const executed = state.events.filter((e) => e.action === "execute_treatment").length;
  const submit = (execute: boolean) => run("treat", async () => {
    await mutate(`${sessionId}:treat`, "POST", `${base}/treatment`, { treatment_id: choice, confirm_execution: execute, ...(plan.trim() ? {parameters:{rationale:plan.trim()}} : {}) });
    setConfirm(false);
    await reload();
  }, execute ? "已执行" : "已记录计划");
  const checks: [string, boolean][] = [
    ["问诊", state.events.some((e) => e.action === "ask")],
    ["检查", state.orders.length > 0],
    ["病历已保存", !!state.case_notes && !pending.includes("病历")],
    ["鉴别诊断已提交", state.submissions.differential.length > 0 && !pending.includes("鉴别诊断")],
    ["诊断已提交", !!state.submissions.diagnosis && !pending.includes("诊断")],
    ["处置已执行", executed > 0],
  ];
  return (
    <div className="work half">
      <Panel title="处置医嘱">
        <div className="stack">
          <table className="table"><tbody>{options.treatments.map((t) => (
            <tr key={t.treatment_id}><td style={{ width: 28 }}><input type="radio" name="tx" aria-label={t.name} disabled={sealed} checked={choice === t.treatment_id} onChange={() => {setConfirm(false); setChoice(t.treatment_id)}} /></td>
              <td onClick={() => !sealed && (setConfirm(false), setChoice(t.treatment_id))} style={{ cursor: sealed ? "default" : "pointer" }}>{t.name}</td></tr>))}</tbody></table>
          {choice && !sealed && <p className="small">执行前请核对当时已取得的病史、风险和检查依据。紧急处置可先行，请记录理由和复评计划。</p>}
          {choice && <label>{choice === "propose" ? "自拟处置、依据及复评计划（教师复核）" : "处置依据、风险与复评安排（选填，供教师复核）"}
            <textarea className="textarea" disabled={sealed} maxLength={1200} value={plan} onChange={e=>{setPlans({...plans, [choice]:e.target.value});setConfirm(false)}} /></label>}
          <label className="check"><input type="checkbox" disabled={sealed || invalid} checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />确认执行所选处置（执行后影响病情，不可撤销）</label>
          <div className="row">
            <button className="btn" disabled={sealed || invalid || busy !== null} onClick={() => submit(false)}>仅记录计划</button>
            <button className="btn btn-primary" disabled={sealed || invalid || !confirm || busy !== null} onClick={() => submit(true)}>执行</button>
          </div>
          {submitted && <p className="small muted">最近：{submitted.treatment_name || options.treatments.find(t=>t.treatment_id === submitted.treatment_id)?.name || "处置"}{submitted.parameters?.rationale && "：" + submitted.parameters.rationale}（{submitted.confirm_execution ? "已执行" : "仅计划"}）</p>}
        </div>
      </Panel>
      <Panel title="提交训练">
        <div className="stack">
          <table className="table"><tbody>{checks.map(([label, done]) => (
            <tr key={label}><td>{label}</td><td className="num"><span className={`status ${done ? "ok" : ""}`}>{done ? "完成" : "未完成"}</span></td></tr>))}</tbody></table>
          {pending.length > 0 && <Msg tone="warn">{pending.join("、")}尚未保存，请先保存。</Msg>}
          <div className="row">
            <button className="btn btn-primary" disabled={sealed || pending.length > 0 || busy !== null}
              onClick={() => window.confirm("提交后不能再修改，确认提交？") && run("seal", async () => {
                await mutate(`${sessionId}:seal`, "POST", `${base}/seal`, {});
                onSealed(await get<SessionDetail>(base));
              }, "已提交，评分已生成")}>提交并评分</button>
            <button className="btn" onClick={() => navigate("/trainings")}>返回</button>
          </div>
        </div>
      </Panel>
    </div>
  );
}
