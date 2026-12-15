import { useEffect } from "react";
import { preference, remember } from "../../preferences";

const kinds = ["病例建设", "评分复核", "反馈复核"] as const;
type Kind = typeof kinds[number];
function total(kind: Kind) { return Number(preference("active:"+kind)) || 0; }
export function workload() {
  return kinds.map(k => k + " " + (total(k)/60000).toFixed(1) + " 分钟").join("　");
}
// Only measure visible, focused intervals between actual interactions. No student content is stored.
export function useWorkload(kind: Kind, enabled: boolean) {
  useEffect(() => {
    if (!enabled) return;
    let last: number | undefined;
    const reset = () => { last = undefined; };
    const tick = () => {
      if (document.hidden || !document.hasFocus()) return reset();
      const now = performance.now();
      if (last !== undefined && now-last <= 60000) remember("active:"+kind,String(total(kind)+now-last));
      last = now;
    };
    const events = ["keydown", "pointerdown", "wheel"];
    events.forEach(e=>window.addEventListener(e,tick,{passive:true}));
    window.addEventListener("blur",reset);
    document.addEventListener("visibilitychange",reset);
    return () => {
      events.forEach(e=>window.removeEventListener(e,tick));
      window.removeEventListener("blur",reset);
      document.removeEventListener("visibilitychange",reset);
    };
  }, [enabled,kind]);
}
