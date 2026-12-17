import { useEffect, useState, type FormEvent } from "react";
import { ApiError, get, request, setIdentity, type User } from "../api";
import { NOTICE } from "../App";
import { Brand } from "../Brand";
import { ClinicalScene } from "./ClinicalScene";
import { Icon } from "../icons";
import { Msg } from "../ui";

export function Login() {
  const [mode, setMode] = useState<"local" | "demo" | null>(null);
  const [configError, setConfigError] = useState<string | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [demoRole, setDemoRole] = useState<"student" | "teacher">("student");
  const [demoName, setDemoName] = useState("demo-student");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [visible, setVisible] = useState(false);
  const connect = () => {
    setConfigError(null);
    get<{ mode: "local" | "demo" }>("/api/auth/config").then((c) => setMode(c.mode))
      .catch((e) => setConfigError(e instanceof ApiError ? e.message : "无法连接服务"));
  };
  useEffect(connect, []);
  useEffect(() => { setDemoName(demoRole === "teacher" ? "teacher-demo" : "demo-student"); }, [demoRole]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!mode || busy) return;
    setVisible(false);
    setError(null);
    setBusy(true);
    try {
      if (mode === "local") {
        const result = await request<{ token: string; user: User }>("POST", "/api/auth/login", { username: username.trim(), password });
        setIdentity({ mode: "local", token: result.token, user: result.user });
      } else {
        const ownerId = demoName.trim();
        const ok = demoRole === "teacher" ? ownerId.startsWith("teacher-") : /^(demo|student)-/.test(ownerId);
        if (!ok) throw new ApiError(400, demoRole === "teacher" ? "演示教师身份须以 teacher- 开头" : "演示学生身份须以 demo- 或 student- 开头");
        const probe = await fetch(demoRole === "teacher" ? "/api/teacher/cases" : "/api/cases", { headers: { "X-Owner-Id": ownerId } });
        if (!probe.ok) throw new ApiError(probe.status, "演示身份仅在开发模式下可用");
        setIdentity({ mode: "demo", ownerId, user: { id: ownerId, username: ownerId, display_name: ownerId, role: demoRole } });
      }
      window.location.hash = "";
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "登录失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-page">
      <ClinicalScene/>
      <header className="login-brand"><Brand/></header>
      <main>
        <section className="login-header">
          <div className="signal" aria-hidden="true">
            <svg viewBox="0 0 124 40" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round">
              <path d="M0 22H28L36 14L44 26L53 2L63 37L72 22H88L94 16L100 22H124"/>
            </svg>
          </div>
          <strong>AI 数字病人</strong>
          <span>临床思维训练系统</span>
          <p>病史采集 · 检查选择 · 鉴别诊断 · 临床诊断 · 治疗决策</p>
        </section>
        <div className="login-box">
          <h1>账号登录</h1>
          <p>{configError ? "登录服务暂不可用" : !mode ? "正在连接服务…" : mode === "demo" ? "本机演示模式" : "学生和教师请使用学校分配的账号"}</p>
          <form onSubmit={submit}>
            {configError && <><Msg tone="bad">{configError}</Msg><button className="btn" type="button" onClick={connect}>重新连接</button></>}
            {mode === "local" && <>
              <label className="field"><span>账号</span>
                <input className="input" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required maxLength={64} autoFocus /></label>
              <div className="field"><label htmlFor="login-password">密码</label>
                <div className="login-password">
                  <input id="login-password" className="input" type={visible ? "text" : "password"} autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required maxLength={128} />
                  <button type="button" disabled={busy} onClick={() => setVisible(!visible)} aria-label={visible ? "隐藏密码" : "显示密码"}>
                    <svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
                      <path d="M2 12Q12 -3 22 12Q12 27 2 12Z"/><circle cx="12" cy="12" r="3"/>{visible && <path d="M3 3L21 21"/>}
                    </svg>
                  </button>
                </div>
              </div>
            </>}
            {mode === "demo" && <>
              <div className="segmented" role="group" aria-label="角色">
                <button type="button" aria-pressed={demoRole === "student"} onClick={() => setDemoRole("student")}><Icon name="user"/>学生</button>
                <button type="button" aria-pressed={demoRole === "teacher"} onClick={() => setDemoRole("teacher")}><Icon name="classes"/>教师</button>
              </div>
              <label className="field"><span>演示身份</span>
                <input className="input" value={demoName} onChange={(e) => setDemoName(e.target.value)} required maxLength={64} /></label>
            </>}
            {error && <Msg tone="bad">{error}</Msg>}
            {mode && <button className="btn btn-primary btn-lg" disabled={busy}>{busy ? "登录中…" : "登录"}<Icon name="arrow"/></button>}
            {mode === "local" && <p className="faint">忘记密码请联系任课教师重置。</p>}
          </form>
        </div>
      </main>
      <footer className="login-foot">{NOTICE}</footer>
    </div>
  );
}
