import { useState } from "react";
import { enc, get, request } from "../api";
import { Icon } from "../icons";
import { navigate } from "../App";
import { Loading, pct, useAction, useLoad } from "../ui";

interface Task {
  id: string; title: string; note: string; due_date: string | null; class_name: string; case_public_id: string;
  case: { title: string; specialty: string; chief_complaint?: string; available: boolean; unavailable_reason?: string | null };
  status: "not_started" | "in_progress" | "completed"; attempts: number; best_ratio: number | null;
  open_session_id: string | null; latest_sealed_session_id: string | null; needs_review: boolean;
  // practice（默认）或 exam（正式考核，服务端禁止提示）。
  assessment_mode?: "practice" | "exam";
}
const STATUS = { not_started: ["未开始", ""], in_progress: ["进行中", "info"], completed: ["已完成", "ok"] } as const;

function dueLabel(due: string | null) {
  if (!due) return { text: "不限", tone: "" };
  const now = new Date();
  const days = (Date.parse(due) - Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())) / 86400000;
  if (days < 0) return { text: `${due}（已截止）`, tone: "bad" };
  if (days === 0) return { text: "今天截止", tone: "warn" };
  if (days === 1) return { text: "明天截止", tone: "warn" };
  if (days <= 2) return { text: `${due}（剩 ${days} 天）`, tone: "warn" };
  return { text: due, tone: "" };
}

export function Tasks() {
  const { data, error, reload } = useLoad(() => get<Task[]>("/api/assignments"), []);
  const [show, setShow] = useState<"open" | "all">("open");
  const { busy, run } = useAction();
  if (!data) return <Loading error={error} onRetry={reload} />;
  const open = data.filter((t) => t.open_session_id || t.status !== "completed");
  const rows = show === "all" ? data : open;
  const start = (t: Task) => run(t.id, async () => {
    const r = await request<{ session_id: string }>("POST", `/api/assignments/${enc(t.id)}/start`);
    navigate(`/training/${r.session_id}`);
  });
  return (
    <div className="stack-lg">
      <div className="page-title">
        <h1>我的任务</h1>
        <div className="segmented" role="group" aria-label="筛选">
          <button aria-pressed={show === "open"} onClick={() => setShow("open")}>待完成 {open.length}</button>
          <button aria-pressed={show === "all"} onClick={() => setShow("all")}>全部 {data.length}</button>
        </div>
      </div>
      {open.length > 0 && <div className="record-summary">
        <span>待完成 <b>{open.length}</b> 项</span>
        <span>可继续训练 <b>{open.filter(t => t.open_session_id).length}</b> 项</span>
        <span>已完成 <b>{data.filter(t => t.status === "completed").length}</b> 项</span>
      </div>}
      <section className="panel">
        {rows.length === 0 ? <div className="empty empty-action">
          <Icon name={data.length ? "check" : "tasks"} size={28}/>
          <p>{data.length ? "任务都已完成。" : "老师还没有布置任务，可以先到病例库自主练习。"}</p>
          {data.length ? <button className="btn" onClick={() => setShow("all")}>查看已完成任务</button>
            : <button className="btn" onClick={() => navigate("/library")}>前往病例库</button>}
        </div> : (
          <div className="table-wrap"><table className="table compact-list">
            <thead><tr><th>任务</th><th>病例</th><th>班级</th><th>截止日期</th><th>状态</th><th className="num">最好成绩</th><th /></tr></thead>
            <tbody>{rows.map((t) => {
              const due = dueLabel(t.due_date);
              const [label, tone] = STATUS[t.status];
              return (
                <tr key={t.id}>
                  <td className="list-heading"><strong>{t.title}</strong>
                    {t.assessment_mode === "exam" && <div className="faint">正式考核：开训冻结条件，提示已关闭</div>}
                    {t.note && <div className="faint">{t.note}</div>}</td>
                  <td data-label="病例"><div>{t.case_public_id} <span className="faint">{t.case.specialty}</span></div></td>
                  <td data-label="班级">{t.class_name}</td>
                  <td data-label="截止日期"><span title={t.due_date || undefined} className={due.tone ? `status ${due.tone}` : ""}>{due.text}</span></td>
                  <td className="list-state"><span className={`status ${tone}`}>{label}</span>{t.needs_review && <div className="faint">部分评分待教师复核</div>}</td>
                  <td className="num" data-label="最好成绩">{t.needs_review && t.best_ratio == null ? "待复核" : pct(t.best_ratio)}</td>
                  <td className="list-actions"><div className="row">
                    {t.latest_sealed_session_id && <button className="btn" onClick={() => navigate(`/training/${t.latest_sealed_session_id}`)}>查看复盘</button>}{" "}
                    <button className={`btn ${t.status === "completed" ? "" : "btn-primary"}`} disabled={(!t.case.available && !t.open_session_id) || busy !== null} onClick={() => start(t)}>
                      {busy === t.id ? "正在进入…" : t.open_session_id ? "继续" : t.status === "completed" ? "再练一次" : "开始"}</button>
                    </div>
                    {!t.case.available && <div className="faint">{t.case.unavailable_reason === "stopped"
                      ? t.open_session_id ? "该版本已停止新训练，已有训练可继续。" : "该版本已停止新训练，请联系教师重新选版。"
                      : t.case.unavailable_reason === "department_disabled"
                        ? "该病例所属科室或亚专科当前未启用，请联系管理员。"
                        : "该病例当前不可用，请联系教师。"}</div>}
                  </td>
                </tr>
              );
            })}</tbody>
          </table></div>
        )}
      </section>
    </div>
  );
}
