import { openReview } from "./reviewNavigation";
import { get } from "../../api";
import { navigate } from "../../App";
import type { TodoEntry } from "../../types";
import { Loading, Panel, useLoad } from "../../ui";
import { Icon } from "../../icons";

const KINDS: { id: "all" | TodoEntry["kind"]; label: string }[] = [
  { id: "all", label: "全部待办" }, { id: "appeal", label: "学生异议" },
  { id: "needs_review", label: "评分复核" }, { id: "feedback_pending", label: "反馈发布" },
];
export function TodoCenter({ params }: { params: URLSearchParams }) {
  const kind = KINDS.find(k => k.id === params.get("kind"))?.id ?? "all";
  const setKind = (id: string) => navigate("/teacher/todo?kind=" + id);
  const { data, error, reload } = useLoad(() => get<{ entries: TodoEntry[]; counts: Record<string, number>; notice: string }>("/api/teacher/todo"), []);
  if (!data) return <Loading error={error} onRetry={reload}/>;
  const entries = kind === "all" ? data.entries : data.entries.filter((e) => e.kind === kind);
  const open = (entry: TodoEntry) => navigate(openReview(entry, "center", kind));
  return <div className="stack-lg">
    <div className="page-title"><div><h1>待办中心</h1><p className="page-subtitle">集中处理评分异常、学生异议与教师反馈发布。</p></div><button className="btn" onClick={() => reload()}><Icon name="refresh" size={16}/>刷新</button></div>
    <div className="metric-grid todo-metrics">
      <button className={`metric-card ${kind === "all" ? "selected" : ""}`} onClick={() => setKind("all")}><span>全部待办</span><strong>{data.entries.length}</strong><small>需要教师处理的事项</small><i className="metric-icon"><Icon name="todo"/></i></button>
      <button className={`metric-card ${kind === "appeal" ? "selected" : ""}`} onClick={() => setKind("appeal")}><span>学生异议</span><strong>{data.counts.appeal || 0}</strong><small>查看原分与申诉依据</small><i className="metric-icon"><Icon name="feedback"/></i></button>
      <button className={`metric-card ${kind === "needs_review" ? "selected" : ""}`} onClick={() => setKind("needs_review")}><span>评分复核</span><strong>{data.counts.needs_review || 0}</strong><small>系统无法判定项</small><i className="metric-icon"><Icon name="score"/></i></button>
      <button className={`metric-card ${kind === "feedback_pending" ? "selected" : ""}`} onClick={() => setKind("feedback_pending")}><span>反馈发布</span><strong>{data.counts.feedback_pending || 0}</strong><small>待教师审核与发布</small><i className="metric-icon"><Icon name="tasks"/></i></button>
    </div>
    <Panel title={KINDS.find((k) => k.id === kind)?.label} flush actions={<div className="segmented">{KINDS.map((k) => <button key={k.id} aria-pressed={kind === k.id} onClick={() => setKind(k.id)}>{k.label}</button>)}</div>}>
      {entries.length === 0 ? <div className="empty"><Icon name="check" size={28}/><p>当前没有需要处理的事项。</p></div> : <div className="table-wrap"><table className="table todo-table"><thead><tr><th>类型</th><th>学生</th><th>班级</th><th>病例</th><th>待办事项</th><th>提交时间</th><th/></tr></thead><tbody>{entries.map((entry) => <tr key={`${entry.kind}-${entry.session_id}`}><td><span className={`status ${entry.kind === "appeal" ? "warn" : entry.kind === "needs_review" ? "bad" : "info"}`}>{entry.kind_label}</span></td><td><strong>{entry.display_name}</strong><div className="faint mono">{entry.username}</div></td><td>{entry.class_name}</td><td><strong>{entry.public_id}</strong> <span className="faint">v{entry.case_version}</span><div className="faint">{entry.case_title}</div></td><td>{entry.detail}</td><td>{entry.created_at ? new Date(entry.created_at * 1000).toLocaleString("zh-CN") : "—"}</td><td><button className="btn btn-primary" onClick={() => open(entry)}>{entry.kind === "feedback_pending" ? "审核反馈" : "进入复核"}<Icon name="arrow" size={14}/></button></td></tr>)}</tbody></table></div>}
    </Panel>
    <p className="faint">{data.notice}</p>
  </div>;
}
