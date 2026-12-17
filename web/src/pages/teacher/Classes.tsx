import { exportName } from "../../ui";
import { useState, type FormEvent } from "react";
import { enc, get, mutate, request } from "../../api";
import { navigate } from "../../App";
import type { CaseSummary, DepartmentCatalog } from "../../types";
import { downloadCsv, fmt, Loading, Msg, Panel, pct, useAction, useLoad } from "../../ui";

interface ClassRow { id: string; name: string; students: number; assignments: number; archived: boolean; created_at: number;
  course_id: string | null; course_name: string | null; }
interface SemesterRow { id: string; name: string; start_date: string | null; end_date: string | null; courses: number; }
interface CourseClass { id: string; name: string; students: number; assignments: number; }
interface CourseRow { id: string; name: string; semester_id: string | null; semester_name: string | null; classes: CourseClass[]; }
interface Member { id: string; username: string; display_name: string; disabled: boolean; must_change_password: boolean; trainings: number; sealed: number; average_ratio: number | null; }
interface GroupRow { id: string; name: string; member_ids: string[]; }
interface Progress { status: string; best_ratio: number | null; attempts: number; latest_sealed_session_id: string | null; needs_review: boolean; pending_session_id?: string; }
interface Task { id: string; title: string; case_public_id: string; due_date: string | null; note: string; group_id: string | null; group: string | null;
  case: { title: string; available: boolean };
  progress: Record<string, Progress>; completed: number; in_progress: number; average_ratio: number | null; }
interface Detail extends Omit<ClassRow, "assignments" | "students"> { course_name: string | null; members: Member[]; groups: GroupRow[]; assignments: Task[]; }
interface Issued { username: string; display_name?: string; status: string; temporary_password: string | null; message?: string; }
interface TemplateRow { id: string; name: string; case_public_id: string; title: string; note: string;
  case: { title: string; available: boolean; unavailable_reason: string | null }; }
interface BatchRow { class_id?: string; class_name?: string; case_public_id?: string; status: string; assignment_id?: string; count?: number; message?: string; }

export function Classes({ classId, snapshots }: { classId?: string; snapshots: boolean }) {
  return classId ? <ClassDetail key={`${classId}:${snapshots}`} classId={classId} snapshots={snapshots} /> : <ClassList snapshots={snapshots} />;
}

