import { enc } from "../../api";
import type { TodoEntry } from "../../types";

export function openReview(entry: TodoEntry, source: "todo" | "center", filter: string) {
  const target = entry.kind === "feedback_pending" ? "feedback" : "scores";
  const key = source === "todo" ? "class_id" : "kind";
  return `/teacher/${target}?owner=${enc(entry.owner_id)}&session=${enc(entry.session_id)}&from=${source}&${key}=${enc(filter)}`;
}

export function reviewReturn(params: URLSearchParams) {
  if (params.get("from") === "todo") {
    const id = params.get("class_id");
    return id ? `/teacher/dashboard?class_id=${enc(id)}` : "/teacher/dashboard";
  }
  const kind = params.get("kind");
  return kind ? `/teacher/todo?kind=${enc(kind)}` : "/teacher/todo";
}
