import { useState } from "react";
import { openReview } from "./reviewNavigation";
import { get } from "../../api";
import { navigate } from "../../App";
import type { TodoEntry } from "../../types";
import { Loading, Msg, Panel, useLoad } from "../../ui";
import { Icon } from "../../icons";

const KINDS = [
  { id: "all", label: "全部待办", hint: "需要教师处理的事项", icon: "todo" },
  { id: "appeal", label: "学生异议", hint: "查看原分与申诉依据", icon: "feedback" },
  { id: "needs_review", label: "评分复核", hint: "系统无法判定项", icon: "score" },
  { id: "feedback_pending", label: "反馈发布", hint: "待教师审核与发布", icon: "tasks" },
] as const;

export function TodoCenter({ params }: { params: URLSearchParams }) {
  const current = KINDS.find(k => k.id === params.get("kind")) ?? KINDS[0];
  const kind = current.id;
  const [query, setQuery] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const { data, error, reload } = useLoad(() => get<{ entries: TodoEntry[]; counts: Record<string, number>; notice: string }>("/api/teacher/todo"), []);
  if (!data) return <Loading error={error} onRetry={reload}/>;
  const refresh = async () => {
    setRefreshing(true);
    try { await reload(); } finally { setRefreshing(false); }
  };
  const term = query.trim().toLowerCase();
  const entries = data.entries.filter(e => (kind === "all" || e.kind === kind) && (!term ||
    [e.display_name, e.username, e.class_name, e.public_id, e.case_title, e.detail].some(v => v?.toLowerCase().includes(term))));
  const open = (entry: TodoEntry) => navigate(openReview(entry, "center", kind));
  return <div className="stack-lg todo-page">
    <div className="page-title">
      <div><h1>待办中心</h1><p className="page-subtitle">集中处理评分异常、学生异议与教师反馈发布。</p></div>
      <button className="btn" onClick={refresh} disabled={refreshing}><Icon name="refresh" size={16}/>{refreshing ? "刷新中…" : "刷新"}</button>
    </div>
    {error && <Msg tone="warn">刷新失败，仍显示上次的待办。{error}</Msg>}
    <div className="metric-grid todo-metrics" role="group" aria-label="按类型筛选待办">
      {KINDS.map(k => <button key={k.id} className={`metric-card ${kind === k.id ? "selected" : ""}`}
        aria-pressed={kind === k.id} onClick={() => navigate("/teacher/todo?kind=" + k.id)}>
        <span>{k.label}</span><strong>{k.id === "all" ? data.entries.length : data.counts[k.id] || 0}</strong>
        <small>{k.hint}</small><i className="metric-icon"><Icon name={k.icon}/></i>
      </button>)}
    </div>
    {data.entries.length > 0 && <div className="row">{entries.length > 0 && <button className="btn btn-primary" onClick={() => open(entries[0])}>处理首项</button>}
      {["处置依据", "替代", "复合问题"].filter(label => data.entries.some(e => e.detail.includes(label))).map(label =>
        <button key={label} className="btn" aria-pressed={query === label} onClick={() => {setQuery(query === label ? "" : label); navigate("/teacher/todo?kind=all");}}>{label}</button>)}
      {data.entries.some(e => e.detail.includes("问答待核对")) &&
        <button className="btn" aria-pressed={query === "问答待核对"} onClick={() => {setQuery(query === "问答待核对" ? "" : "问答待核对"); navigate("/teacher/todo?kind=all");}}>问答待核对</button>}
    </div>}
    <Panel className="todo-list" title={current.label} flush actions={<>
      <span className="faint" role="status">{entries.length} 项</span>
      <label className="control-caption" htmlFor="todo-search">搜索学生、病例或复核原因</label><input id="todo-search" type="search" className="input" aria-label="搜索待办" value={query} onChange={e => setQuery(e.target.value)}/>
    </>}>
      {entries.length === 0 ? <div className="empty empty-action">
        <Icon name={term ? "search" : "check"} size={28}/>
        <p>{term ? "当前分类中没有匹配的待办。" : "当前没有需要处理的事项。"}</p>
        {term && <button className="btn" onClick={() => setQuery("")}>清除搜索</button>}
      </div> : <div className="table-wrap"><table className="table todo-table compact-list">
        <thead><tr><th>类型</th><th>学生</th><th>班级</th><th>病例</th><th>待办事项</th><th>提交时间</th><th/></tr></thead>
        <tbody>{entries.map(entry => <tr key={`${entry.kind}-${entry.session_id}`}>
          <td className="list-state"><span className={`status ${entry.kind === "appeal" ? "warn" : entry.kind === "needs_review" ? "bad" : "info"}`}>{entry.kind_label}</span></td>
          <td className="list-heading"><strong>{entry.display_name}</strong><div className="faint mono">{entry.username}</div></td>
          <td data-label="班级">{entry.class_name}</td>
          <td data-label="病例"><div><strong>{entry.public_id}</strong> <span className="faint">v{entry.case_version}</span><div className="faint">{entry.case_title}</div></div></td>
          <td data-label="待办事项">{entry.detail}</td>
          <td data-label="提交时间">{entry.created_at ? new Date(entry.created_at * 1000).toLocaleString("zh-CN") : "时间未记录"}</td>
          <td className="list-actions"><button className="btn btn-primary" onClick={() => open(entry)}>{entry.kind === "feedback_pending" ? "审核反馈" : "进入复核"}<Icon name="arrow" size={14}/></button></td>
        </tr>)}</tbody>
      </table></div>}
    </Panel>
    <p className="faint">{data.notice}</p>
  </div>;
}
