import type { CaseSummary } from "../types";
import { fmt } from "../ui";

export const ACTION: Record<string, string> = {
  ask: "问诊", order_exam: "开单", wait: "时间推进", submit_differential: "鉴别诊断", submit_diagnosis: "诊断",
  plan_treatment: "处置计划", execute_treatment: "执行处置", update_notes: "保存病历", seal: "提交",
};

interface ComparisonRow {
  item_id: string; other_item_id?: string; stage: string; description: string;
  current_score: number; current_max: number; other_score?: number; other_max?: number;
  side?: "other"; current_reviewed?: number; other_reviewed?: number;
  current_evidence?: {seq: number; action: string; question?: string}[];
  other_evidence?: {seq: number; action: string; question?: string}[];
  reason?: string;
}
export interface PracticeComparison {
  current: { case: CaseSummary; session_id: string; total: number; max: number; adjudication_revision: number };
  other: { case: CaseSummary; session_id: string; total: number; max: number; adjudication_revision: number };
  comparable_items: ComparisonRow[]; not_comparable_items: ComparisonRow[]; notice: string;
}

export function ComparisonView({ comparison, currentSession }: { comparison: PracticeComparison; currentSession: string }) {
  const side = (label: string, info: PracticeComparison["current"]) => (
    <div><b>{info.case.public_id} v{info.case.version}</b>（{info.case.title}）
      <div className="muted">{label}　{fmt(info.total)}/{fmt(info.max)} 分　
        裁定版本 {info.adjudication_revision || "无"}　
        <span className="mono small">训练号 {info.session_id === currentSession ? "本页" : info.session_id.slice(0, 8)}</span></div></div>
  );
  return (
    <div className="stack small" style={{ borderTop: "1px solid var(--line-2)", paddingTop: 8 }}>
      <div className="row" style={{ gap: 24, flexWrap: "wrap" }}>
        {side("本次失分训练", comparison.current)}{side("配对再练", comparison.other)}
      </div>
      {comparison.comparable_items.length > 0 ? (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>可比评分项</th><th className="num">本次</th><th className="num">再练</th></tr></thead>
          <tbody>{comparison.comparable_items.map((row) => (
            <tr key={row.item_id}>
              <td>{row.description}<div className="faint mono">{row.item_id} ↔ {row.other_item_id}</div></td>
              <td className="num"><span className={`status ${row.current_score >= row.current_max ? "ok" : row.current_score > 0 ? "warn" : "bad"}`}>{fmt(row.current_score)}/{fmt(row.current_max)}</span>{row.current_reviewed != null && <div>教师裁定 {fmt(row.current_reviewed)}</div>}
                {row.current_evidence?.map(e => <div key={e.seq} className="faint">#{e.seq} {e.question || ACTION[e.action] || e.action}</div>)}</td>
              <td className="num"><span className={`status ${row.other_score! >= row.other_max! ? "ok" : row.other_score! > 0 ? "warn" : "bad"}`}>{fmt(row.other_score!)}/{fmt(row.other_max!)}</span>{row.other_reviewed != null && <div>教师裁定 {fmt(row.other_reviewed)}</div>}
                {row.other_evidence?.map(e => <div key={e.seq} className="faint">#{e.seq} {e.question || ACTION[e.action] || e.action}</div>)}</td>
            </tr>))}
          </tbody></table></div>
      ) : <div className="muted">两病例量表没有同名评分项，无可比项。</div>}
      {comparison.not_comparable_items.length > 0 && (
        <details className="fold"><summary>不可比项 {comparison.not_comparable_items.length} 条（量表不同，只列不计分）</summary>
          <ul className="small muted" style={{ margin: 0, paddingLeft: 18 }}>
            {comparison.not_comparable_items.map((row) => (
              <li key={`${row.side || "current"}:${row.item_id}`}>{row.stage}　{row.description}：{row.side === "other" ? `再练 ${fmt(row.other_score!)}/${fmt(row.other_max!)}` : `本次 ${fmt(row.current_score)}/${fmt(row.current_max)}`}——{row.reason}</li>))}
          </ul>
        </details>
      )}
      <p className="faint" style={{ margin: 0 }}>{comparison.notice}</p>
    </div>
  );
}
