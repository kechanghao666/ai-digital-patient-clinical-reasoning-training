import { enc, get, request } from "../api";
import { navigate } from "../App";
import type { CaseSummary, SessionSummary } from "../types";
import { Loading, Panel, pct, useAction, useLoad } from "../ui";
import { Icon } from "../icons";

interface Task {
  id: string; title: string; note: string; due_date: string | null; class_name: string; case_public_id: string;
  case: { title: string; specialty: string; available: boolean };
  status: "not_started" | "in_progress" | "completed"; best_ratio: number | null;
  open_session_id: string | null; latest_sealed_session_id: string | null;
}

export function StudentHome() {
  const { data, error, reload } = useLoad(async () => {
    const [tasks, sessions, cases] = await Promise.all([
      get<Task[]>("/api/assignments"), get<SessionSummary[]>("/api/sessions"), get<CaseSummary[]>("/api/cases"),
    ]);
    return { tasks, sessions, cases };
  }, []);
  const { busy, run } = useAction();
  if (!data) return <Loading error={error} onRetry={reload}/>;
  const open = data.tasks.filter((t) => t.status !== "completed" || t.open_session_id);
  const sealed = data.sessions.filter((s) => s.sealed);
  const scored = sealed.filter((s) => s.score_status === "complete" || s.score_status === "needs_review");
  const seen = new Set(data.sessions.map(s => s.case.public_id));
  const pending = data.sessions.filter(s => !s.sealed);
  const fresh = data.cases.filter(c => !seen.has(c.public_id));
  const ratios = data.tasks.flatMap((t) => t.best_ratio == null ? [] : [t.best_ratio]);
  const start = (task: Task) => run(task.id, async () => {
    const result = await request<{ session_id: string }>("POST", `/api/assignments/${enc(task.id)}/start`);
    navigate(`/training/${result.session_id}`);
  });
  return <div className="stack-lg home-page">
    <div className="welcome-band">
      <div><span className="eyebrow">学习空间</span><h1>临床思维训练</h1><p>{open.length ? "还有 " + open.length + " 项任务待完成，优先查看截止时间。" : pending.length ? "还有 " + pending.length + " 次训练可以继续。" : "暂无待完成任务，可以从病例库选择自主练习。"}</p></div>
      <button className="btn btn-primary btn-lg" onClick={() => navigate("/library")}><Icon name="plus"/>自主练习</button>
    </div>
    <div className="metric-grid student-metrics">
      <button className="metric-card" onClick={() => navigate("/tasks")}><span>待完成任务</span><strong>{open.length}</strong><small>按任务要求完成训练</small><i className="metric-icon"><Icon name="tasks"/></i></button>
      <button className="metric-card" onClick={() => navigate("/trainings")}><span>累计训练</span><strong>{data.sessions.length}</strong><small>全部训练记录</small><i className="metric-icon"><Icon name="history"/></i></button>
      <button className="metric-card" onClick={() => navigate("/trainings?filter=sealed")}><span>已完成</span><strong>{sealed.length}</strong><small>已封存训练</small><i className="metric-icon"><Icon name="check"/></i></button>
      <button className="metric-card" onClick={() => navigate("/library")}><span>开放病例</span><strong>{data.cases.length}</strong><small>覆盖多学科临床情境</small><i className="metric-icon"><Icon name="library"/></i></button>
    </div>
    <div className="home-columns">
      <Panel title={open.length || pending.length ? "继续学习" : fresh.length ? "尚未练习的病例" : "练习回顾"} actions={<button className="btn btn-link" onClick={() => navigate("/tasks")}>全部任务 <Icon name="arrow" size={14}/></button>}>
        {!open.length ? pending.length ? pending.slice(0,3).map(s =>
          <button key={s.session_id} className="prep-row" onClick={() => navigate("/training/"+s.session_id)}>
            <div><strong>{s.case.chief_complaint || s.case.title}</strong><small>{s.case.public_id} · 模拟时间 {s.sim_time_minutes} 分钟</small></div>
            <b>继续训练</b><Icon name="chevron"/>
          </button>) : fresh.length ? fresh.slice(0,3).map(c =>
          <button key={c.public_id} className="prep-row" onClick={() => navigate("/library?query="+enc(c.public_id))}>
            <div><strong>{c.chief_complaint || c.title}</strong><small>{c.public_id} · {c.specialty}</small></div>
            <b>查看病例</b><Icon name="chevron"/>
          </button>) : <div className="empty empty-action">
            <span>{sealed.length ? "已练习当前开放的所有病例。" : "暂无可练习病例。"}</span>
            {!!sealed.length && <button className="btn" onClick={() => navigate("/trainings?filter=sealed")}>查看复盘</button>}
          </div> : <div className="task-card-list">{open.slice(0, 4).map((task) => <article className="task-card" key={task.id}>
          <div className="task-card-top"><span className="case-code">{task.case_public_id}</span><span className={`status ${task.open_session_id ? "info" : "warn"}`}>{task.open_session_id ? "进行中" : "待开始"}</span></div>
          <h3>{task.title}</h3><p>{task.case.title} · {task.case.specialty}</p>
          <div className="task-card-foot"><span><Icon name="clock" size={14}/>{task.due_date ? `截止 ${task.due_date}` : "不限时间"}</span><button className="btn btn-primary" disabled={(!task.case.available && !task.open_session_id) || busy !== null} onClick={() => start(task)}>{task.open_session_id ? "继续训练" : "开始训练"}</button></div>
        </article>)}</div>}
      </Panel>
      <Panel title="学习概览">
        <div className="learning-progress"><div className="progress-ring" style={{ "--progress": `${data.sessions.length ? Math.round(sealed.length / data.sessions.length * 100) : 0}%` } as React.CSSProperties}><span><strong>{data.sessions.length ? Math.round(sealed.length / data.sessions.length * 100) : 0}%</strong><small>完成率</small></span></div>
          <div className="learning-facts"><p><span>已生成评分</span><strong>{scored.length} 次</strong></p><p><span>训练事件</span><strong>{data.sessions.reduce((n, s) => n + s.event_count, 0)} 条</strong></p><p><span>最好任务成绩</span><strong>{pct(ratios.length ? Math.max(...ratios) : null)}</strong></p></div></div>
        <div className="study-tip"><Icon name="score"/><p><strong>训练建议</strong><span>先完整采集病史，再选择检查；每一条诊断与处置都应能回到事件证据。</span></p></div>
      </Panel>
    </div>
    {sealed.length > 0 && <LearningProgress/>}
    <Panel title="最近训练" flush actions={<button className="btn btn-link" onClick={() => navigate("/trainings")}>查看全部 <Icon name="arrow" size={14}/></button>}>
      {data.sessions.length === 0 ? <div className="empty">还没有训练记录。</div> : <div className="table-wrap"><table className="table compact-list"><thead><tr><th>病例</th><th>科室</th><th>模拟时间</th><th>状态</th><th/></tr></thead><tbody>{data.sessions.slice(0, 5).map((s) => <tr key={s.session_id}><td className="list-heading"><strong>{s.case.public_id}</strong><div className="faint">{s.case.title}</div></td><td data-label="科室">{s.case.specialty}</td><td data-label="模拟时间">{s.sim_time_minutes} 分钟</td><td className="list-state"><span className={`status ${s.sealed ? "ok" : "info"}`}>{s.sealed ? "已完成" : "进行中"}</span></td><td className="list-actions"><button className="btn" onClick={() => navigate(`/training/${s.session_id}${s.sealed ? "/review" : ""}`)}>{s.sealed ? "查看复盘" : "继续训练"}</button></td></tr>)}</tbody></table></div>}
    </Panel>
  </div>;
}

