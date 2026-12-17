import { Icon } from "../icons";
import { get } from "../api";
import { navigate } from "../App";
import type { SessionSummary } from "../types";
import { Loading, useLoad } from "../ui";

const SCORE: Record<string, [string, string]> = { complete: ["已评分", "ok"], needs_review: ["待教师复核", "warn"], failed: ["评分失败", "bad"] };
const FEEDBACK: Record<string, [string, string]> = {
  none: ["未生成", ""],
  pending_teacher_review: ["反馈待教师复核", "warn"],
  teacher_reviewed: ["教师已发布", "ok"],
  local_rules: ["系统反馈", "info"],
};

export function MyTrainings({ filter: selection }: { filter: string | null }) {
  const { data, error, reload } = useLoad(() => get<SessionSummary[]>("/api/sessions"), []);
  const filter = selection === "open" || selection === "sealed" ? selection : "all";
  const setFilter = (id: string) => navigate(id === "all" ? "/trainings" : `/trainings?filter=${id}`);
  if (!data) return <Loading error={error} onRetry={reload} />;
  const sealed = data.filter(s => s.sealed).length;
  const rows = data.filter((s) => filter === "all" || s.sealed === (filter === "sealed"));
  return (
    <div className="stack-lg">
      <div className="page-title">
        <h1>训练记录</h1>
        <div className="segmented" role="group" aria-label="筛选">
          {([["all", "全部"], ["open", "进行中"], ["sealed", "已完成"]] as const).map(([id, label]) =>
            <button key={id} aria-pressed={filter === id} onClick={() => setFilter(id)}>{label}</button>)}
        </div>
      </div>
      {data.length > 0 && <div className="record-summary">
        <span>累计训练 <b>{data.length}</b> 次</span>
        <span>进行中 <b>{data.length - sealed}</b> 次</span>
        <span>已封存 <b>{sealed}</b> 次</span>
        <span>累计模拟时间 <b>{data.reduce((sum,s) => sum + s.sim_time_minutes,0)}</b> 分钟</span>
      </div>}
      <section className="panel">
        {rows.length === 0 ? <div className="empty empty-action"><Icon name="history" size={36}/><p>{data.length ? "没有符合筛选条件的训练。" : "暂无训练记录。"}</p>
          {data.length ? <button className="btn" onClick={() => setFilter("all")}>查看全部训练</button>
            : <button className="btn" onClick={() => navigate("/library")}>前往病例库</button>}
        </div> : (
          <div className="table-wrap"><table className="table compact-list">
            <thead><tr><th>训练编号</th><th>病例</th><th>主诉</th><th className="num">模拟用时</th><th className="num">操作数</th><th>状态</th><th>反馈</th><th /></tr></thead>
            <tbody>{rows.map((s) => {
              const [fbLabel, fbTone] = FEEDBACK[s.feedback_status || "none"] || FEEDBACK.none;
              return (
                <tr key={s.session_id}>
                  <td className="mono" data-label="训练编号">{s.summary_id}</td>
                  <td className="list-heading">{s.case.public_id} <span className="faint">v{s.case.version}</span><div className="faint">{s.case.specialty}</div></td>
                  <td data-label="主诉">{s.case.chief_complaint}</td>
                  <td className="num" data-label="模拟用时">{s.sim_time_minutes} 分</td>
                  <td className="num" data-label="操作数">{s.event_count}</td>
                  <td className="list-state">{s.sealed ? <span className={`status ${SCORE[s.score_status || ""]?.[1] || ""}`}>{SCORE[s.score_status || ""]?.[0] || "已完成"}</span> : <span className="status info">进行中</span>}</td>
                  <td data-label="反馈">{s.sealed ? <span className={`status ${fbTone}`}>{fbLabel}</span> : <span className="faint">尚未提交</span>}</td>
                  <td className="num list-actions"><button className="btn" onClick={() => navigate(`/training/${s.session_id}`)}>{s.sealed ? "复盘" : "继续"}</button></td>
                </tr>);
            })}</tbody>
          </table></div>
        )}
      </section>
    </div>
  );
}
