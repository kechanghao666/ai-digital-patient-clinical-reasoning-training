import { getIdentity } from "./api";

export const profileKey = (name: string) => {
  const who = getIdentity();
  return who ? ["clinic", who.mode, encodeURIComponent(who.user.id || who.ownerId || ""), name].join(":") : "";
};
export function preference(name: string, fallback = "") {
  try { return localStorage.getItem(profileKey(name)) ?? fallback; } catch { return fallback; }
}
export function remember(name: string, value: string) {
  try { const key = profileKey(name); if (!key) return false; localStorage.setItem(key, value); return true; }
  catch { return false; }
}
export const waitOptions = [1, 5, 10, 15, 30, 60, 120];
export function preferredMinutes() {
  const value = preference("waitMinutes");
  return waitOptions.find(n => String(n) === value) ?? 5;
}
export const effortLabel = (v: string) => ({none: "关闭", low: "低", high: "高"}[v] || "默认");
export function preferredEffort(available?: string[]) {
  const choice = preference("patientEffort");
  return available?.includes(choice) ? choice : "";
}