interface Progress {
  count: number; reviewed: number;
  stages: { stage: string; overall: number; recent: number; previous: number | null;
    count: number; window: number; review_id: string | null }[];
}

function LearningProgress() {
  const {data, error, reload} = useLoad(() => get<Progress>("/api/learning-progress"), []);
  if (error) return <button className="btn" onClick={reload}>重新加载能力趋势</button>;
  if (!data?.stages?.length) return null;
  const focus = data.stages.find(s => s.review_id);
  return <Panel title="练习能力趋势" actions={focus && <button className="btn btn-link"
    onClick={() => navigate(`/training/${focus.review_id}/review`)}>优先复盘：{focus.stage}</button>}>
    <p className="muted small">已封存练习 {data.count} 次，其中 {data.reviewed} 次采用最新教师裁定。按每次环节得分率取平均，考核不计入。不同病例难度可能不同。</p>
    <div className="table-wrap"><table className="table compact-list">
      <thead><tr><th>环节</th><th>累计均值</th><th>最近表现</th><th>与前一组相比</th><th>失分回看</th></tr></thead>
      <tbody>{data.stages.map(s => {
        const change = s.previous == null ? null : Math.round(100 * (s.recent - s.previous));
        return <tr key={s.stage}>
          <td className="list-heading">{s.stage}</td>
          <td data-label="累计均值">{pct(s.overall)}（{s.count} 次）</td>
          <td data-label="最近表现">{pct(s.recent)}（{s.window} 次）</td>
          <td data-label="与前一组相比">{change == null ? "再练一次可对比" : change === 0 ? "持平" :
            (change > 0 ? "提高 " : "降低 ") + Math.abs(change) + " 个百分点"}</td>
          <td className="list-actions">{s.review_id ? <button className="btn btn-sm"
            onClick={() => navigate(`/training/${s.review_id}/review`)}>复盘{s.stage}</button> : "近期满分"}</td>
        </tr>;
      })}</tbody>
    </table></div>
  </Panel>;
}
