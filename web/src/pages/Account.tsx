import { useState, type FormEvent } from "react";
import { ApiError, request, setIdentity, type Identity, type User } from "../api";
import { NOTICE } from "../App";
import { Brand } from "../Brand";
import { Msg, Panel, useLoad } from "../ui";
import { effortLabel, preference, remember, waitOptions, preferredMinutes } from "../preferences";

function PasswordForm({ identity, onDone }: { identity: Identity; onDone?: () => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null); setDone(false);
    if (next.length < 12) return setError("新密码至少 12 个字符");
    if (next !== again) return setError("两次输入的新密码不一致");
    setBusy(true);
    try {
      const result = await request<{ token: string; user: User }>("POST", "/api/auth/password", { current_password: current, new_password: next });
      setIdentity({ ...identity, token: result.token, user: result.user });
      setCurrent(""); setNext(""); setAgain(""); setDone(true);
      onDone?.();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "修改失败");
    } finally { setBusy(false); }
  };
  return (
    <form className="stack password-form" onSubmit={submit}>
      <label className="field"><span>当前密码</span><input className="input" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required /></label>
      <label className="field"><span>新密码</span><input className="input" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required /><small>12–128 个字符</small></label>
      <label className="field"><span>确认新密码</span><input className="input" type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} required /></label>
      {error && <Msg tone="bad">{error}</Msg>}
      {done && <Msg tone="ok">密码已修改，其他设备上的登录已退出。</Msg>}
      <div><button className="btn btn-primary" disabled={busy}>{busy ? "保存中…" : "修改密码"}</button></div>
    </form>
  );
}

export function Account({ identity }: { identity: Identity }) {
  const u = identity.user;
  const {data: config, error, reload} = useLoad(() => request<{efforts:string[], adapter:string}>("GET", "/api/training-options"), []);
  const [minutes, setMinutes] = useState(() => String(preferredMinutes()));
  const [effort, setEffort] = useState(preference("patientEffort"));
  const [status, setStatus] = useState("");
  return (
    <div className="stack-lg account-page">
      <div className="page-title"><h1>账号设置</h1></div>
      <Panel title="基本信息">
        <dl className="kv">
          <dt>姓名</dt><dd>{u.display_name}</dd>
          <dt>账号</dt><dd className="mono">{u.username}</dd>
          <dt>角色</dt><dd>{u.role === "teacher" ? "教师" : "学生"}</dd>
          <dt>账号编号</dt><dd className="mono">{u.id}</dd>
        </dl>
      </Panel>
      <Panel title="训练偏好（本机）">
        <div className="row">
          <label>默认推进分钟 <select className="select" value={minutes} onChange={e=>setMinutes(e.target.value)}>
            {waitOptions.map(n=><option key={n}>{n}</option>)}
          </select></label>
          <label>练习问诊推理强度 <select className="select" disabled={!config?.efforts.length}
            value={config?.efforts.includes(effort) ? effort : ""} onChange={e=>setEffort(e.target.value)}>
            <option value="">跟随服务默认</option>{config?.efforts.map(v=><option value={v} key={v}>{effortLabel(v)}</option>)}
          </select></label>
          <button className="btn" onClick={()=>setStatus(remember("waitMinutes", minutes) && (!config || remember("patientEffort", config.efforts.includes(effort) ? effort : "")) ? "已保存，下次进入训练生效" : "本机无法保存偏好")}>保存偏好</button>
        </div>
        {error && <button className="btn" onClick={reload}>重读训练配置</button>}
        {config && <p className="muted">{config.adapter === "simulator" ? "本地规则引擎" : config.adapter === "nexent" ? "Nexent 智能体" : config.adapter === "spark" ? "星火直连" : config.adapter} · {config.efforts.length ? "仅列出服务已配置档位" : "当前服务未开放自选档位"}。正式考核使用开训配置。</p>}
        <span role="status">{status}</span>
      </Panel>
      {u.role === "teacher" && <Panel title="教学与系统配置">
        <div className="stack">
          <a href="#/teacher/classes?tab=snapshots">选择班级，预演轮转、带教、补考与成绩取值</a>
          <a href="#/teacher/cases">查看科室启用范围及病例覆盖</a>
          <p className="muted">机构管理员可在本机运维台管理科室、账号权限、模型档位和用量提醒。</p>
        </div>
      </Panel>}
      <Panel title="修改密码" className="account-password"><PasswordForm identity={identity} /></Panel>
    </div>
  );
}

export function ForcedPasswordChange({ identity, onLogout }: { identity: Identity; onLogout: () => void }) {
  return (
    <div className="login-page password-setup">
      <header className="login-brand"><Brand/><button className="btn" onClick={onLogout}>退出登录</button></header>
      <main>
        <div className="login-box">
          <div className="head"><h1>设置新密码</h1><p className="faint" style={{ marginTop: 4 }}>首次登录或密码被重置后，须先设置自己的密码。</p></div>
          <PasswordForm identity={identity} />
        </div>
      </main>
      <footer className="login-foot">{NOTICE}</footer>
    </div>
  );
}
