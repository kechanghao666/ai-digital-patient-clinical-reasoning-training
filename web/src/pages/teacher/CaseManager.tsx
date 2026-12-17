import { exportName } from "../../ui";
import { useMemo, useRef, useState } from "react";
import { ApiError, enc, get, mutate, request } from "../../api";
import { REVIEW_STATUS, type CaseSummary, type DepartmentCatalog, type DepartmentCoverage, type ScoreBasis } from "../../types";
import { Loading, Msg, Panel, useAction, useLoad } from "../../ui";

interface Version {
  case_id: string; public_id: string; version: number; title: string; specialty: string;
  department_code: string | null; subspecialty_code: string | null; review_status: string;
  source: string; source_case_id: string | null; source_version: number | null;
  authored_by: string | null; reviewer: string | null; review_date: string | null;
  reviewer_account_id: string | null; reviewer_qualification_id: string | null;
  training_stopped: boolean; stopped_at: number | null; stopped_by: string | null;
  stop_reason: string | null;
}
interface AuditEvent { case_id: string; case_version: number; public_id: string; action: string; actor_id: string; occurred_at: string; status_from?: string | null; status_to?: string | null; reviewer_label?: string; reviewer_qualification_id?: string; review_date?: string; reason?: string; rollback_from_version?: number; }
interface VersionDiff { from_version: number; to_version: number; changes: { field: string; before: unknown; after: unknown }[]; }
interface Qualifications { account_linked: boolean; display_name?: string; server_today: string; records: { qualification_id: string; department_code: string; subspecialty_code: string | null; valid_from: string; valid_until: string; effective_status: string }[]; }
const QUALIFICATION_STATUS: Record<string, string> = { pending_verification: "待外部核验", active: "有效", expired: "不在有效期", suspended: "已暂停", revoked: "已撤销" };
interface Issue { level: string; code: string; message: string; }
type CaseJson = Record<string, any>;
const ADVANCED = [["facts", "症状与体征"], ["exams", "检查与回报"], ["treatments", "模拟处置"], ["differential_options", "鉴别候选"], ["rules", "病情演进规则"], ["rubric", "评分量表"]] as const;
const STATUS_TONE: Record<string, string> = { draft: "", validated: "blue", under_review: "warn", published: "ok" };
const AUDIT_LABEL: Record<string, string> = {
  draft_saved: "保存草稿", case_validated: "结构校验通过", case_submitted_for_review: "提交医学审核",
  case_withdrawn: "撤回为草稿", case_published: "发布版本", training_stopped: "停止新训练", training_resumed: "恢复新训练",
  case_rollback_draft_created: "从历史版本创建回退草稿",
};

function newDraft(source: CaseJson, copiedFromCurrent = false): CaseJson {
  const data = structuredClone(source);
  Object.assign(data, { case_id: `TEACH-${Math.random().toString(16).slice(2, 10)}`, title: `${data.title}（新草稿）`, version: 1,
    review_status: "draft", reviewer: null, review_date: null, reviewer_account_id: null, reviewer_qualification_id: null, authored_by: null,
    source_case_id: copiedFromCurrent ? source.case_id : (data.source_case_id || null),
    source_version: copiedFromCurrent ? source.version : (data.source_version || null),
    department_code: data.department_code || null, subspecialty_code: data.subspecialty_code || null });
  delete data.public_id;
  return data;
}

const fmtTime = (value?: number | null) => (value ? new Date(value * 1000).toLocaleString("zh-CN") : "");
const fmtAuditTime = (value: string) => new Date(value).toLocaleString("zh-CN");

interface TrainingImpact {
  current_version: number | null;
  roster_available: boolean;
  tasks: { assignment_id: string; class_name: string; title: string }[];
  sessions: { session_id: string; sealed: boolean; total: number | null; maximum: number | null }[];
}

function TrainingImpactList({ url, version }: { url: string; version: number }) {
  const { data, error, reload } = useLoad(() => get<TrainingImpact>(url + "/training-impact"), [url]);
  if (error || !data) return <Loading error={error} onRetry={reload} />;
  if (!data.roster_available) return <Msg tone="warn">当前模式无法核对班级任务和成绩。</Msg>;
  const sealed = data.sessions.filter(s => s.sealed).length;
  return <div className="stack">
    <strong>我的班级 · v{version} 影响清单</strong>
    {data.current_version !== version
      ? <span>{data.current_version ? `新训练使用 v${data.current_version}，本次操作不影响该版本的任务。` : "当前没有可选的新训版本。"}</span>
      : <><span>关联的在用任务：{data.tasks.length} 项</span>
        {data.tasks.map(t => <span key={t.assignment_id}>{t.class_name} · {t.title}</span>)}</>}
    <details>
      <summary>保留记录：在训 {data.sessions.length - sealed} 次，已封存 {sealed} 次</summary>
      {data.sessions.map(s => <p key={s.session_id} className="small" style={{ overflowWrap: "anywhere" }}>
        {s.session_id} · {!s.sealed ? "在训" : s.total === null ? "已封存，暂无成绩" : `封存原分 ${s.total}/${s.maximum}`}
      </p>)}
    </details>
    <span className="small muted">仅列本人班级。版本启停对全校生效，其他教师的班级未计入。</span>
  </div>;
}

import { useWorkload } from "./workload";
function CaseBrief({version}: {version: Version}) {
  const {data, error, reload} = useLoad(() => get<{ chief_complaint:string; learning_goals:string[] }>(
    `/api/teacher/cases/${enc(version.case_id)}/versions/${version.version}`), [version.case_id, version.version]);
  if (!data) return <Loading error={error} onRetry={reload}/>;
  return <>
    {data.chief_complaint && <div><h3>主诉</h3><p>{data.chief_complaint}</p></div>}
    {!!data.learning_goals.length && <div><h3>教学目标</h3>
      <ol>{data.learning_goals.map((goal,i) => <li key={i}>{goal}</li>)}</ol></div>}
  </>;
}

