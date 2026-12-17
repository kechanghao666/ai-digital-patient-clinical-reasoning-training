import { useEffect, useMemo, useState } from "react";
import { enc, get, request } from "../api";
import { navigate } from "../App";
import type { CaseSummary, DepartmentCatalog } from "../types";
import { patientLine } from "../types";
import { Loading, useAction, useLoad } from "../ui";

export function Library() {
  const { data, error, reload } = useLoad(() => get<CaseSummary[]>("/api/cases"), []);
  const { data: deptCatalog, error: deptCatalogError } = useLoad(() => get<DepartmentCatalog>("/api/department-catalog"), []);
  const [query, setQuery] = useState(() => new URLSearchParams(window.location.hash.split("?")[1] || "").get("query") || "");
  const [skill, setSkill] = useState("");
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
    .map(c => c.variants?.[level] ? { ...c, ...c.variants[level] } : c)
    .filter(c => (!level || (level === '深度情境' && c.challenge) || c.workload === level || (level === '进阶' && c.advanced)) && (!skill || c.skills?.includes(skill)))
    .filter((c) => !department || (!c.subspecialty_code && c.department_code === department) ||
      (c.subspecialty_code && deptCatalog?.departments.find(d => d.code === department)?.subspecialties.some(s => s.code === c.subspecialty_code)))
    .filter((c) => !subspecialty || c.subspecialty_code === subspecialty)
    .filter((c) => `${c.title}${c.public_id}${c.chief_complaint} ${c.specialty} ${c.department_terms?.join(" ") || ""}`.toLowerCase().includes(query.trim().toLowerCase()))
    .sort((a, b) => a.public_id.localeCompare(b.public_id)), [data, query, department, subspecialty, deptCatalog, level, skill]);

  if (!data) return <Loading error={error} onRetry={reload} />;
  const start = (c: CaseSummary, advanced = false, challenge = false) => run(c.public_id, async () => {
    const created = await request<{ session_id: string }>("POST", `/api/sessions?case_id=${enc(c.public_id)}${challenge ? '&challenge=true' : advanced ? '&advanced=true' : ''}`);
    navigate(`/training/${created.session_id}`);
  });
  return (
    <div className="stack-lg">
      <div className="page-title library-heading">
        <h1>病例库 <small className="faint">{rows.length} 例</small></h1>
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
          <select aria-label="训练难度" className="select" value={level} onChange={e=>setLevel(e.target.value)}>
            <option value="">全部难度（按训练任务量）</option>{data.some(c => c.challenge) && <option>深度情境</option>}{[...new Set(data.flatMap(c=>c.advanced ? [c.workload, '进阶'] : [c.workload]))].filter(Boolean).map(v=><option key={v}>{v}</option>)}
          </select>
          <select aria-label="学习目标" className="select" value={skill} onChange={e=>setSkill(e.target.value)}>
            <option value="">全部学习目标</option>{[...new Set(data.flatMap(c=>c.skills || []))].map(v=><option key={v}>{v}</option>)}
          </select>
          <div className="library-search"><label className="control-caption" htmlFor="library-search">主诉、专科或编号</label><input id="library-search" className="input" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="搜索" /></div>
        </div>
      </div>
      {deptCatalogError && <div role="alert" className="empty">科室筛选暂不可用：{String(deptCatalogError)}</div>}
      {deptCatalog && !deptCatalog.configured && <div role="status" className="empty">尚无院校启用的科室目录；当前不能开始新训练。</div>}
      <section className="panel">
        <div className="table-wrap"><table className="table library-table">
          <thead><tr><th>编号</th><th>主诉</th><th>患者</th><th>专科</th><th>病例</th><th>审核</th><th>操作</th></tr></thead>
          <tbody>{rows.map((c) => (
            <tr key={c.public_id}>
              <td className="mono" data-label="编号">{c.public_id}{(level || !c.variants) && <span className="faint"> v{c.version}</span>}</td>
              <td data-label="主诉" style={{ fontWeight: 600 }}>{c.chief_complaint}</td>
              <td data-label="患者">{patientLine(c)}</td>
              <td data-label="专科">{c.specialty}</td>
              <td data-label="病例" className="muted">{c.advanced ? c.title.replace(/ · 基础$/, "") : c.title} <small>{c.advanced ? "合成练习" : c.workload}</small></td>
              <td data-label="审核">{c.review_status === "published" ? <span className="status ok">已审核</span> : <span className="status warn">教学草稿</span>}</td>
              <td className="num"><div className="library-actions">{c.challenge && (!level || level === "深度情境") && <button className="btn" disabled={busy !== null} onClick={() => start(c, false, true)}>深度情境</button>}{c.advanced && (!level || level === "进阶") && <button className="btn" disabled={busy !== null} onClick={() => start(c, true)}>进阶练习</button>}
                {level !== "深度情境" && (!c.advanced || level !== "进阶") && <button className="btn btn-primary" disabled={busy !== null} onClick={() => start(c)}>{busy === c.public_id ? "创建中…" : "开始训练"}</button>}</div></td>
            </tr>))}</tbody>
        </table></div>
        {rows.length === 0 && <div className="empty" role="status">
          {!deptCatalog?.configured ? "请联系教师确认院校科室配置。" :
            query.trim() || level || skill ? "没有匹配的病例，请更换关键词或清除筛选。" :
            department ? "该科室暂时没有可训练病例，请选择其他科室。" : "暂时没有可训练病例，请联系教师。"}
          {(department || query || level || skill) && <button className="btn" onClick={() => { setDepartment(""); setSubspecialty(""); setQuery(""); setLevel(""); setSkill(""); }}>清除筛选</button>}
        </div>}
      </section>
    </div>
  );
}