function ClassList({ snapshots }: { snapshots: boolean }) {
  const manage = (id: string) => navigate(`/teacher/classes/${enc(id)}${snapshots ? "?tab=snapshots" : ""}`);
  const { data, error, reload } = useLoad(() => get<ClassRow[]>("/api/teacher/classes"), []);
  const { data: semesters, reload: reloadSemesters } = useLoad(() => get<SemesterRow[]>("/api/teacher/semesters"), []);
  const { data: courses, reload: reloadCourses } = useLoad(() => get<CourseRow[]>("/api/teacher/courses"), []);
  const [name, setName] = useState("");
  const [term, setTerm] = useState({ name: "", start: "", end: "" });
  const [course, setCourse] = useState({ name: "", semester_id: "" });
  const [reuse, setReuse] = useState<{ courseId: string; targetCourseId: string; source: string; targets: string[]; due: string }>(
    { courseId: "", targetCourseId: "", source: "", targets: [], due: "" });
  const [courseReport, setCourseReport] = useState<string | null>(null);
  const { busy, run } = useAction();
  if (error || !data) return <Loading error={error} onRetry={reload} />;
  const create = (e: FormEvent) => {
    e.preventDefault();
    run("create", async () => { const c = await request<ClassRow>("POST", "/api/teacher/classes", { name }); setName(""); manage(c.id); }, "班级已创建");
  };
  const createSemester = () => run("term", async () => {
    await request("POST", "/api/teacher/semesters", { name: term.name, start_date: term.start || null, end_date: term.end || null });
    setTerm({ name: "", start: "", end: "" }); reloadSemesters();
  }, "学期已创建");
  const createCourse = () => run("course", async () => {
    await request("POST", "/api/teacher/courses", { name: course.name, semester_id: course.semester_id || null });
    setCourse({ name: "", semester_id: "" }); reloadCourses(); reloadSemesters();
  }, "课程已创建");
  const deleteSemester = (s: SemesterRow) => window.confirm(`删除学期“${s.name}”？`) && run("delTerm", async () => { await request("DELETE", `/api/teacher/semesters/${enc(s.id)}`); reloadSemesters(); }, "学期已删除");
  const deleteCourse = (c: CourseRow) => window.confirm(`删除课程“${c.name}”？`) && run("delCourse", async () => { await request("DELETE", `/api/teacher/courses/${enc(c.id)}`); reloadCourses(); reload(); }, "课程已删除");
  const runReuse = () => run("reuse", async () => {
    const r = await request<{ results: BatchRow[] }>("POST", `/api/teacher/courses/${enc(reuse.courseId)}/reuse`,
      { source_class_id: reuse.source, target_course_id: reuse.targetCourseId, target_class_ids: reuse.targets, due_date: reuse.due || null });
    setCourseReport(`课程复用：${summarize(r.results)}`); setReuse({ courseId: "", targetCourseId: "", source: "", targets: [], due: "" });
    reloadCourses(); reload();
  });
  const reuseCourse = reuse.courseId ? (courses || []).find((c) => c.id === reuse.courseId) : null;
  const targetCourse = courses?.find((c) => c.id === reuse.targetCourseId);
  return (
    <div className="stack-lg">
      <div className="page-title"><h1>班级与任务</h1>
        <form className="row" onSubmit={create}><label className="control-caption" htmlFor="class-name">班级名称</label><input id="class-name" className="input" style={{ width: 220 }} value={name} onChange={(e) => setName(e.target.value)} maxLength={60} aria-label="班级名称" />
          <button className="btn btn-primary" disabled={!name.trim() || busy !== null}>新建班级</button></form></div>
      {courseReport && <Msg tone="ok"><span>{courseReport}</span><button className="btn-link btn" style={{ marginLeft: 12 }} onClick={() => setCourseReport(null)}>关闭</button></Msg>}
      <section className="panel">
        {data.length === 0 ? <div className="empty">还没有班级。新建班级后可导入学生并布置训练任务。</div> : (
          <table className="table"><thead><tr><th>班级</th><th>课程</th><th className="num">学生</th><th className="num">进行中任务</th><th>状态</th><th /></tr></thead>
            <tbody>{data.map((c) => (
              <tr key={c.id}><td style={{ fontWeight: 600 }}>{c.name}</td><td className="faint">{c.course_name || "未关联课程"}</td><td className="num">{c.students}</td><td className="num">{c.assignments}</td>
                <td>{c.archived ? <span className="status">已归档</span> : <span className="status ok">使用中</span>}</td>
                <td className="num"><button className="btn" onClick={() => manage(c.id)}>管理</button></td></tr>))}</tbody></table>
        )}
      </section>
      <Panel title="学期与课程" flush>
        <div className="panel-body stack">
          <div className="row" style={{ flexWrap: "wrap", alignItems: "flex-end" }}>
            <label className="field"><span>新学期名称</span><input className="input" style={{ width: 180 }} value={term.name} maxLength={60} aria-label="学期名称" onChange={(e) => setTerm({ ...term, name: e.target.value })} /></label>
            <label className="field"><span>开始日期</span><input className="input" type="date" value={term.start} aria-label="学期开始日期" onChange={(e) => setTerm({ ...term, start: e.target.value })} /></label>
            <label className="field"><span>结束日期</span><input className="input" type="date" value={term.end} aria-label="学期结束日期" onChange={(e) => setTerm({ ...term, end: e.target.value })} /></label>
            <button className="btn btn-primary" disabled={!term.name.trim() || busy !== null} onClick={createSemester}>新建学期</button>
          </div>
          <div className="row" style={{ flexWrap: "wrap", alignItems: "flex-end" }}>
            <label className="field"><span>新课程名称</span><input className="input" style={{ width: 180 }} value={course.name} maxLength={60} aria-label="课程名称" onChange={(e) => setCourse({ ...course, name: e.target.value })} /></label>
            <label className="field"><span>所属学期</span><select className="select" value={course.semester_id} aria-label="课程所属学期" onChange={(e) => setCourse({ ...course, semester_id: e.target.value })}>
              <option value="">暂不归属学期</option>{(semesters || []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select></label>
            <button className="btn btn-primary" disabled={!course.name.trim() || busy !== null} onClick={createCourse}>新建课程</button>
          </div>
          <span className="faint">在班级管理页把班级关联到课程；课程跨学期复用只复制任务设置（病例、标题、要求），学生、分组与训练记录属于原班级，不随课程复制。</span>
          {(courses || []).length === 0 ? <div className="empty">暂无课程。新建课程并关联班级后，可跨学期复用任务。</div> : (
            <div className="table-wrap"><table className="table">
              <thead><tr><th>课程</th><th>学期</th><th>班级</th><th /></tr></thead>
              <tbody>{(courses || []).map((c) => (
                <tr key={c.id}>
                  <td style={{ fontWeight: 600 }}>{c.name}</td>
                  <td className="faint">{c.semester_name || "未指定学期"}</td>
                  <td>{c.classes.length === 0 ? <span className="faint">未关联</span> : c.classes.map((cl) => `${cl.name}（${cl.students}人/${cl.assignments}任务）`).join("、")}</td>
                  <td className="num" style={{ whiteSpace: "nowrap" }}>
                    {c.classes.length > 0 && <button className="btn" onClick={() => setReuse(reuse.courseId === c.id ? { courseId: "", targetCourseId: "", source: "", targets: [], due: "" } : { courseId: c.id, targetCourseId: c.id, source: "", targets: [], due: "" })}>
                      {reuse.courseId === c.id ? "收起复用" : "跨学期复用"}</button>}{" "}
                    <button className="btn btn-danger" onClick={() => deleteCourse(c)}>删除</button>
                  </td>
                </tr>))}</tbody></table></div>
          )}
          {reuseCourse && (
            <div className="stack" style={{ borderTop: "1px solid var(--line)", paddingTop: 12 }}>
              <div className="row" style={{ flexWrap: "wrap", alignItems: "flex-end" }}>
                <label className="field"><span>源班级（复制其任务）</span>
                  <select className="select" value={reuse.source} aria-label="课程复用源班级" onChange={(e) => setReuse({ ...reuse, source: e.target.value, targets: reuse.targets.filter((t) => t !== e.target.value) })}>
                    <option value="">选择源班级</option>
                    {reuseCourse.classes.map((cl) => <option key={cl.id} value={cl.id}>{cl.name}（{cl.assignments}个进行中任务）</option>)}
                  </select></label>
                <label className="field"><span>目标课程与学期</span>
                  <select className="select" value={reuse.targetCourseId} onChange={(e) => setReuse({ ...reuse, targetCourseId: e.target.value, targets: [] })}>
                    {(courses || []).filter((c) => c.classes.length > 0).map((c) => <option key={c.id} value={c.id}>{c.name}（{c.semester_name || "未归属学期"}）</option>)}
                  </select></label>
                <label className="field"><span>新截止日期（选填，留空沿用原值）</span><input className="input" type="date" value={reuse.due} aria-label="课程复用截止日期" onChange={(e) => setReuse({ ...reuse, due: e.target.value })} /></label>
              </div>
              <div className="row" style={{ flexWrap: "wrap" }}>
                <span className="faint">目标课程的班级：</span>
                {targetCourse?.classes.filter((cl) => cl.id !== reuse.source).map((cl) => (
                  <label className="check" key={cl.id}>
                    <input type="checkbox" checked={reuse.targets.includes(cl.id)}
                      onChange={(e) => setReuse({ ...reuse, targets: e.target.checked ? [...reuse.targets, cl.id] : reuse.targets.filter((id) => id !== cl.id) })} />
                    {cl.name}
                  </label>))}
              </div>
              <div className="row">
                <button className="btn btn-primary" disabled={!reuse.source || !reuse.targets.length || busy !== null} onClick={runReuse}>
                  复用（{reuse.targets.length} 个班）</button>
                <span className="faint">已有同病例进行中任务的班级跳过；分组任务不复制。</span>
              </div>
            </div>
          )}
          {(semesters || []).length > 0 && (
            <div className="row" style={{ flexWrap: "wrap" }}>
              <span className="faint">已有学期：</span>
              {(semesters || []).map((s) => (
                <span className="status info" key={s.id}>{s.name}（{s.courses}门课程{s.start_date ? `，${s.start_date}起` : ""}）
                  <button className="btn-link btn small" style={{ marginLeft: 6 }} onClick={() => deleteSemester(s)}>删除</button></span>))}
            </div>
          )}
        </div>
      </Panel>
    </div>
  );
}

function parseRoster(text: string) {
  return text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean)
    .map((line) => line.split(/[,，\t ]+/)).filter(([u]) => u && !/^(账号|学号|username)$/i.test(u))
    .map(([username, display_name = ""]) => ({ username, display_name }));
}

function summarize(rows: BatchRow[]): string {
  const created = rows.filter((r) => r.status === "created").length;
  const exists = rows.filter((r) => r.status === "exists").length;
  const skipped = rows.filter((r) => r.status === "skipped_group_scoped").reduce((n, r) => n + (r.count || 0), 0);
  const parts = [created ? `新建 ${created} 项` : "", exists ? `跳过已有 ${exists} 项` : "", skipped ? `分组任务未复制 ${skipped} 项` : ""].filter(Boolean);
  return parts.join("；") || "无变更";
}

interface SnapshotMeta { id: number; captured_at: number; class_name: string; semester_name: string; course_name: string }
interface SnapshotData {
  id: number; hidden_count: number;
  rows: { session_id: string | null; owner_id: string; username: string; display_name: string; group_name: string | null;
    assignment_title: string; assignment_id: string;
    assignment_archived: boolean; case_public_id: string; case_version: number | null; status: string;
    total_score: number | null; max_score: number | null; score_status?: string;
    review: { revision: number; total_score: number; max_score: number } | null }[];
}

import { PolicyPreview } from "./PolicyPreview";

function GradeSnapshots({ classId, course }: { classId: string; course?: CourseRow }) {
  const url = `/api/teacher/classes/${enc(classId)}/gradebook/snapshots`;
  const { data, error, reload } = useLoad(() => get<SnapshotMeta[]>(url), [url]);
  const [chosen, choose] = useState<number | null>(null);
  const id = chosen ?? data?.[0]?.id;
  const detail = useLoad(() => id ? get<SnapshotData>(`${url}/${id}`) : Promise.resolve(null), [url, id]);
  const { busy, run } = useAction();
  if (!data || error) return <Loading error={error} onRetry={reload} />;
  const capture = () => course && run("capture", async () => {
    const saved = await mutate<{ id: number }>(url, "POST", url, { course_id: course.id });
    await reload();
    choose(saved.id);
  }, "已保存成绩快照");
  return <Panel title="班级任务成绩快照" actions={
    <button className="btn btn-primary" disabled={!course?.semester_id || !!busy} onClick={capture}>保存本班快照</button>}>
    <div className="stack">
      <span className="faint">{course?.semester_name ? `当前归属：${course.semester_name} · ${course.name}` : "当前班级尚未关联有学期的课程"}。本班任务含已撤回记录，不含自主练习。原分与裁定分开列示，仅供教学复盘。</span>
      {!data.length ? <div className="empty">暂无快照</div> : <>
        <select className="select" aria-label="历史成绩快照" value={id} onChange={e => choose(Number(e.target.value))}>
          {data.map(s => <option key={s.id} value={s.id}>{s.semester_name} · {s.course_name} · {s.class_name} · {new Date(s.captured_at * 1000).toLocaleString("zh-CN")} #{s.id}</option>)}
        </select>
        {detail.error || !detail.data || detail.data.id !== id ? <Loading error={detail.error} onRetry={detail.reload} /> : <>
          {detail.data.hidden_count > 0 && <Msg tone="warn">当前名册外的 {detail.data.hidden_count} 条记录已隐藏。</Msg>}
          <span className="faint">可见训练 {detail.data.rows.filter(r => r.session_id).length} 次 · 未开训 {detail.data.rows.filter(r => !r.session_id).length} 人次</span>
          <div className="table-wrap" tabIndex={0} role="region" aria-label="快照明细"><table className="table" style={{ minWidth: 760 }}>
            <thead><tr><th>学生</th><th>任务</th><th>病例</th><th>状态</th><th>封存原分</th><th>教师裁定</th><th>训练编号</th></tr></thead>
            <tbody>{detail.data.rows.map(r => <tr key={r.session_id ?? r.assignment_id + ":" + r.owner_id}>
              <td>{r.display_name || r.username}{r.group_name && <div className="faint">{r.group_name}</div>}</td><td>{r.assignment_title || r.assignment_id}{r.assignment_archived && "（已撤回）"}</td>
              <td>{r.case_public_id}{r.case_version != null && ` v${r.case_version}`}</td><td>{r.status}</td>
              <td>{r.total_score == null || r.max_score == null ? "暂无成绩" : `${fmt(r.total_score)}/${fmt(r.max_score)}`}</td>
              <td>{r.review ? `第 ${r.review.revision} 版 · ${fmt(r.review.total_score)}/${fmt(r.review.max_score)}` : r.score_status === "needs_review" ? "待复核，暂计分" : "未裁定"}</td>
              <td className="mono" style={{ overflowWrap: "anywhere" }}>{r.session_id ?? "未开始"}</td>
            </tr>)}</tbody>
          </table></div>
        </>}
      </>}
    </div>
  </Panel>;
}

function ClassDetail({ classId, snapshots }: { classId: string; snapshots: boolean }) {
  const { data, error, reload } = useLoad(() => get<Detail>(`/api/teacher/classes/${enc(classId)}`), [classId]);
  const { data: cases } = useLoad(() => get<CaseSummary[]>("/api/cases"), []);
  const { data: deptCatalog } = useLoad(() => get<DepartmentCatalog>("/api/teacher/department-catalog"), []);
  const { data: allClasses } = useLoad(() => get<ClassRow[]>("/api/teacher/classes"), []);
  const { data: courses, reload: reloadCourses } = useLoad(() => get<CourseRow[]>("/api/teacher/courses"), []);
  const { data: templates, reload: reloadTemplates } = useLoad(() => get<TemplateRow[]>("/api/teacher/task-templates"), []);
  const [tab, setTab] = useState<"tasks" | "students" | "snapshots">(snapshots ? "snapshots" : "tasks");
  const [roster, setRoster] = useState("");
  const [issued, setIssued] = useState<Issued[] | null>(null);
  const [task, setTask] = useState({ case_public_id: "", due_date: "", note: "", group_id: "", assessment_mode: "practice" });
  const [newGroup, setNewGroup] = useState("");
  const [batch, setBatch] = useState<{ templateId: string; targets: string[]; due: string }>({ templateId: "", targets: [], due: "" });
  const [copy, setCopy] = useState<{ targets: string[]; due: string }>({ targets: [], due: "" });
  const [batchReport, setBatchReport] = useState<string | null>(null);
  const { busy, run } = useAction();
  if (error || !data) return <Loading error={error} onRetry={reload} />;
  const parsed = parseRoster(roster);
  const groupOfMember = new Map(data.groups.flatMap((g) => g.member_ids.map((id) => [id, g.name] as const)));
  const exportIssued = (rows: Issued[]) => downloadCsv(exportName("初始密码", data.name, "csv"),
    [["账号", "姓名", "初始密码", "结果"], ...rows.map((r) => [r.username, r.display_name, r.temporary_password, r.status === "created" ? "新建" : r.status === "enrolled" ? "已有账号，已加入" : r.message || "未处理"])]);
  const addStudents = () => run("add", async () => {
    const r = await request<{ results: Issued[] }>("POST", `/api/teacher/classes/${enc(classId)}/students`, { students: parsed });
    setIssued(r.results); setRoster(""); await reload();
  }, "名单已导入");
  const reset = (m: Member) => window.confirm(`重置 ${m.display_name} 的密码？原密码立即失效。`) && run("reset", async () => {
    const r = await request<{ username: string; temporary_password: string }>("POST", `/api/teacher/students/${enc(m.id)}/reset-password`);
    setIssued([{ username: r.username, display_name: m.display_name, status: "reset", temporary_password: r.temporary_password }]);
  });
  const toggle = (m: Member) => run("toggle", async () => { await request("POST", `/api/teacher/students/${enc(m.id)}/${m.disabled ? "enable" : "disable"}`); await reload(); });
  const remove = (m: Member) => window.confirm(`将 ${m.display_name} 移出本班？账号和训练记录保留。`) && run("remove", async () => { await request("DELETE", `/api/teacher/classes/${enc(classId)}/students/${enc(m.id)}`); await reload(); });
  const assign = (e: FormEvent) => {
    e.preventDefault();
    run("assign", async () => {
      await request("POST", `/api/teacher/classes/${enc(classId)}/assignments`,
        { case_public_id: task.case_public_id, due_date: task.due_date || null, note: task.note,
          group_id: task.group_id || null, assessment_mode: task.assessment_mode });
      setTask({ case_public_id: "", due_date: "", note: "", group_id: "", assessment_mode: "practice" }); await reload();
    }, "任务已布置");
  };
  const saveTemplate = () => {
    const name = window.prompt("模板名称", task.case_public_id ? `${task.case_public_id} 标准任务` : "");
    if (!name || !task.case_public_id) return;
    run("saveTemplate", async () => {
      await request("POST", "/api/teacher/task-templates", { name, case_public_id: task.case_public_id, note: task.note, assessment_mode: task.assessment_mode });
      reloadTemplates();
    }, "模板已保存，可在任务模板中布置到多个班级");
  };
  const createGroup = () => run("createGroup", async () => { await request("POST", `/api/teacher/classes/${enc(classId)}/groups`, { name: newGroup }); setNewGroup(""); await reload(); }, "分组已创建");
  const deleteGroup = (g: GroupRow) => window.confirm(`删除分组“${g.name}”？组内学生回到未分组。`) && run("deleteGroup", async () => { await request("DELETE", `/api/teacher/classes/${enc(classId)}/groups/${enc(g.id)}`); await reload(); }, "分组已删除");
  const setMemberGroup = (m: Member, groupId: string) => run("setGroup", async () => {
    if (groupId) await request("PUT", `/api/teacher/classes/${enc(classId)}/groups/${enc(groupId)}/students/${enc(m.id)}`);
    else {
      const current = data.groups.find((g) => g.member_ids.includes(m.id));
      if (current) await request("DELETE", `/api/teacher/classes/${enc(classId)}/groups/${enc(current.id)}/students/${enc(m.id)}`);
    }
    await reload();
  });
  const runBatch = () => run("batch", async () => {
    const r = await request<{ results: BatchRow[] }>("POST", `/api/teacher/task-templates/${enc(batch.templateId)}/assign`,
      { class_ids: batch.targets, due_date: batch.due || null });
    setBatchReport(`按模板布置：${summarize(r.results)}`); setBatch({ templateId: "", targets: [], due: "" });
    await reload();
  });
  const runCopy = () => run("copy", async () => {
    const r = await request<{ results: BatchRow[] }>("POST", `/api/teacher/classes/${enc(classId)}/copy-assignments`,
      { target_class_ids: copy.targets, due_date: copy.due || null });
    setBatchReport(`复制到其他班：${summarize(r.results)}`); setCopy({ targets: [], due: "" });
    await reload();
  });
  const linkCourse = (courseId: string) => run("linkCourse", async () => {
    await request("PUT", `/api/teacher/classes/${enc(classId)}/course`, { course_id: courseId || null });
    await reload(); reloadCourses();
  }, courseId ? "已关联课程" : "已解除课程关联");
  const archiveTask = (t: Task) => window.confirm(`撤回任务“${t.title}”？已完成的训练记录保留。`) && run("archive", async () => { await request("DELETE", `/api/teacher/assignments/${enc(t.id)}`); await reload(); });
  const otherClasses = (allClasses || []).filter((c) => c.id !== classId && !c.archived);
  const departmentPath = (item: CaseSummary) => {
    const department = deptCatalog?.departments.find((d) => d.code === item.department_code);
    if (!department) return item.department_code || "未映射";
    const child = item.subspecialty_code
      ? department.subspecialties.find((s) => s.code === item.subspecialty_code)
      : undefined;
    const names = `${department.name}${child ? `/${child.name}` : ""}`;
    const codes = item.subspecialty_code
      ? `${item.department_code}/${item.subspecialty_code}`
      : item.department_code;
    return `${names}（${codes}）`;
  };
  const pendingIds = new Set(data.members.filter(m => data.assignments.some(t => t.progress[m.id]?.needs_review)).map(m => m.id));
  const exportProgress = () => downloadCsv(exportName("任务完成情况", data.name, "csv"), [
    ["账号", "姓名", "当前分组", ...data.assignments.map((t) => `${t.title}(${t.case_public_id})${t.group ? `[${t.group}]` : ""}`)],
    ...data.members.map((m) => [m.username, m.display_name, groupOfMember.get(m.id) || "未分组", ...data.assignments.map((t) => {
      const p = t.progress[m.id];
      if (!p) return t.group_id ? "不适用" : "未开始";
      return p.status === "not_started" ? "未开始" : p.status === "in_progress" ? "进行中" :
        p.needs_review ? (p.best_ratio == null ? "待复核" : pct(p.best_ratio) + "（另有待复核）") : pct(p.best_ratio);
    })])]);

  return (
    <div className="stack-lg">
      <div className="page-title">
        <div className="row"><button className="btn" onClick={() => navigate("/teacher/classes")}>返回</button><h1>{data.name}</h1>
          <span className="faint">{data.members.length} 名学生　{data.groups.length} 个分组　{data.assignments.length} 项任务</span></div>
        <div className="row">
          <label className="field"><span>关联课程</span>
            <select className="select" value={data.course_id || ""} aria-label="关联课程" disabled={!courses || busy !== null}
              onChange={(e) => linkCourse(e.target.value)}>
              <option value="">未关联课程</option>
              {(courses || []).map((c) => <option key={c.id} value={c.id}>{c.name}{c.semester_name ? `（${c.semester_name}）` : ""}</option>)}
            </select></label>
          <button className="btn" onClick={() => navigate(`/teacher/dashboard?class_id=${enc(classId)}`)}>本班学情</button>
          <button className="btn" disabled={!data.members.length} onClick={exportProgress}>导出完成情况</button>
        </div>
      </div>
      {batchReport && <Msg tone="ok"><span>{batchReport}</span><button className="btn-link btn" style={{ marginLeft: 12 }} onClick={() => setBatchReport(null)}>关闭</button></Msg>}
      {issued && issued.length > 0 && (
        <Msg tone="warn"><div className="stack" style={{ gap: 6, width: "100%" }}>
          <div className="spread"><b>以下密码只显示这一次，请导出后发给学生（首次登录须修改）</b>
            <span className="row"><button className="btn" onClick={() => exportIssued(issued)}>导出 CSV</button><button className="btn" onClick={() => setIssued(null)}>关闭</button></span></div>
          <table className="table"><tbody>{issued.map((r) => (
            <tr key={r.username}><td className="mono">{r.username}</td><td>{r.display_name}</td>
              <td className="mono">{r.temporary_password || "未发放"}</td><td>{r.status === "created" ? "新建" : r.status === "enrolled" ? "已有账号，已加入" : r.status === "reset" ? "已重置" : r.message}</td></tr>))}</tbody></table>
        </div></Msg>
      )}
      <div className="segmented" role="group" aria-label="视图">
        <button aria-pressed={tab === "tasks"} onClick={() => setTab("tasks")}>训练任务</button>
        <button aria-pressed={tab === "students"} onClick={() => setTab("students")}>学生名单</button>
        <button aria-pressed={tab === "snapshots"} onClick={() => setTab("snapshots")}>成绩快照</button>
      </div>
      {tab === "snapshots" && <Panel title="轮转、带教与补考预演"><PolicyPreview key={classId} classId={classId} groups={data.groups} tasks={data.assignments} members={data.members}/></Panel>}
      {tab === "snapshots" && <GradeSnapshots key={classId} classId={classId} course={courses?.find(c => c.id === data.course_id)} />}

      {tab === "tasks" && <>
        <Panel title="完成情况" flush>
          <p className="faint">{pendingIds.size > 0 && <strong>{pendingIds.size} 人待复核，已排在前面。 </strong>}按当前名册、分组和进行中任务统计，暂计分不计入均分。</p>
          {data.assignments.length === 0 ? <div className="empty">尚未布置任务</div> : (
            <div className="table-wrap progress-grid"><table className="table">
              <thead><tr><th>学生</th>{data.assignments.map((t) => (
                <th key={t.id} style={{ whiteSpace: "normal", minWidth: 130 }}>{t.case_public_id} {t.title}
                  <div className="faint" style={{ fontWeight: 400 }}>{t.group ? `分组 ${t.group}　` : ""}截止 {t.due_date || "不限"}　完成 {t.completed}/{Object.keys(t.progress).length}　均分 {pct(t.average_ratio)}</div>
                  <button className="btn-link btn small" onClick={() => archiveTask(t)}>撤回</button></th>))}</tr></thead>
              <tbody>{[...data.members].sort((a,b) => Number(pendingIds.has(b.id))-Number(pendingIds.has(a.id))).map((m) => (
                <tr key={m.id}><td>{m.display_name}<div className="faint mono">{m.username}</div></td>
                  {data.assignments.map((t) => {
                    const p = t.progress[m.id];
                    if (!p) return <td key={t.id}><span className="faint">不适用</span></td>;
                    if (p.status === "not_started") return <td key={t.id}><span className="status">未开始</span></td>;
                    if (p.status === "in_progress") return <td key={t.id}><span className="status info">进行中</span></td>;
                    return <td key={t.id}><span className={`status ${p.best_ratio != null && p.best_ratio >= 0.6 ? "ok" : "warn"}`}>{p.needs_review && p.best_ratio == null ? "待复核" : pct(p.best_ratio)}</span>
                      {p.needs_review && p.best_ratio != null && <span className="faint"> 另有待复核</span>}
                      {p.latest_sealed_session_id && <div><button className="btn-link btn small" onClick={() => navigate(`/teacher/scores?owner=${enc(m.id)}&session=${enc(p.pending_session_id || p.latest_sealed_session_id!)}`)}>评分复核</button></div>}</td>;
                  })}</tr>))}</tbody>
            </table></div>
          )}
        </Panel>
        <Panel title="布置任务">
          {cases?.some(c => c.starter) && <p className="review-focus">入门课程 · 5 例合成练习。请先布置病史采集，再讨论支持与反对证据。正式考核须选用已发布病例。</p>}
          {cases && !cases.length && <p>暂无可用病例。请核对科室启用范围，在病例管理中完成送审与发布。</p>}
          {task.assessment_mode === "exam" && !cases?.some(c => !c.practice_only) &&
            <p>当前仅有练习内容。请先在病例管理中发布可考核版本。</p>}
          <form className="row" onSubmit={assign} style={{ alignItems: "flex-end" }}>
            <label className="field" style={{ width: 300 }}><span>病例</span>
              <select className="select" value={task.case_public_id} onChange={(e) => setTask({ ...task, case_public_id: e.target.value })} required>
                <option value="">选择病例</option>
                {(cases || []).filter(c => task.assessment_mode !== "exam" || !c.practice_only).sort((a, b) => a.public_id.localeCompare(b.public_id)).map((c) => (
                  <option key={c.public_id} value={c.public_id}>
                    {c.public_id} {c.chief_complaint}{c.practice_only && " · 仅练习"}（{departmentPath(c)} · v{c.version}）
                  </option>
                ))}
              </select></label>
            {data.groups.length > 0 && <label className="field"><span>分组</span>
              <select className="select" value={task.group_id} onChange={(e) => setTask({ ...task, group_id: e.target.value })} aria-label="任务分组">
                <option value="">全班</option>{data.groups.map((g) => <option key={g.id} value={g.id}>{g.name}（{g.member_ids.length}人）</option>)}
              </select></label>}
            <label className="field"><span>模式</span>
              <select className="select" value={task.assessment_mode} onChange={(e) => setTask({ ...task, assessment_mode: e.target.value, case_public_id: e.target.value === "exam" && cases?.some(c => c.public_id === task.case_public_id && c.practice_only) ? "" : task.case_public_id })} aria-label="考核模式">
                <option value="practice">练习（允许提示）</option>
                <option value="exam">正式考核（服务端禁止提示）</option>
              </select></label>
            <label className="field"><span>截止日期</span><input className="input" type="date" value={task.due_date} onChange={(e) => setTask({ ...task, due_date: e.target.value })} /></label>
            <label className="field grow"><span>要求（选填）</span><input className="input" maxLength={500} value={task.note} onChange={(e) => setTask({ ...task, note: e.target.value })} /></label>
            <button className="btn" type="button" disabled={!task.case_public_id || busy !== null} onClick={saveTemplate}>保存为模板</button>
            <button className="btn btn-primary" disabled={!task.case_public_id || busy !== null}>布置</button>
          </form>
          <p className="faint">
            布置按公开病例 ID 选择；开训时使用该病例当前最新可训版本（上方显示 v 版本）。
            这里只列出已启用且有可训版本的病例，空科室不会出现在下拉中。
            正式考核在首次开训时冻结条件（任务、病例版本、量表指纹、提示策略与当时模型），
            续训沿用；练习任务保持原有行为。
          </p>
        </Panel>
        <Panel title="任务模板（可布置到多个班级）" flush>
          {(templates || []).length === 0 ? <div className="empty">暂无模板。在上方布置表单中选择病例后“保存为模板”。</div> : (
            <div className="table-wrap"><table className="table">
              <thead><tr><th>模板</th><th>病例</th><th>要求</th><th /></tr></thead>
              <tbody>{(templates || []).map((t) => (
                <tr key={t.id}>
                  <td style={{ fontWeight: 600 }}>{t.name}</td>
                  <td>{t.case_public_id}<div className="faint">{t.case.title}{t.case.available ? "" : "（病例当前不可布置）"}</div></td>
                  <td className="faint">{t.note || "无备注"}</td>
                  <td className="num" style={{ whiteSpace: "nowrap" }}>
                    <button className="btn" disabled={!t.case.available || otherClasses.length === 0} onClick={() => setBatch({ templateId: batch.templateId === t.id ? "" : t.id, targets: batch.templateId === t.id ? batch.targets : [], due: "" })}>
                      布置到多班</button>{" "}
                    <button className="btn btn-danger" onClick={() => window.confirm(`删除模板“${t.name}”？`) && run("delTpl", async () => { await request("DELETE", `/api/teacher/task-templates/${enc(t.id)}`); reloadTemplates(); }, "模板已删除")}>删除</button>
                  </td>
                </tr>))}</tbody></table></div>
          )}
          {batch.templateId && (
            <div className="panel-body stack" style={{ borderTop: "1px solid var(--line)" }}>
              <div className="row" style={{ flexWrap: "wrap" }}>
                <span className="faint">目标班级（可多选）：</span>
                {otherClasses.map((c) => (
                  <label className="check" key={c.id}>
                    <input type="checkbox" checked={batch.targets.includes(c.id)}
                      onChange={(e) => setBatch({ ...batch, targets: e.target.checked ? [...batch.targets, c.id] : batch.targets.filter((id) => id !== c.id) })} />
                    {c.name}
                  </label>))}
              </div>
              {otherClasses.length === 0 && <span className="faint">还没有其他班级可布置。</span>}
              <div className="row">
                <label className="field"><span>截止日期（全部目标班）</span><input className="input" type="date" value={batch.due} onChange={(e) => setBatch({ ...batch, due: e.target.value })} /></label>
                <button className="btn btn-primary" disabled={!batch.targets.length || busy !== null} onClick={runBatch}>按模板布置（{batch.targets.length} 个班）</button>
              </div>
              <span className="faint">逐班校验归属后布置；目标班已有同病例进行中任务时跳过，不重复布置。</span>
            </div>
          )}
        </Panel>
        <Panel title="复制本班任务到其他班" flush>
          <div className="panel-body stack">
            <div className="row" style={{ flexWrap: "wrap" }}>
              <span className="faint">目标班级（可多选）：</span>
              {otherClasses.map((c) => (
                <label className="check" key={c.id}>
                  <input type="checkbox" checked={copy.targets.includes(c.id)}
                    onChange={(e) => setCopy({ ...copy, targets: e.target.checked ? [...copy.targets, c.id] : copy.targets.filter((id) => id !== c.id) })} />
                  {c.name}
                </label>))}
            </div>
            <div className="row">
              <label className="field"><span>新截止日期（选填，留空沿用原值）</span><input className="input" type="date" value={copy.due} onChange={(e) => setCopy({ ...copy, due: e.target.value })} /></label>
              <button className="btn btn-primary" disabled={!copy.targets.length || !data.assignments.length || busy !== null} onClick={runCopy}>复制（{copy.targets.length} 个班）</button>
            </div>
            <span className="faint">复制整班任务；分组任务不跨班复制，目标班已有同病例任务时跳过。</span>
          </div>
        </Panel>
      </>}

      {tab === "students" && <>
        <Panel title="分组">
          <div className="stack">
            <div className="row">
              <label className="control-caption" htmlFor="group-name">分组名称</label><input id="group-name" className="input" style={{ width: 200 }} value={newGroup} maxLength={60} aria-label="分组名称"
                onChange={(e) => setNewGroup(e.target.value)} />
              <button className="btn btn-primary" disabled={!newGroup.trim() || busy !== null} onClick={createGroup}>新建分组</button>
            </div>
            {data.groups.length > 0 && (
              <div className="row" style={{ flexWrap: "wrap" }}>
                {data.groups.map((g) => (
                  <span className="status info" key={g.id}>{g.name}（{g.member_ids.length}人）
                    <button className="btn-link btn small" style={{ marginLeft: 6 }} onClick={() => deleteGroup(g)}>删除</button></span>))}
              </div>
            )}
            <span className="faint">每名学生最多属于一个分组；分组任务只对组内学生可见，按科室给不同分组布置不同病例。</span>
          </div>
        </Panel>
        <Panel title="导入学生">
          <div className="stack">
            <label htmlFor="student-roster">学生名单（每行一人，账号与姓名用英文逗号或制表符分隔）</label>
            <textarea id="student-roster" className="textarea mono" value={roster} onChange={(e) => setRoster(e.target.value)} aria-label="学生名单" />
            <div className="spread"><span className="faint">识别到 {parsed.length} 名。新账号自动生成初始密码；已有学生仅限本人已任教的账号，其他已有账号拒绝加入。也可从 Excel 复制两列粘贴。</span>
              <button className="btn btn-primary" disabled={!parsed.length || busy !== null} onClick={addStudents}>导入</button></div>
          </div>
        </Panel>
        <Panel title={`学生名单（${data.members.length}）`} flush>
          {data.members.length === 0 ? <div className="empty">暂无学生</div> : (
            <div className="table-wrap"><table className="table">
              <thead><tr><th>账号</th><th>姓名</th><th>分组</th><th>账号状态</th><th className="num">训练次数</th><th className="num">已完成</th><th className="num">平均得分率</th><th /></tr></thead>
              <tbody>{data.members.map((m) => (
                <tr key={m.id}><td className="mono">{m.username}</td><td>{m.display_name}</td>
                  <td><select className="select" value={data.groups.find((g) => g.member_ids.includes(m.id))?.id || ""}
                    aria-label={`${m.display_name} 的分组`} disabled={data.groups.length === 0}
                    onChange={(e) => setMemberGroup(m, e.target.value)}>
                    <option value="">未分组</option>{data.groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
                  </select></td>
                  <td>{m.disabled ? <span className="status bad">已停用</span> : m.must_change_password ? <span className="status warn">待首次登录</span> : <span className="status ok">正常</span>}</td>
                  <td className="num">{m.trainings}</td><td className="num">{m.sealed}</td><td className="num">{pct(m.average_ratio)}</td>
                  <td className="num" style={{ whiteSpace: "nowrap" }}>
                    <button className="btn" onClick={() => reset(m)}>重置密码</button>{" "}
                    <button className="btn" onClick={() => toggle(m)}>{m.disabled ? "启用" : "停用"}</button>{" "}
                    <button className="btn btn-danger" onClick={() => remove(m)}>移出</button></td></tr>))}</tbody>
            </table></div>
          )}
        </Panel>
      </>}
    </div>
  );
}
