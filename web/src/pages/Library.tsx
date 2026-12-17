import { useEffect, useMemo, useState } from "react";
import { Icon } from "../icons";
import { enc, get, request } from "../api";
import { navigate } from "../App";
import type { CaseSummary, DepartmentCatalog } from "../types";
import { patientLine } from "../types";
import { Loading, useAction, useLoad } from "../ui";

const modes = [
  { id: "", name: "基础训练", hint: "从主要症状入手，完成问诊、检查和诊疗决策。" },
  { id: "进阶", name: "进阶练习", hint: "从生活变化中追问症状，关注鉴别线索和功能影响。" },
  { id: "深度情境", name: "深度情境", hint: "结合患者背景、顾虑和专科细节问诊，留意病情变化。" },
];

export function Library() {
  const { data, error, reload } = useLoad(() => get<CaseSummary[]>("/api/cases"), []);
  const { data: deptCatalog, error: deptCatalogError } = useLoad(() => get<DepartmentCatalog>("/api/department-catalog"), []);
  const [query, setQuery] = useState(() => new URLSearchParams(window.location.hash.split("?")[1] || "").get("query") || "");
  const [skill, setSkill] = useState("");
  const [mode, setMode] = useState("");
  const [level, setLevel] = useState("");
  const [department, setDepartment] = useState("");
  const [subspecialty, setSubspecialty] = useState("");
  const { busy, run } = useAction();

  // 当科室变化时，重置亚专科选择
  useEffect(() => {
    setSubspecialty("");
  }, [department]);

  // 获取当前选中科室的亚专科列表
  const currentDept = useMemo(() =>
    deptCatalog?.departments.find(d => d.code === department),
    [deptCatalog, department]);

  // 筛选后的病例列表
  const rows = useMemo(() => (data || [])
    .filter(c => !mode || (mode === "进阶" ? c.advanced : c.challenge))
    .map(c => c.variants?.[mode] ? { ...c, ...c.variants[mode] } : c)
    .filter(c => (!level || c.workload === level) && (!skill || c.skills?.includes(skill)))
    .filter((c) => !department || (!c.subspecialty_code && c.department_code === department) ||
      (c.subspecialty_code && deptCatalog?.departments.find(d => d.code === department)?.subspecialties.some(s => s.code === c.subspecialty_code)))
    .filter((c) => !subspecialty || c.subspecialty_code === subspecialty)
    .filter((c) => `${c.title}${c.public_id}${c.chief_complaint} ${c.specialty} ${c.department_terms?.join(" ") || ""}`.toLowerCase().includes(query.trim().toLowerCase()))
    .sort((a, b) => a.public_id.localeCompare(b.public_id)), [data, query, department, subspecialty, deptCatalog, mode, level, skill]);

  if (!data) return <Loading error={error} onRetry={reload} />;
  const start = (c: CaseSummary) => run(c.public_id, async () => {
    const created = await request<{ session_id: string }>("POST", `/api/sessions?case_id=${enc(c.public_id)}${mode === "深度情境" ? '&challenge=true' : mode === "进阶" ? '&advanced=true' : ''}`);
    navigate(`/training/${created.session_id}`);
  });
  const reset = () => { setDepartment(""); setSubspecialty(""); setQuery(""); setLevel(""); setSkill(""); };
  const available = modes.filter(m => !m.id || data.some(c => m.id === "进阶" ? c.advanced : c.challenge));
  return (
    <div className="stack-lg">
      <div className="library-heading">
        <div className="page-title">
          <h1>病例库 <small className="faint" role="status">{rows.length} 例</small></h1>
          {(department || query || level || skill) && <button className="btn btn-link" onClick={reset}>清除筛选</button>}
        </div>
        {data.some(c => c.starter) && <p className="review-focus">入门课程 · 从主诉出发，追问用药和过敏经历，记录支持与反对证据。这些合成病例仅用于练习。</p>}
        <section className="library-controls" aria-label="训练设置">
        {available.length > 1 && <div className="mode-bar">
          <div className="practice-modes" role="group" aria-label="训练模式">
            {available.map(m => <button key={m.id} type="button" aria-pressed={mode === m.id}
              onClick={() => setMode(m.id)} disabled={busy !== null}>{m.name}</button>)}
          </div>
          <span aria-live="polite"><Icon name="score"/>{available.find(m => m.id === mode)?.hint}</span>
        </div>}
        <div className="library-filters">
          <select className="select" value={department} onChange={(e) => setDepartment(e.target.value)} aria-label="科室">
            <option value="">全部科室</option>
            {(deptCatalog?.departments || []).map((d) => <option key={d.code} value={d.code}>{d.name}</option>)}
          </select>
          {currentDept && currentDept.subspecialties.length > 0 && (
            <select className="select" value={subspecialty} onChange={(e) => setSubspecialty(e.target.value)} aria-label="亚专科">
              <option value="">全部{currentDept.name}专业</option>
              {currentDept.subspecialties.map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}
            </select>
          )}
          <select aria-label="训练难度（任务量）" className="select" value={level} onChange={e=>setLevel(e.target.value)}>
            <option value="">全部任务量</option>
            {[...new Set(data.map(c=>c.workload))].filter(Boolean).map(v=><option key={v} value={v}>{v}任务量</option>)}
          </select>
          <select aria-label="学习目标" className="select" value={skill} onChange={e=>setSkill(e.target.value)}>
            <option value="">全部学习目标</option>{[...new Set(data.flatMap(c=>c.skills || []))].map(v=><option key={v}>{v}</option>)}
          </select>
          <div className="library-search"><label className="control-caption" htmlFor="library-search">主诉、专科或编号</label><input type="search" id="library-search" className="input" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="搜索" /></div>
        </div>
        </section>
      </div>
      {deptCatalogError && <div role="alert" className="empty">科室筛选暂不可用：{String(deptCatalogError)}</div>}
      {deptCatalog && !deptCatalog.configured && <div role="status" className="empty">尚无院校启用的科室目录；当前不能开始新训练。</div>}
      <section className="panel">
        <div className="table-wrap"><table className="table library-table">
          <thead><tr><th>编号</th><th>主诉</th><th>患者</th><th>专科</th><th>病例</th><th>审核</th><th className="num">操作</th></tr></thead>
          <tbody>{rows.map((c) => (
            <tr key={c.public_id}>
              <td className="mono" data-label="编号">{c.public_id}{(mode || !c.variants) && <span className="faint"> v{c.version}</span>}</td>
              <td data-label="主诉" style={{ fontWeight: 600 }}>{c.chief_complaint}</td>
              <td data-label="患者">{patientLine(c)}</td>
              <td data-label="专科">{c.specialty}</td>
              <td data-label="病例" className="muted">{c.advanced ? c.title.replace(/ · 基础$/, "") : c.title} <small>{c.advanced ? "合成练习" : c.workload + "任务量"}</small></td>
              <td data-label="审核">{c.review_status === "published" ? <span className="status ok">已审核</span> : <span className="status warn">教学草稿</span>}</td>
              <td className="num"><div className="library-actions">
                <button className="btn btn-primary" disabled={busy !== null} onClick={() => start(c)}>
                  {busy === c.public_id ? "创建中…" : "开始训练"}
                </button>
              </div></td>
            </tr>))}</tbody>
        </table></div>
        {rows.length === 0 && <div className="empty" role="status">
          {!deptCatalog?.configured ? "请联系教师确认院校科室配置。" :
            query.trim() || level || skill ? "没有匹配的病例，请更换关键词或清除筛选。" :
            department ? "该科室暂时没有可训练病例，请选择其他科室。" : "暂时没有可训练病例，请联系教师。"}
          {mode && <button className="btn" onClick={() => setMode("")}>返回基础训练</button>}
        </div>}
      </section>
    </div>
  );
}
