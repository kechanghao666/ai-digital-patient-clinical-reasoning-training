import { useEffect, useState, type FormEvent } from "react";
import { ApiError, get, request, setIdentity, type User } from "../api";
import { NOTICE } from "../App";
import { Brand, Network } from "../Brand";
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
      <main>
        <section className="login-header">
          <div className="login-brand"><Brand/></div>
          <svg className="patient-profile" aria-hidden="true" viewBox="0 0 480 340" fill="none" stroke="currentColor">
            <circle cx="240" cy="167" r="151" opacity=".2"/>
            <circle cx="240" cy="167" r="139" strokeDasharray="1 6" strokeWidth="4" opacity=".45"/>
            <circle cx="240" cy="167" r="117" opacity=".26"/>
            <path strokeWidth="2" fill="#123950" d="M149 286Q180 269 176 231C175 205 139 184 146 130C157 37 298 35 318 120L324 147Q317 156 324 165L341 192Q343 198 324 200L322 213L315 216L321 221L317 227Q322 250 303 251L270 248Q254 247 260 299"/>
            <g opacity=".58">
              <path d="M157 142L189 99L227 77L280 97L301 135L266 166L223 157L196 194L157 142L223 157L189 99L252 118L227 77L223 157L252 118L280 97L266 166L252 118L301 135M196 194L209 231L190 280M209 231L242 262"/>
              {[ [157,142],[189,99],[227,77],[280,97],[301,135],[266,166],[223,157],[196,194],[252,118],[209,231] ].map(([x,y]) => <circle key={x} cx={x} cy={y} r="4" fill="currentColor"/>)}
            </g>
            <path strokeWidth="2.6" strokeLinejoin="round" d="M15 184H89L99 173L111 194L126 135L139 211L151 184H218L235 170L250 184H281M354 184H381L390 173L401 194L410 184H465"/>
            <circle cx="252" cy="118" r="12" strokeWidth="2"/><circle cx="252" cy="118" r="5" fill="#fff"/>
          </svg>
          <p>病史采集　·　检查选择　·　鉴别诊断　·　临床诊断　·　治疗决策</p>
          <Network/>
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
                <button type="button" aria-pressed={demoRole === "student"} onClick={() => setDemoRole("student")}>学生</button>
                <button type="button" aria-pressed={demoRole === "teacher"} onClick={() => setDemoRole("teacher")}>教师</button>
              </div>
              <label className="field"><span>演示身份</span>
                <input className="input" value={demoName} onChange={(e) => setDemoName(e.target.value)} required maxLength={64} /></label>
            </>}
            {error && <Msg tone="bad">{error}</Msg>}
            {mode && <button className="btn btn-primary btn-lg" disabled={busy}>{busy ? "登录中…" : "登录"}</button>}
            {mode === "local" && <p className="faint">忘记密码请联系任课教师重置。</p>}
          </form>
        </div>
      </main>
      <footer className="login-foot">{NOTICE}</footer>
    </div>
  );
}
