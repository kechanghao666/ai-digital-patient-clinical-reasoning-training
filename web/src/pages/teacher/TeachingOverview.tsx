import { get } from "../../api";
import { navigate } from "../../App";
import { Icon, type IconName } from "../../icons";
import type { DepartmentCoverage } from "../../types";
import { Loading, Panel, pct, useLoad } from "../../ui";
import type { DashboardData } from "./Dashboard";

const actions: [IconName, string, string, string][] = [
  ["classes", "班级与任务", "维护名单、布置任务", "classes"],
  ["chart", "学情统计", "查看五环节表现", "dashboard"],
  ["cases", "病例管理", "备课与版本维护", "cases"],
  ["score", "评分复核", "查看证据与裁定", "scores"],
  ["feedback", "反馈复核", "核对并发布反馈", "feedback"],
];
const kinds = [["appeal", "学生异议"], ["needs_review", "评分待判定"], ["feedback_pending", "反馈待发布"]];
const go = (path: string) => navigate("/teacher/" + path);

export function TeachingOverview({ local }: { local: boolean }) {
  const todo = useLoad(() => get<{ counts: Record<string, number> }>("/api/teacher/todo"), []);
  const stats = useLoad(() => get<DashboardData>("/api/teacher/dashboard"), []);
  const catalog = useLoad(() => get<DepartmentCoverage>("/api/teacher/department-coverage"), []);
  const count = Object.values(todo.data?.counts || {}).reduce((a,b) => a+b, 0);
  const overview = stats.data?.overview;
  const departments = (catalog.data?.departments || []).filter(d => d.case_count)
    .sort((a,b) => b.case_count - a.case_count).slice(0, 5);
  const active = (stats.data?.cases || []).filter(c => c.trainings).sort((a,b) => b.trainings - a.trainings).slice(0,5);
  const totals = catalog.data?.totals;
  return <div className="stack-lg teaching-home">
    <div className="page-title"><h1>教学总览</h1>
      <button className="btn" onClick={() => { void todo.reload(); void stats.reload(); void catalog.reload(); }}>
        <Icon name="refresh"/>刷新数据
      </button>
    </div>
    <div className="faculty-brief">
      <section>
        <h2><Icon name="todo" size={23}/>待办中心</h2>
        {todo.error || !todo.data ? <Loading error={todo.error} onRetry={todo.reload}/> : <>
          <div className="brief-total"><b>{count}</b>项教学待办</div>
          <div className="brief-kinds">{kinds.map(([key,label]) => <span key={key}>{label} <b>{todo.data!.counts[key] ?? 0}</b></span>)}</div>
        </>}
        <button className="btn" onClick={() => go(local ? "todo" : "dashboard")}>查看待办<Icon name="arrow"/></button>
      </section>
      <Panel title="训练概况" actions={<button className="btn btn-link" onClick={() => go("dashboard")}>查看学情<Icon name="chevron"/></button>}>
        {stats.error || !overview ? <Loading error={stats.error} onRetry={stats.reload}/> :
          <div className="brief-stats">
            <div><span>参与学生</span><strong>{overview.students}</strong></div>
            <div><span>训练次数</span><strong>{overview.trainings}</strong></div>
            <div><span>已封存</span><strong>{overview.sealed}</strong></div>
            <div><span>平均得分率</span><strong>{overview.average_ratio == null ? "暂无成绩" : pct(overview.average_ratio)}</strong></div>
          </div>}
      </Panel>
    </div>
    <div className="teaching-tools">
      {actions.filter(a => local || a[3] !== "classes").map(([icon,title,detail,path]) =>
        <button key={path} onClick={() => go(path)}><Icon name={icon} size={24}/><strong>{title}</strong><small>{detail}</small><Icon name="chevron"/></button>)}
    </div>
    <div className="faculty-resources">
      <Panel title="病例资源" actions={<button className="btn btn-link" onClick={() => go("cases")}>管理病例<Icon name="chevron"/></button>}>
        {catalog.error || !totals ? <Loading error={catalog.error} onRetry={catalog.reload}/> : <>
          <div className="resource-totals"><span><b>{totals.cases_unique}</b> 个病例</span><span><b>{totals.case_versions}</b> 个版本</span><span><b>{totals.departments_with_cases}</b> 个一级科室</span></div>
          <p className="muted small">按一级科室病例数排序 · 前五位</p>
          {departments.map(d => <button className="dept-rank" key={d.code} onClick={() => go("cases?dept=" + encodeURIComponent(d.code))}>
            <span>{d.organization?.name || d.name}</span><i><i style={{width:pct(d.case_count / departments[0].case_count)}}/></i>
            <b>{d.case_count} 例</b>
          </button>)}
        </>}
      </Panel>
      <Panel title={active.length ? "高频训练病例" : "备课选例"} actions={<span className="faint">{active.length ? "按训练次数排序" : "按病例编号排列"}</span>}>
        {active.length ? active.map(c => <button key={c.case_id} className="prep-row" onClick={() => go("cases?query="+encodeURIComponent(c.public_id))}>
          <div><strong>{c.title}</strong><small>{c.public_id} · 已封存 {c.sealed} 次</small></div><b>{c.trainings} 次</b><Icon name="chevron"/>
        </button>) : catalog.error || !catalog.data ? <Loading error={catalog.error} onRetry={catalog.reload}/> :
          !catalog.data.cases.length ? <button className="btn" onClick={() => go("cases")}>前往病例管理导入病例</button> :
          [...catalog.data.cases].sort((a,b) => a.public_id.localeCompare(b.public_id)).slice(0,5).map(c =>
            <button key={c.case_id} className="prep-row" onClick={() => go("cases?query="+encodeURIComponent(c.public_id))}>
              <div><strong>{c.chief_complaint || c.specialty}</strong><small>{c.public_id} · {c.specialty}</small></div><b>v{c.latest_version}</b><Icon name="chevron"/>
            </button>)}
      </Panel>
    </div>
  </div>;
}