export function CaseManager({ selected, department }: { selected?: string; department: string }) {
  const { data: versions, error, reload } = useLoad(() => get<Version[]>("/api/teacher/cases"), []);
  const { data: catalog, error: catalogError, reload: reloadAvailable } = useLoad(
    async () => versions ? { versions, rows: await get<CaseSummary[]>("/api/cases") } : null, [versions]);
  const available = catalog && catalog.versions === versions ? catalog.rows : null;
  const { data: deptCatalog, error: deptCatalogError } = useLoad(() => get<DepartmentCatalog>("/api/teacher/department-catalog"), []);
  const { data: departmentCoverage, reload: reloadCoverage } = useLoad(
    () => get<DepartmentCoverage>("/api/teacher/department-coverage"), []);
  const { data: qualifications, error: qualificationError, reload: reloadQualifications } = useLoad(() => get<Qualifications>("/api/teacher/reviewer-qualifications"), []);
  const [current, setCurrent] = useState<Version | null>(null);
  const [draft, setDraft] = useState<CaseJson | null>(null);
  useWorkload("病例建设", !!draft);
  const [advanced, setAdvanced] = useState(false);
  const [jsonText, setJsonText] = useState<Record<string, string>>({});
  const [issues, setIssues] = useState<{ valid?: boolean; issues: Issue[] } | null>(null);
  const [coverage, setCoverage] = useState<{
    missing_clinical_stages: string[];
    notice: string;
    score_basis?: ScoreBasis;
    source_basis?: {
      source_case_id: string; source_version: number; auto_inherited: boolean; notice: string;
      unmapped_basis_ids: string[];
      entries: { basis_id: string; title: string; kind: string; registered_for_copy: boolean }[];
    } | null;
  } | null>(null);
  const SCORE_BASIS_STATUS: Record<string, string> = {
    source_located: "已定位原文位置（待临床审核）",
    candidate_literature: "仅有候选文献（待核对原文）",
    existing_draft: "既有依据（未审核）",
    partial: "部分补齐",
    generic_only: "仅通用反馈规范",
    missing: "无当前版本依据",
    version_not_covered: "当前版本无专属依据（不借用新版）",
    unavailable: "依据清单不可用",
  };
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [publish, setPublish] = useState({ date: "", confirm: false });
  const [stopOpen, setStopOpen] = useState(false);
  const [stopReason, setStopReason] = useState("");
  const [stopConfirm, setStopConfirm] = useState(false);
  const [compareVersion, setCompareVersion] = useState<number | null>(null);
  const [versionDiff, setVersionDiff] = useState<VersionDiff | null>(null);
  const [rollbackOpen, setRollbackOpen] = useState(false);
  const [rollbackReason, setRollbackReason] = useState("");
  const [rollbackConfirm, setRollbackConfirm] = useState(false);
  const [releaseFilter, setReleaseFilter] = useState("");
  const [showVersions, setShowVersions] = useState(false);
  const [filter, setFilter] = useState(selected || "");
  const [deptFilter, setDeptFilter] = useState(department);
  const summary = useRef<HTMLDivElement>(null);
  const editor = useRef<HTMLElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const { busy, run } = useAction();
  void selected;

  // 获取当前选中科室的亚专科列表
  const currentDept = useMemo(() =>
    deptCatalog?.departments.find(d => d.code === draft?.department_code),
    [deptCatalog, draft?.department_code]);
  const departmentListed = Boolean(deptCatalog?.departments.some(d => d.code === draft?.department_code));
  const subspecialtyListed = Boolean(currentDept?.subspecialties.some(s => s.code === draft?.subspecialty_code));
  const deptName = (code?: string | null) => deptCatalog?.departments.find(d => d.code === code)?.name || code || "";
  const subName = (dept?: string | null, sub?: string | null) => {
    const department = deptCatalog?.departments.find(d => d.code === dept);
    return department?.subspecialties.find(s => s.code === sub)?.name || sub || "";
  };
  const versionPath = (v: Version) => {
    if (!v.department_code) return "未映射（待教师确认）";
    const child = v.subspecialty_code ? `/${subName(v.department_code, v.subspecialty_code)}` : "";
    const codes = v.subspecialty_code ? `${v.department_code}/${v.subspecialty_code}` : v.department_code;
    return `${deptName(v.department_code)}${child}（${codes}）`;
  };
  const reviewLabel = (v: Version) => {
    if (v.review_status === "published") {
      const credentialed = Boolean(v.reviewer && v.review_date && v.reviewer_account_id && v.reviewer_qualification_id);
      return credentialed ? "已发布，医学审核凭证齐备" : "已发布，审核凭证待核";
    }
    return REVIEW_STATUS[v.review_status] || v.review_status;
  };

  const grouped = useMemo(() => (versions || []).filter((v) => {
    if (releaseFilter && (v.review_status !== releaseFilter || v.source !== "teacher")) return false;
    if (deptFilter && v.department_code !== deptFilter) return false;
    const searchable = [
      v.title, v.case_id, v.public_id, v.specialty,
      deptName(v.department_code), subName(v.department_code, v.subspecialty_code),
    ].join(" ");
    return searchable.toLowerCase().includes(filter.toLowerCase());
  }).sort((a, b) => a.public_id.localeCompare(b.public_id) || b.version - a.version),
  [versions, filter, deptFilter, deptCatalog, releaseFilter]);
  if (!versions) return <Loading error={error} onRetry={reload} />;

  const path = (v: { case_id: string; version: number }) => `/api/teacher/cases/${enc(v.case_id)}/versions/${v.version}`;
  const loadEditor = (raw: CaseJson, meta: Version | null) => {
    editor.current?.scrollTo(0, 0);
    if (window.matchMedia("(max-width: 860px)").matches) editor.current?.scrollIntoView({block:"start"});
    setDraft(raw); setCurrent(meta); setIssues(null); setAdvanced(false); setAuditEvents([]);
    setCoverage(null);
    setJsonText(Object.fromEntries(ADVANCED.map(([k]) => [k, JSON.stringify(raw[k] ?? [], null, 2)])));
    setPublish({ date: "", confirm: false });
    setStopOpen(false); setStopReason(""); setStopConfirm(false);
    setCompareVersion(null); setVersionDiff(null);
    setRollbackOpen(false); setRollbackReason(""); setRollbackConfirm(false);
  };
  const open = (v: Version) => run("open", async () => {
    const [raw, cov, audit] = await Promise.all([
      get<CaseJson>(path(v)), get(path(v) + "/teaching-basis"), get<AuditEvent[]>(path(v) + "/audit"),
    ]);
    loadEditor(raw, v); setCoverage(cov); setAuditEvents(audit);
  });
  const set = (key: string, value: unknown) => setDraft((d) => ({ ...d!, [key]: value }));
  const compose = (): CaseJson => {
    const data = { ...draft! };
    if (advanced) for (const [k] of ADVANCED) data[k] = JSON.parse(jsonText[k]);
    data.learning_goals = (data.learning_goals || []).filter((x: string) => x.trim());
    data.sources = (data.sources || []).filter((x: string) => x.trim());
    data.hidden_diagnosis = (data.hidden_diagnosis || "").trim() || null;
    return data;
  };
  const validate = () => run("validate", async () => {
    let data: CaseJson;
    try { data = compose(); } catch { throw new ApiError(400, "高级配置不是有效的 JSON，尚未校验"); }
    setIssues(await request("POST", "/api/teacher/cases/validate", { public_id: "CASE-T-DRAFT", ...data }));
  });
  const save = () => run("save", async () => {
    let data: CaseJson;
    try { data = compose(); } catch { throw new ApiError(400, "高级配置不是有效的 JSON，尚未保存"); }
    if (!String(data.case_id || "").trim() || !String(data.title || "").trim()) throw new ApiError(400, "请填写病例编号和标题");
    try {
      const result = await request<Version & { issues: Issue[] }>("PUT", `/api/teacher/cases/${enc(data.case_id)}`, data);
      await reload();
      const list = await get<Version[]>("/api/teacher/cases");
      const meta = list.find((v) => v.case_id === result.case_id && v.version === result.version) || null;
      loadEditor(await get<CaseJson>(path(result)), meta);
      setCoverage(await get(path(result) + "/teaching-basis"));
      setAuditEvents(await get<AuditEvent[]>(path(result) + "/audit"));
      setIssues({ issues: result.issues });
      await reloadCoverage();
    } catch (e) {
      if (e instanceof ApiError && (e.detail as any)?.issues) setIssues({ valid: false, issues: (e.detail as any).issues });
      throw e;
    }
  }, "已保存为新版本草稿（尚未医学审核）");
  const transition = (action: string, body?: unknown) => current && run(action, async () => {
    await request("POST", `${path(current)}/${action}`, body);
    setReleaseFilter("");
    await reload();
    const list = await get<Version[]>("/api/teacher/cases");
    setCurrent(list.find((v) => v.case_id === current.case_id && v.version === current.version) || null);
    setAuditEvents(await get<AuditEvent[]>(path(current) + "/audit"));
    await reloadCoverage();
  }, "状态已更新");
  const stopVersion = () => current && run("stop", async () => {
    await mutate(`stop-case:${current.case_id}:${current.version}`, "POST",
      `/api/teacher/cases/${enc(current.case_id)}/versions/${current.version}/stop`, { reason: stopReason.trim() });
    await reload();
    const list = await get<Version[]>("/api/teacher/cases");
    setCurrent(list.find((v) => v.case_id === current.case_id && v.version === current.version) || null);
    setAuditEvents(await get<AuditEvent[]>(path(current) + "/audit"));
    setStopOpen(false); setStopReason(""); setStopConfirm(false);
    await reloadCoverage();
  }, "已停止该版本接受新训练，已有训练与评分保留");
  const resumeVersion = () => current && run("resume", async () => {
    await mutate(`resume-case:${current.case_id}:${current.version}`, "POST",
      `/api/teacher/cases/${enc(current.case_id)}/versions/${current.version}/resume`, { reason: stopReason.trim() });
    await reload();
    const list = await get<Version[]>("/api/teacher/cases");
    setCurrent(list.find((v) => v.case_id === current.case_id && v.version === current.version) || null);
    setAuditEvents(await get<AuditEvent[]>(path(current) + "/audit"));
    setStopOpen(false); setStopReason(""); setStopConfirm(false);
    await reloadCoverage();
  }, "已恢复该版本接受新训练，停止与恢复记录均保留在审计中");
  const caseVersions = current ? versions.filter((v) => v.case_id === current.case_id).sort((a, b) => a.version - b.version) : [];
  const hasLaterVersion = current ? caseVersions.some((v) => v.version > current.version) : false;
  const compareVersions = () => current && compareVersion !== null && run("compare", async () => {
    setVersionDiff(await get<VersionDiff>(`${path(current)}/diff?compare_version=${compareVersion}`));
  });
  const rollbackVersion = () => current && run("rollback", async () => {
    const result = await mutate<Version & { rollback_from_version: number; replayed: boolean }>(
      `rollback-case:${current.case_id}:${current.version}`,
      "POST",
      `${path(current)}/rollback`,
      { reason: rollbackReason.trim() },
    );
    await reload();
    const list = await get<Version[]>("/api/teacher/cases");
    const meta = list.find((v) => v.case_id === result.case_id && v.version === result.version) || null;
    const [raw, cov, audit] = await Promise.all([
      get<CaseJson>(path(result)),
      get(path(result) + "/teaching-basis"),
      get<AuditEvent[]>(path(result) + "/audit"),
    ]);
    loadEditor(raw, meta); setCoverage(cov); setAuditEvents(audit);
    await reloadCoverage();
  }, "已创建新的回退草稿；历史版本未改写，草稿须重新审核");
  const importFile = async (file: File) => {
    try {
      const raw = JSON.parse((await file.text()).replace(/^﻿/, ""));
      if (!raw || typeof raw !== "object" || !raw.title) throw new Error("文件必须是包含病例标题的对象");
      loadEditor(newDraft(raw), null);
    } catch (e) { setIssues({ valid: false, issues: [{ level: "error", code: "import", message: `无法读取病例：${(e as Error).message}` }] }); }
  };
  const download = () => {
    const blob = new Blob([JSON.stringify(compose(), null, 2)], { type: "application/json" });
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = exportName("教学病例", draft?.case_id); a.click();
  };
  const jump = (selector: string) => {
    const target = editor.current?.querySelector<HTMLElement>(selector);
    if (!target) return;
    target.tabIndex = -1;
    target.focus({preventScroll:true});
    target.scrollIntoView({block:"start"});
  };
  const byCase = new Map<string,Version>();
  for (const v of grouped) {
    const prior = byCase.get(v.public_id);
    const active = v.review_status === "published" && !v.training_stopped;
    const base = v.source === "fixture" && v.version !== 6;
    if (!prior || ((prior.review_status !== "published" || prior.training_stopped) &&
        (active || (prior.version === 6 && base && !v.training_stopped)))) {
      byCase.set(v.public_id, v);
    }
  }
  const visible = showVersions ? grouped : Array.from(byCase.values());
  const sample = visible[0];
  const published = versions.filter(v => v.review_status === "published");
  const examReady = available?.filter(c => !c.practice_only && c.review_status === "published");
  const latestPublished = published.filter(v => !published.some(other => other.case_id === v.case_id && other.version > v.version));
  const offering = departmentCoverage?.institution;
  const stopped = latestPublished.filter(v => v.training_stopped);
  const blocked = latestPublished.filter(v => !v.training_stopped && offering &&
    (!v.department_code || !offering.enabled_departments.includes(v.department_code)
     || (v.subspecialty_code && !offering.enabled_subspecialties.includes(v.subspecialty_code))));
  const isTeacherCase = current?.source === "teacher";
  const status = current?.review_status;
  const canReview = !qualificationError && qualifications?.account_linked && qualifications.records.some(q =>
    q.effective_status === "active" && q.department_code === current?.department_code &&
    q.subspecialty_code === current?.subspecialty_code && q.valid_from <= publish.date && publish.date <= q.valid_until);

  return (
    <div className="stack-lg">
      <div className="page-title">
        <h1>病例管理</h1>
        <div className="row">
          <button className="btn btn-link" onClick={() => summary.current?.scrollIntoView({block:"start"})}>统计与资质</button>
          <input ref={fileInput} type="file" accept="application/json,.json" hidden onChange={(e) => e.target.files?.[0] && importFile(e.target.files[0])} />
          <button className="btn" onClick={() => fileInput.current?.click()}>导入 JSON</button>
        </div>
      </div>
      <section className="release-shelf" aria-label="正式教学内容">
        <strong>教学发布</strong>
        {["draft", "validated", "under_review", "published"].map(key =>
          <button key={key} type="button" className="btn btn-sm" aria-pressed={releaseFilter === key}
            onClick={() => { setReleaseFilter(key === releaseFilter ? "" : key); setDeptFilter(""); setFilter(""); setShowVersions(true); }}>
            {REVIEW_STATUS[key]} · {versions.filter(v => v.source === "teacher" && v.review_status === key).length} 版
          </button>)}
        {catalogError ? <button className="btn btn-link" onClick={() => reloadAvailable()}>重新核对学生可见病例</button>
          : !available ? <span role="status">正在核对学生可见病例…</span> : <span role="status">可练习 {available.length} 例 · 已发布且开放 {examReady?.length} 例。
            {examReady?.length === 0 && !published.length && "暂无正式考核病例。复制范例并校验，送审通过后再发布。"}
          </span>}
        {examReady && (examReady.length === 0 || stopped.length + blocked.length > 0) &&
          <details className="release-readiness" open={examReady.length === 0}>
            <summary>考核病例开放检查</summary>
            {!offering?.configured && offering && <p>尚未配置院校科室。入门练习不能用于正式考核。</p>}
            {!published.length && <p>可从左侧选取范例，复制为新草稿。已有教师草稿可通过上方状态筛选继续处理。</p>}
            {stopped.map(v => <p key={v.case_id}><button className="btn-link btn" disabled={!!busy}
              onClick={() => open(v)}>{v.public_id} v{v.version} · 查看停训与恢复条件</button></p>)}
            {blocked.map(v => <p key={v.case_id}><button className="btn-link btn" disabled={!!busy}
              onClick={() => open(v)}>{v.public_id} v{v.version} · 检查科室：{versionPath(v)}</button></p>)}
            <button className="btn btn-sm" onClick={() => summary.current?.scrollIntoView({block:"start"})}>查看科室范围与审核资格</button>
            <button className="btn btn-sm" disabled={!!busy} onClick={() => run("refresh", async () => {
              await Promise.all([reload(), reloadCoverage(), reloadAvailable()]);
            })}>重新核对</button>
          </details>}
        {releaseFilter && <button type="button" className="btn btn-link" onClick={() => {setReleaseFilter(""); setShowVersions(false);}}>返回全部病例</button>}
      </section>
      <div className="split case-desk">
        <section className="panel case-index" aria-label="病例版本列表">
          <div className="panel-head">
            <div className="spread"><h3>病例目录</h3><span className="faint" role="status">{byCase.size} 例 · {grouped.length} 版</span></div>
            <label className="row small"><input type="checkbox" checked={showVersions} onChange={e => setShowVersions(e.target.checked)}/>显示所有版本</label>
            <label className="control-caption" htmlFor="case-manager-search">病例、编号或科室</label><input type="search" id="case-manager-search" className="input" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="搜索病例版本" />
            <select className="select" value={deptFilter} onChange={(e) => setDeptFilter(e.target.value)} aria-label="按科室筛选">
              <option value="">全部科室</option>
              {deptFilter && !departmentCoverage?.departments.some(d => d.code === deptFilter) &&
                <option value={deptFilter}>{deptName(deptFilter)}</option>}
              {(departmentCoverage?.departments || []).map((department) => (
                <option key={department.code} value={department.code}>{department.code} {department.name}（{department.case_count} 病例）</option>
              ))}
            </select>
          </div>
          <div className="case-scroll" tabIndex={0} role="region" aria-label="浏览版本">
            {grouped.length === 0 && <div className="empty">
              {filter.trim()
                ? "没有匹配的病例版本。"
                : deptFilter
                  ? "所选科室已建档但没有病例；0 病例不计入统计，也不代表已有教学内容。"
                  : "没有匹配的病例版本。"}
            </div>}
            {visible.map((v) => (
              <button key={`${v.case_id}-${v.version}`} className="list-item" disabled={!!busy} aria-current={current?.case_id === v.case_id && current.version === v.version}
                onClick={() => open(v)}>
                <div className="spread"><b style={{ fontWeight: 500 }}>{v.public_id}　v{v.version}</b>
                  <span className="version-flags">{v.training_stopped && <span className="tag">已停止新训练</span>}
                    <span className={"status " + (STATUS_TONE[v.review_status] || "")}>{reviewLabel(v)}</span></span></div>
                <strong>{v.title}</strong>
                <span className="faint">{versionPath(v)}</span>
                <span className="faint">{v.specialty} · {v.source === "teacher" ? "教师病例" : "内置病例"}{v.source_case_id && `　来源 ${v.source_case_id} v${v.source_version}`}</span>
              </button>
            ))}
          </div>
        </section>
        <section className="case-editor" aria-label="病例详情" tabIndex={0} ref={editor}>
        {!draft ? <Panel title="病例预览" actions={sample && <>
          {sample.source === "fixture" && <button className="btn" disabled={!!busy} onClick={() => run("prepare", async () => {
            const copy = newDraft(await get<CaseJson>(path(sample)), true);
            const report = await request<{ valid: boolean; issues: Issue[] }>("POST", "/api/teacher/cases/validate", {public_id:"CASE-T-DRAFT", ...copy});
            loadEditor(copy, null);
            setIssues(report);
          })}>复制并预检</button>}
          <button className="btn btn-primary" disabled={!!busy} onClick={() => open(sample)}>打开此版本</button></>}>
          {!sample ? <div className="empty empty-action">暂无可预览的病例
            {(filter || deptFilter) && <button className="btn" onClick={() => {setFilter(""); setDeptFilter("");}}>清除筛选</button>}
          </div> : <div className="case-preview">
            <div><span className="tag">{sample.public_id} · v{sample.version}</span>
              <h2>{sample.title}</h2><span>{versionPath(sample)} · {reviewLabel(sample)}</span></div>
            <CaseBrief key={sample.case_id+":"+sample.version} version={sample}/>
            <div><h3>匹配的版本</h3><div className="preview-versions">
              {grouped.filter(v => v.case_id === sample.case_id).map(v =>
                <button className="btn" key={v.version} disabled={!!busy} onClick={() => open(v)}>v{v.version} · {reviewLabel(v)}</button>)}
            </div></div>
          </div>}
        </Panel> : (
          <div className="stack">
            <nav className="editor-jumps" aria-label="病例编辑分区">
              <button onClick={() => jump(".case-fields")}>基本资料</button>
              <button onClick={() => jump(".case-facts")}>症状与体征</button>
              <button onClick={() => jump(".case-exams")}>检查与回报</button>
              <button onClick={() => jump(".case-save")}>校验与保存</button>
              {!!coverage?.score_basis?.stages.length && <button onClick={() => jump(".case-basis")}>评分依据</button>}
              {current && <button onClick={() => jump(".case-release")}>审核与发布</button>}
            </nav>
            {deptCatalogError && <Msg tone="bad">科室目录读取失败：{String(deptCatalogError)}</Msg>}
            {deptCatalog && !deptCatalog.configured && <Msg tone="warn">部署尚未配置院校启用目录。教师无权修改此设置；请部署管理员运行 scripts/configure_department_catalog.py。</Msg>}
            {coverage?.missing_clinical_stages?.length && current ? <Msg tone="warn">反馈链仍缺少专科临床依据：{coverage.missing_clinical_stages.join("、")}；评分依据候选见下方展开表，候选不等于已审核。</Msg> : null}
            {coverage?.source_basis && coverage.source_basis.entries.length > 0 && (
              <Msg tone={coverage.source_basis.unmapped_basis_ids.length ? "warn" : "ok"}>
                来源 {coverage.source_basis.source_case_id} v{coverage.source_basis.source_version} 的教学依据 {coverage.source_basis.entries.length} 条，
                已为本副本显式登记 {coverage.source_basis.entries.length - coverage.source_basis.unmapped_basis_ids.length} 条
                {coverage.source_basis.unmapped_basis_ids.length ? `，未登记：${coverage.source_basis.unmapped_basis_ids.join("、")}` : ""}。{coverage.source_basis.notice}
              </Msg>
            )}
            <Panel className="case-fields" title={current ? `${current.public_id}　v${current.version}　${reviewLabel(current)}` : "新草稿（未保存）"} actions={<>
              {current && <button className="btn " onClick={() => loadEditor(newDraft(draft, true), null)}>复制为新草稿</button>}
              <button className="btn " onClick={download}>下载 JSON</button></>}>
              <div className="stack">
                <CaseCoach compose={compose}/>
                {draft.source_case_id && <Msg tone="info">来源病例：{draft.source_case_id} v{draft.source_version}。保存后该来源不可更改。</Msg>}
                <div className="form-grid">
                  <label className="field"><span>病例编号</span><input className="input mono" value={draft.case_id || ""} onChange={(e) => set("case_id", e.target.value)} />
                    <small>3–40 位字母、数字、短横线或下划线</small></label>
                  <label className="field"><span>病例标题</span><input className="input" value={draft.title || ""} onChange={(e) => set("title", e.target.value)} /></label>
                  <label className="field"><span>科室</span>
                    <select className="select" value={draft.department_code || ""} onChange={(e) => {
                      const dept = e.target.value || null;
                      setDraft((d) => ({ ...d!, department_code: dept, subspecialty_code: null }));
                    }}>
                      <option value="">未选择</option>
                      {draft.department_code && !departmentListed && <option value={draft.department_code} disabled>历史分类 {draft.department_code}（当前未启用）</option>}
                      {(deptCatalog?.departments || []).map((d) => <option key={d.code} value={d.code}>{d.name}</option>)}
                    </select>
                    <small>发布前须选择科室</small>
                  </label>
                  <label className="field"><span>亚专科</span>
                    <select className="select" value={draft.subspecialty_code || ""} onChange={(e) => set("subspecialty_code", e.target.value || null)}
                      disabled={!currentDept || currentDept.subspecialties.length === 0}>
                      <option value="">未选择</option>
                      {draft.subspecialty_code && !subspecialtyListed && <option value={draft.subspecialty_code} disabled>历史分类 {draft.subspecialty_code}（当前未启用）</option>}
                      {(currentDept?.subspecialties || []).map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}
                    </select>
                    <small>{currentDept && currentDept.subspecialties.length > 0 ? "发布前必须选择" : "该科室无已配置亚专科，可按科室级分类"}</small>
                  </label>
                  <label className="field"><span>专科（原字段）</span><input className="input" value={draft.specialty || ""} onChange={(e) => set("specialty", e.target.value)} />
                    <small>保留展示兼容，优先使用科室/亚专科</small></label>
                  <label className="field"><span>适用人群</span><input className="input" value={draft.target_population || ""} onChange={(e) => set("target_population", e.target.value)} /></label>
                  <label className="field"><span>主诉</span><input className="input" value={draft.chief_complaint || ""} onChange={(e) => set("chief_complaint", e.target.value)} /></label>
                  <label className="field"><span>隐藏参考诊断（仅教师可见）</span><input className="input" value={draft.hidden_diagnosis || ""} onChange={(e) => set("hidden_diagnosis", e.target.value)} /></label>
                  <label className="field full"><span>教学目标（每行一项）</span><textarea className="textarea" style={{ minHeight: 70 }} value={(draft.learning_goals || []).join("\n")} onChange={(e) => set("learning_goals", e.target.value.split("\n"))} /></label>
                </div>
                {!advanced && <>
                  <h4 className="case-facts">症状与体征（{(draft.facts || []).length} 条）</h4>
                  <p className="faint">患者仅在问题命中触发词时回答该条，多个触发词用“、”分隔。</p>
                  <div className="table-wrap"><table className="table edit-table">
                    <thead><tr><th style={{ width: 110 }}>字段</th><th>患者回答</th><th style={{ width: "30%" }}>询问触发词</th><th>知晓</th></tr></thead>
                    <tbody>{(draft.facts || []).map((f: any, i: number) => (
                      <tr key={f.fact_id}>
                        <td className="small">{f.field}<div className="faint mono">{f.fact_id}</div></td>
                        <td><textarea className="textarea" value={f.content} onChange={(e) => set("facts", draft.facts.map((x: any, j: number) => j === i ? { ...x, content: e.target.value } : x))} /></td>
                        <td><textarea className="textarea" value={(f.disclosure_triggers || []).join("、")} onChange={(e) => set("facts", draft.facts.map((x: any, j: number) => j === i ? { ...x, disclosure_triggers: e.target.value.split("、").map((t) => t.trim()).filter(Boolean) } : x))} /></td>
                        <td><input type="checkbox" checked={f.patient_known !== false} onChange={(e) => set("facts", draft.facts.map((x: any, j: number) => j === i ? { ...x, patient_known: e.target.checked } : x))} aria-label="患者知晓" /></td>
                      </tr>))}</tbody>
                  </table></div>
                  <h4 className="case-exams">检查与回报（{(draft.exams || []).length} 项）</h4>
                  <div className="table-wrap"><table className="table edit-table">
                    <thead><tr><th style={{ width: 160 }}>检查名称</th><th>结果内容</th><th style={{ width: 100 }}>回报（分钟）</th><th>已配置</th></tr></thead>
                    <tbody>{(draft.exams || []).map((x: any, i: number) => (
                      <tr key={x.exam_id}>
                        <td><input className="input" value={x.standard_name} onChange={(e) => set("exams", draft.exams.map((y: any, j: number) => j === i ? { ...y, standard_name: e.target.value } : y))} /></td>
                        <td><textarea className="textarea" value={x.result || ""} onChange={(e) => set("exams", draft.exams.map((y: any, j: number) => j === i ? { ...y, result: e.target.value || null } : y))} /></td>
                        <td><input className="input num" type="number" min={0} value={x.return_after_minutes} onChange={(e) => set("exams", draft.exams.map((y: any, j: number) => j === i ? { ...y, return_after_minutes: Math.max(0, Number(e.target.value) || 0) } : y))} /></td>
                        <td><input type="checkbox" checked={x.configured !== false} onChange={(e) => set("exams", draft.exams.map((y: any, j: number) => j === i ? { ...y, configured: e.target.checked } : y))} aria-label="已配置结果" /></td>
                      </tr>))}</tbody>
                  </table></div>
                </>}
                <label className="check"><input type="checkbox" checked={advanced} onChange={(e) => {
                  if (e.target.checked) setJsonText(Object.fromEntries(ADVANCED.map(([k]) => [k, JSON.stringify(draft[k] ?? [], null, 2)])));
                  setAdvanced(e.target.checked);
                }} />编辑完整结构化配置（JSON，优先于上方表格）</label>
                {advanced && <div className="stack">
                  <Msg tone="info">检查须显式开单；即时演进的触发名须对应某项处置的 trigger，延误规则须指定已配置检查。处置评分可配置 required_prior_exam_ids。程序校验不代表医学审核。</Msg>
                  {ADVANCED.map(([k, label]) => <label key={k} className={"field case-" + k}><span>{label}（{k}）</span>
                    <textarea className="textarea mono" style={{ minHeight: 160 }} value={jsonText[k] || ""} onChange={(e) => setJsonText({ ...jsonText, [k]: e.target.value })} /></label>)}
                </div>}
                <label className="field"><span>来源说明（每行一项）</span><textarea className="textarea" style={{ minHeight: 60 }} value={(draft.sources || []).join("\n")} onChange={(e) => set("sources", e.target.value.split("\n"))} /></label>
                {issues && <div className="stack">
                  {issues.valid && <Msg tone="ok">结构校验通过。结构校验不代表医学审核。</Msg>}
                  {issues.issues.map((i, n) => <Msg key={n} tone={i.level === "error" ? "bad" : "warn"}>{i.message}</Msg>)}
                </div>}
                <div className="actions">
                  <button className="btn case-save" disabled={busy !== null} onClick={validate}>校验病例</button>
                  <button className="btn btn-primary" disabled={busy !== null} onClick={save}>{busy === "save" ? "保存中…" : "保存为新版本草稿"}</button>
                </div>
              </div>
            </Panel>
            {coverage && coverage.score_basis && coverage.score_basis.stages.length > 0 && (
              <Panel className="case-basis"
                title="评分环节依据（按评分项展开）"
                actions={<span className="faint">
                  已定位 {coverage.score_basis.summary.items_with_specific_location} / 候选 {coverage.score_basis.summary.items_with_candidate_literature} / 既有 {coverage.score_basis.summary.items_existing_draft} / 缺失 {coverage.score_basis.summary.items_missing}；
                  待临床审核环节 {coverage.score_basis.summary.stages_pending_clinical_review}
                </span>}
              >
                <div className="stack">
                  <div className="faint">{coverage.score_basis.notice}</div>
                  {coverage.score_basis.stages.map((stage) => (
                    <details key={stage.stage} open>
                      <summary>
                        <b>{stage.stage}</b>　<span className="tag">{SCORE_BASIS_STATUS[stage.status] || stage.status}</span>
                      </summary>
                      <div className="table-wrap">
                        <table className="table">
                          <thead><tr><th>评分项</th><th className="num">分值</th><th>状态</th><th>依据、适用条件与待核问题</th></tr></thead>
                          <tbody>
                            {stage.items.map((item) => (
                              <tr key={item.item_id}>
                                <td>{item.description}<div className="faint mono">{item.item_id}</div></td>
                                <td className="num">{item.weight}</td>
                                <td>{SCORE_BASIS_STATUS[item.status] || item.status}</td>
                                <td>
                                  {item.basis.length === 0
                                    ? <span className="faint">{item.missing_reason || "无当前版本依据"}；不借用其他版本。</span>
                                    : item.basis.map((basis) => (
                                      <div key={basis.basis_id} style={{ marginBottom: 8 }}>
                                        <b>{basis.title}</b>
                                        <div className="faint">
                                          {basis.sources.map((source) => (
                                            <span key={source.source_id} style={{ marginRight: 10 }}>
                                              {source.url ? <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a> : source.title}
                                              {` · ${source.version_or_date} · ${source.locator}`}
                                              {source.located_reference ? ` · 具体位置：${source.located_reference}` : ""}
                                              {source.relation === "candidate" ? "（新增候选，待审核）" : ""}
                                            </span>
                                          ))}
                                        </div>
                                        <div className="faint">来源质量：{basis.source_quality}　来源已解析：{basis.source_resolved ? "是" : "否"}</div>
                                        <div className="small">{basis.support}</div>
                                        <div className="faint">适用：{basis.conditions}　例外：{basis.exceptions}</div>
                                        {basis.teaching_setting && <div className="faint">项目教学设定：{basis.teaching_setting}</div>}
                                        <div className="faint">审核状态：{basis.review_status} / {basis.clinical_review_status}</div>
                                        {basis.pending_questions.length > 0 && <div className="small">待临床回答：{basis.pending_questions.join("；")}</div>}
                                      </div>
                                    ))}
                                  {item.pending_questions.length > 0 && item.basis.length === 0 &&
                                    <div className="small">待临床回答：{item.pending_questions.join("；")}</div>}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                      {stage.pending_questions.length > 0 && <div className="faint">本环节待临床问题：{stage.pending_questions.join("；")}</div>}
                    </details>
                  ))}
                </div>
              </Panel>
            )}
            {current && <Panel className="case-release" title="审核与发布">
              {!isTeacherCase ? <p className="faint">内置病例不能直接送审。请“复制为新草稿”并保存后，再进行校验和送审。</p> : (
                <div className="stack">
                  <div className="row">
                    {["draft", "validated", "under_review", "published"].map((s, i) => <span key={s} className="row"><span className="tag" style={status === s ? { borderColor: "var(--cyan)", color: "var(--cyan)", fontWeight: 600 } : undefined}>{i + 1}. {REVIEW_STATUS[s]}</span>{i < 3 && <span className="faint">→</span>}</span>)}
                  </div>
                  <div className="row">
                    {status === "draft" && <button className="btn" disabled={busy !== null} onClick={() => transition("validate")}>标记结构校验通过</button>}
                    {status === "validated" && <button className="btn btn-primary" disabled={busy !== null} onClick={() => transition("submit-review")}>提交医学审核</button>}
                    {(status === "validated" || status === "under_review") && <button className="btn" disabled={busy !== null} onClick={() => transition("withdraw")}>撤回为草稿</button>}
                  </div>
                  {status === "under_review" && <div className="stack">
                    <Msg tone="warn">仅在真实医学审核完成后填写。结构校验或程序测试不属于医学审核。</Msg>
                    <div className="form-grid">
                      <div className="field"><span>绑定审核人</span><b>{qualificationError ? "资质读取失败" : qualifications?.display_name || "未绑定"}</b></div>
                      <label className="field"><span>审核日期</span><input className="input" type="date" max={qualifications?.server_today} value={publish.date} onChange={(e) => setPublish({ ...publish, date: e.target.value })} /></label>
                    </div>
                    <label className="check"><input type="checkbox" checked={publish.confirm} onChange={(e) => setPublish({ ...publish, confirm: e.target.checked })} />我确认该版本已由上述人员完成真实医学审核</label>
                    {!canReview && <Msg tone="warn">发布需要与本病例科室、亚专科匹配的有效资质，审核日期也须在有效期内。提交时服务器会再次校验。</Msg>}
                    <div><button className="btn btn-primary" disabled={!publish.confirm || !canReview || !publish.date || busy !== null}
                      onClick={() => transition("publish", { review_date: publish.date, confirm_medical_review: true })}>确认审核并发布</button></div>
                  </div>}
                  {status === "published" && stopOpen &&
                    <TrainingImpactList key={path(current)} url={path(current)} version={current.version} />}
                  {status === "published" && (current.training_stopped ? (
                    <div className="stack">
                      <Msg tone="warn">此版本已停止接受新训练（{current.public_id} v{current.version}）：操作者 {current.stopped_by}，时间 {fmtTime(current.stopped_at)}，原因：{current.stop_reason}。已有训练与封存评分仍可按原版本回看。</Msg>
                      {!stopOpen && <div>
                        <button className="btn" disabled={busy !== null} onClick={() => setStopOpen(true)}>恢复新训练</button>
                      </div>}
                      {stopOpen && <div className="stack">
                        <Msg tone="warn">将对 {current.public_id} v{current.version} 恢复接受新训练。停止记录保留在审计中；科室未启用时仍不能开始新训练。</Msg>
                        <label className="field"><span>恢复原因（教师可见）</span>
                          <textarea className="textarea" maxLength={500} value={stopReason} onChange={(e) => setStopReason(e.target.value)} /></label>
                        <label className="check"><input type="checkbox" checked={stopConfirm} onChange={(e) => setStopConfirm(e.target.checked)} />我确认恢复该版本接受新训练</label>
                        <div className="row">
                          <button className="btn btn-primary" disabled={!stopReason.trim() || !stopConfirm || busy !== null}
                            onClick={resumeVersion}>{busy === "resume" ? "恢复中…" : "确认恢复新训练"}</button>
                          <button className="btn" disabled={busy !== null} onClick={() => { setStopOpen(false); setStopReason(""); setStopConfirm(false); }}>取消</button>
                        </div>
                      </div>}
                    </div>
                  ) : (
                    <div className="stack">
                      <Msg tone="ok">此版本已发布（审核人 {current.reviewer}，{current.review_date}）。需要修改时请复制为新草稿。</Msg>
                      {!stopOpen && <div>
                        <button className="btn" disabled={busy !== null} onClick={() => setStopOpen(true)}>停止新训练</button>
                      </div>}
                      {stopOpen && <div className="stack">
                        <Msg tone="warn">将对 {current.public_id} v{current.version} 停止接受新训练。不会删除病例、不会改写医学审核结论、不会解封已封存评分；已有训练与评分保留。</Msg>
                        <label className="field"><span>停止原因（教师可见）</span>
                          <textarea className="textarea" maxLength={500} value={stopReason} onChange={(e) => setStopReason(e.target.value)} /></label>
                        <label className="check"><input type="checkbox" checked={stopConfirm} onChange={(e) => setStopConfirm(e.target.checked)} />我确认停止该版本接受新训练</label>
                        <div className="row">
                          <button className="btn btn-primary" disabled={!stopReason.trim() || !stopConfirm || busy !== null}
                            onClick={stopVersion}>{busy === "stop" ? "停止中…" : "确认停止新训练"}</button>
                          <button className="btn" disabled={busy !== null} onClick={() => { setStopOpen(false); setStopReason(""); setStopConfirm(false); }}>取消</button>
                        </div>
                      </div>}
                    </div>
                  ))}
                </div>
              )}
            </Panel>}
            {current?.source === "teacher" && <Panel title="病例操作审计">
              {auditEvents.length === 0 ? <div className="empty">未发现已记录的操作事件；功能启用前的历史操作可能未留痕</div> : <div className="stack">
                {auditEvents.map((event, index) => <div className="spread" key={`${event.action}-${event.occurred_at}-${index}`}>
                  <div><b>{AUDIT_LABEL[event.action] || event.action}</b>
                    {event.status_from && event.status_to && <span className="faint">　{REVIEW_STATUS[event.status_from] || event.status_from} → {REVIEW_STATUS[event.status_to] || event.status_to}</span>}
                    {event.rollback_from_version && <div className="faint">回退来源：v{event.rollback_from_version}</div>}
                    {event.reviewer_label && <div className="faint">审核人：{event.reviewer_label}（{event.reviewer_qualification_id ? "已绑定账号与外部核验登记资质" : "历史声明，未绑定资质记录"}）</div>}
                    {event.reason && <div className="faint">原因：{event.reason}</div>}
                  </div>
                  <span className="faint">{fmtAuditTime(event.occurred_at)} · {event.actor_id}</span>
                </div>)}
              </div>}
            </Panel>}
            {current?.source === "teacher" && <Panel title="版本比较与回退">
              <div className="stack">
                <p className="faint">版本比较只展示内容字段差异。回退会从所选历史版创建一个新的草稿版本，不修改历史或已发布版本，也不会自动发布；新草稿仍须完成结构校验和真实医学审核。</p>
                <div className="row">
                  <label className="field"><span>与当前版本比较</span>
                    <select className="select" value={compareVersion ?? ""} onChange={(e) => {
                      setCompareVersion(e.target.value ? Number(e.target.value) : null);
                      setVersionDiff(null);
                    }}>
                      <option value="">选择历史版本</option>
                      {caseVersions.filter((v) => v.version !== current.version).map((v) =>
                        <option key={v.version} value={v.version}>v{v.version} · {REVIEW_STATUS[v.review_status] || v.review_status}</option>)}
                    </select>
                  </label>
                  <button className="btn" disabled={compareVersion === null || busy !== null} onClick={compareVersions}>比较版本</button>
                </div>
                {versionDiff && <div className="stack" aria-live="polite">
                  <b>v{versionDiff.from_version} → v{versionDiff.to_version} · {versionDiff.changes.length} 个内容字段变化</b>
                  {versionDiff.changes.length === 0 ? <div className="empty">内容字段相同</div> : versionDiff.changes.map((change) => (
                    <details key={change.field}>
                      <summary className="mono">{change.field}</summary>
                      <div className="form-grid">
                        <div><span className="small">旧值</span><pre className="mono" style={{ maxHeight: 220, overflow: "auto", whiteSpace: "pre-wrap" }}>{JSON.stringify(change.before, null, 2)}</pre></div>
                        <div><span className="small">新值</span><pre className="mono" style={{ maxHeight: 220, overflow: "auto", whiteSpace: "pre-wrap" }}>{JSON.stringify(change.after, null, 2)}</pre></div>
                      </div>
                    </details>
                  ))}
                </div>}
                {hasLaterVersion && !rollbackOpen && <button className="btn" disabled={busy !== null} onClick={() => setRollbackOpen(true)}>从当前历史版本创建回退草稿</button>}
                {rollbackOpen && hasLaterVersion && <div className="stack">
                  <Msg tone="warn">将以当前所选 v{current.version} 的内容创建新草稿。不会覆盖其他版本；须重新校验和完成真实医学审核后才能发布。</Msg>
                  <label className="field"><span>回退原因（教师可见）</span>
                    <textarea className="textarea" maxLength={500} value={rollbackReason} onChange={(e) => setRollbackReason(e.target.value)} /></label>
                  <label className="check"><input type="checkbox" checked={rollbackConfirm} onChange={(e) => setRollbackConfirm(e.target.checked)} />我确认创建一个新的未审核草稿</label>
                  <div className="row">
                    <button className="btn btn-primary" disabled={!rollbackReason.trim() || !rollbackConfirm || busy !== null} onClick={rollbackVersion}>
                      {busy === "rollback" ? "创建中…" : "确认创建回退草稿"}
                    </button>
                    <button className="btn" disabled={busy !== null} onClick={() => { setRollbackOpen(false); setRollbackReason(""); setRollbackConfirm(false); }}>取消</button>
                  </div>
                </div>}
              </div>
            </Panel>}
          </div>
        )}
        </section>
      </div>
      <div className="case-summary" ref={summary}>
        <span className="small"><span className="faint">唯一病例</span> <b>{new Set(versions.map((v) => v.case_id)).size}</b></span>
        <span className="small"><span className="faint">病例版本</span> <b>{versions.length}</b></span>
        <span className="small"><span className="faint">教师病例</span> <b>{versions.filter((v) => v.source === "teacher").length}</b></span>
        <span className="small"><span className="faint">草稿</span> <b>{versions.filter((v) => v.review_status === "draft").length}</b></span>
        <span className="small"><span className="faint">结构校验通过</span> <b>{versions.filter((v) => v.review_status === "validated").length}</b></span>
        <span className="small"><span className="faint">待医学审核</span> <b>{versions.filter((v) => v.review_status === "under_review").length}</b></span>
        <span className="small"><span className="faint">已发布</span> <b>{versions.filter((v) => v.review_status === "published").length}</b></span>
        <span className="small"><span className="faint">有完整训练证据（任意版本）</span> <b>{departmentCoverage?.totals.cases_with_full_training_evidence ?? "暂无数据"}</b></span>
        <span className="small"><span className="faint">最新版本有完整证据</span> <b>{departmentCoverage?.totals.cases_with_latest_full_training_evidence ?? "暂无数据"}</b></span>
        <span className="small"><span className="faint">已医学审核</span> <b>{departmentCoverage?.totals.cases_with_medical_review ?? "暂无数据"}</b></span>
      </div>
      {departmentCoverage && <Panel
        title="科室—病例覆盖清单"
        actions={<span className="faint">按院校配置统计 · 训练记录不等于医学审核</span>}
      >
        <div className="stack">
          {!departmentCoverage.institution.configured && <Msg tone="warn">
            院校科室启用清单尚未配置：{departmentCoverage.institution.status}。
            参考目录项不代表已启用，也不能据此认定医院实际开设科室。
          </Msg>}
          <div className="row" style={{ gap: 22, flexWrap: "wrap" }}>
            <span className="small"><span className="faint">参考目录</span> <b>{departmentCoverage.totals.level_1_selectable} 个一级 / {departmentCoverage.totals.level_2_selectable} 个可选二级</b></span>
            <span className="small"><span className="faint">公开口径</span> <b>34/{departmentCoverage.totals.level_2_public_reported}</b></span>
            <span className="small"><span className="faint">病例去重</span> <b>{departmentCoverage.totals.cases_unique} 例 / {departmentCoverage.totals.case_versions} 版</b></span>
            <span className="small"><span className="faint">有病例科室</span> <b>{departmentCoverage.totals.departments_with_cases} 个一级 / {departmentCoverage.totals.subspecialty_paths_with_cases} 条二级路径</b></span>
          </div>
          <div className="table-wrap coverage-table" role="region" aria-label="科室病例覆盖明细" tabIndex={0}><table className="table">
            <thead><tr><th>病例</th><th>版本</th><th>医院科室路径</th><th>主诉</th><th>完整训练（最新版本）</th><th>发布/审核状态</th></tr></thead>
            <tbody>{departmentCoverage.cases.map((item) => (
              <tr key={item.case_id}>
                <td><b>{item.public_id}</b><div className="faint mono">{item.case_id}</div></td>
                <td>v{item.latest_version}<div className="faint">共 {item.version_count} 版</div></td>
                <td>{item.department_path}</td>
                <td>{item.chief_complaint}</td>
                <td>
                  {item.latest_full_training_evidence
                    ? "最新版本有完整证据"
                    : item.historical_full_training_evidence ? "历史版本有记录" : "待补"}
                </td>
                <td>{item.latest.review_status_label}</td>
              </tr>))}</tbody>
          </table></div>
          <details>
            <summary className="faint">
              无病例科室：{departmentCoverage.totals.selectable_level_1_without_cases} 个一级
              / {departmentCoverage.totals.selectable_level_2_without_cases} 个二级（0 病例，不计入统计）
            </summary>
            <div className="row" style={{ flexWrap: "wrap", gap: 8, paddingTop: 8 }}>
              {departmentCoverage.departments.filter((department) => department.case_count === 0).map((department) => (
                <span className="tag" key={department.code}>{department.code} {department.name}（0）</span>
              ))}
            </div>
          </details>
          <details>
            <summary>科室病例建设优先级</summary>
            <p>按参考科目统计，院内调整的归属单独列示。优先为已启用且没有病例的科室建例。</p>
            {departmentCoverage.departments.map(d => <details key={d.code}>
              <summary>{d.code} {d.organization?.name || d.name} · {d.construction_priority || d.enabled_state}</summary>
              {d.subspecialties.map(s => <p key={s.code}>{s.code} {s.organization?.name || s.name}
                {s.organization?.parent && s.organization.parent !== d.code ? "（院内归属："+s.organization.parent+"）" : ""}
                · {s.case_count} 例 · {s.construction_priority || s.enabled_state}</p>)}
            </details>)}
          </details>
          <details>
            <summary>地方登记编码参考（不自动启用）</summary>
            {departmentCoverage.unresolved.map(s => <p key={s.item_key}>{s.name}
              {s.local_registration_code ? <a href={s.local_registration_source} target="_blank" rel="noreferrer">{s.local_registration_code}</a> : s.disposition}</p>)}
          </details>
          <div className="faint">
            {departmentCoverage.totals.coded_rows_verified} 个编码已核对，另 {departmentCoverage.totals.candidate_unresolved} 个候选项的统计归属待核；算术合计 {departmentCoverage.totals.arithmetic_total}，尚不能确认这些地方登记项是否计入全国总数。
          </div>
        </div>
      </Panel>}
      <Panel title="当前账号的审核资质" actions={<button className="btn" onClick={() => { setPublish(p => ({ ...p, confirm: false })); void reloadQualifications(); }}>刷新资质</button>}>
        {qualificationError ? <Msg tone="bad">资质读取失败，暂不能发布。{qualificationError}</Msg> : !qualifications ? <Loading /> : <div className="stack">
          <p>绑定审核人：{qualifications.account_linked ? qualifications.display_name : "未绑定有效教师账号"}。资质由获授权本机操作人员登记，外部人工核验由其负责；系统不自动核验执业资格。</p>
          {qualifications.records.length === 0 && <Msg tone="warn">暂无审核资质记录，不能发布病例。</Msg>}
          {qualifications.records.map(q => <div key={q.qualification_id}>{QUALIFICATION_STATUS[q.effective_status] || q.effective_status} · 科室 {q.department_code}{q.subspecialty_code && ` / ${q.subspecialty_code}`} · {q.valid_from} 至 {q.valid_until}</div>)}
        </div>}
      </Panel>
    </div>
  );
}

function CaseCoach({ compose }: { compose: () => CaseJson }) {
  let data: CaseJson;
  try { data = compose(); } catch { return <Msg tone="warn">修正高级配置后可继续生成备课提纲。</Msg>; }
  const issues: string[] = [];
  const rows = (key: string): CaseJson[] => Array.isArray(data[key]) ? data[key].filter(Boolean) : [];
  const questions = rows("facts").filter(f => f.patient_known !== false && f.current !== false);
  const exams = rows("exams").filter(e => e.configured !== false);
  const stages = ["病史采集", "检查选择", "鉴别诊断", "诊断", "治疗"];
  const missing = stages.filter(stage => !rows("rubric").some(i => i.stage === stage && i.weight > 0));
  if (!data.chief_complaint?.trim()) issues.push("补充患者开场主诉");
  if (data.hidden_diagnosis && [data.title, data.chief_complaint].some(t => String(t).includes(data.hidden_diagnosis)))
    issues.push("标题或主诉含参考诊断，检查是否提前揭示答案");
  if (!data.learning_goals.length) issues.push("写明希望学生完成的具体操作");
  if (!questions.length) issues.push("增加患者能回答的病史");
  for (const f of questions) if (!f.disclosure_triggers?.length || !f.content?.trim?.())
    issues.push((f.field || f.fact_id || "病史") + "：补充触发词与患者原话");
  if (!exams.length) issues.push("设置可回报的检查");
  for (const e of exams) if (!e.result?.trim?.()) issues.push((e.standard_name || "检查") + "：补充结果");
  if (!rows("treatments").length) issues.push("设置可执行的处置选项");
  if (missing.length) issues.push("补充评分依据：" + missing.join("、"));
  const outline = [
    "开场：" + (data.chief_complaint || "请补充主诉"),
    ...data.learning_goals.map((goal: string) => "教学目标：" + goal),
    ...questions.slice(0, 4).map(f => "追问：" + (f.field || "病史") + "；核对：" + (f.content || "待补充")),
    ...exams.slice(0, 3).map(e => "读报告：" + e.standard_name + "；讨论其对鉴别诊断的影响"),
    "讲评：请学生说明处置依据、替代方案及复评时间。"
  ].join("\n");
  return <details className="coach">
    <summary>备课助手 · {issues.length ? issues.length + " 处建议" : "查看提纲"}</summary>
    {issues.length > 0 && <ul>{issues.map((text, i) => <li key={i}>{text}</li>)}</ul>}
    <label className="field"><span>教师备课提纲（随草稿更新）</span>
      <textarea className="textarea" rows={6} readOnly value={outline} onFocus={e => e.target.select()}/></label>
  </details>;
}
