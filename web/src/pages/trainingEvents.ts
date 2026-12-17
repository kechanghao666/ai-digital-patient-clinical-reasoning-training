import { useMemo } from "react";
import type { SessionDetail, TrainingEvent } from "../types";

// Map the full history before filtering so that a filtered replay keeps the right order names.
export function useExamNames({ events, orders }: SessionDetail["state"]) {
  return useMemo(() => {
    const names = new Map<string, string>();
    let i = 0;
    for (const e of events) {
      if (e.action !== "order_exam") continue;
      const order = orders[i++];
      if (order) names.set(e.event_id, order.exam_name);
    }
    return names;
  }, [events, orders]);
}

export function evidenceOption(e: TrainingEvent) {
  const exams = e.result.exam_results || [];
  const label = e.action === "ask" ? "问：" + (e.intent || "") + (exams.length ? " · 回报：" + exams.map(x => x.name).join("、") : "")
    : exams.length ? (e.action === "order_exam" ? "开单并回报：" : "回报：") + exams.map(x => x.name).join("、")
    : e.action === "order_exam" ? "开单"
    : e.result.clinical_updates?.length ? "病情变化" : "记录";
  return { id: e.event_id, label: "#" + e.seq + " " + label };
}
