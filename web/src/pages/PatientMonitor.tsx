import { CLINICAL_STATE, patientLine, type SessionDetail } from "../types";

// One ECG-like complex repeated; the strip sweeps continuously and turns red, faster, when the patient deteriorates.
const BEAT = "h18 l4 -3 l4 3 h6 l3 4 l4 -30 l4 34 l3 -8 h10 l6 -6 l6 6 h22";
const TRACE = `M0 26 ${Array.from({ length: 12 }, () => BEAT).join(" ")}`;

export function Monitor({ data, sealed }: { data: SessionDetail; sealed: boolean }) {
  const { state } = data;
  const clinical = CLINICAL_STATE[state.clinical_state] || { label: state.clinical_state, tone: "ok" };
  const trace = sealed ? "idle" : clinical.tone === "bad" ? "bad" : "";
  return (
    <section className="monitor" aria-label="患者信息">
      <div className="who">
        <div className="avatar" aria-hidden="true">{data.case.patient?.sex || "患"}</div>
        <div style={{ minWidth: 0 }}>
          <div className="pt">模拟患者 <span>{patientLine(data.case)}</span></div>
          <div className="facts">
            <span>主诉 <b>{data.case.chief_complaint}</b></span><span>{data.case.specialty}</span>
            <span>病例 {data.case.public_id} v{data.case.version}</span><span>训练号 {state.session_id.slice(0, 8)}</span>
          </div>
        </div>
      </div>
      <div className={`trace ${trace}`} aria-hidden="true">
        <svg viewBox="0 0 1080 46" preserveAspectRatio="none"><path d={TRACE} /></svg>
      </div>
      <div className="readouts">
        <div className="readout cyan"><span>模拟时间</span><b>{state.sim_time_minutes}<small>分</small></b></div>
        <div className="readout amber"><span>检查费用</span><b>{state.exam_cost_total ?? 0}<small>元</small></b></div>
        <div className="readout green"><span>已获病史</span><b>{state.disclosed_fact_count}<small>条</small></b></div>
        <div className={`readout ${sealed ? "" : clinical.tone}`}><span>{sealed ? "训练" : "病情"}</span><b style={{ fontSize: 18 }}>{sealed ? "已提交" : clinical.label}</b></div>
      </div>
    </section>
  );
}
