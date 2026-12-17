import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { get, getIdentity, onIdentityChange, request, setIdentity, type Identity } from "./api";
import { Brand, Network } from "./Brand";
import { Login } from "./pages/Login";
import { Account, ForcedPasswordChange } from "./pages/Account";
import { Tasks } from "./pages/Tasks";
import { Library } from "./pages/Library";
import { MyTrainings } from "./pages/MyTrainings";
import { Training } from "./pages/Training";
import { StudentHome } from "./pages/StudentHome";
import { Classes } from "./pages/teacher/Classes";
import { Dashboard } from "./pages/teacher/Dashboard";
import { CaseManager } from "./pages/teacher/CaseManager";
import { FeedbackReview } from "./pages/teacher/FeedbackReview";
import { ScoreReview } from "./pages/teacher/ScoreReview";
import { TodoCenter } from "./pages/teacher/TodoCenter";
import { Icon, type IconName } from "./icons";

export interface Route { path: string[]; params: URLSearchParams; }
function parse(): Route {
  const raw = window.location.hash.replace(/^#\/?/, "");
  const [path, query = ""] = raw.split("?");
  return { path: path.split("/").filter(Boolean), params: new URLSearchParams(query) };
}
let unsavedGuard: (() => boolean) | null = null;
export function setUnsavedGuard(fn: (() => boolean) | null) { unsavedGuard = fn; }
export function navigate(to: string) {
  if (unsavedGuard && !unsavedGuard()) return;
  window.location.hash = to;
}
function useRoute() {
  const [route, setRoute] = useState(parse);
  useEffect(() => {
    const on = () => setRoute(parse());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

export const NOTICE = "教学模拟环境，非真实患者，不用于真实诊疗。评分与反馈仅供参考，以带教医师意见为准。";
export const canTrain = (identity: Identity) => !(identity.mode === "demo" && identity.user.role === "teacher");

interface NavItem { to: string; label: string; icon: IconName; }
interface NavGroup { title: string; items: NavItem[]; }
function navFor(identity: Identity): NavGroup[] {
  const local = identity.mode === "local";
  if (identity.user.role === "teacher") return [{ title: "教学管理", items: [
    { to: "/teacher/overview", label: "教学总览", icon: "home" },
    ...(local ? [{ to: "/teacher/classes", label: "班级与任务", icon: "classes" as const }] : []),
    { to: "/teacher/dashboard", label: "学情统计", icon: "chart" },
    ...(local ? [{ to: "/teacher/todo", label: "待办中心", icon: "todo" as const }] : []),
    { to: "/teacher/cases", label: "病例管理", icon: "cases" },
    ...(!local ? [ { to: "/teacher/scores", label: "评分复核", icon: "score" as const },
    { to: "/teacher/feedback", label: "反馈复核", icon: "feedback" as const }] : []),
  ] }];
  return [{ title: "学习空间", items: [
    ...(local && identity.user.role === "student" ? [
      { to: "/home", label: "训练首页", icon: "home" as const },
      { to: "/tasks", label: "我的任务", icon: "tasks" as const },
    ] : []),
    { to: "/library", label: "病例库", icon: "library" },
    { to: "/trainings", label: "训练记录", icon: "history" },
  ] }];
}
function home(identity: Identity) {
  if (identity.user.role === "teacher") return "/teacher/overview";
  return identity.mode === "local" ? "/home" : "/library";
}
function crumbsFor(route: Route, identity: Identity): string[] {
  const [section, sub] = route.path;
  if (section === "training") return ["训练记录", "训练工作台"];
  if (section === "home") return ["训练首页"];
  if (section === "tasks") return ["我的任务"];
  if (section === "library") return ["病例库"];
  if (section === "trainings") return ["训练记录"];
  if (section === "account") return ["账号设置"];
  if (section === "teacher") {
    if (sub === "overview") return ["教学总览"];
    if (sub === "classes") return route.path[2] ? ["班级与任务", "班级详情"] : ["班级与任务"];
    if (sub === "todo") return ["待办中心"];
    if (sub === "cases") return ["病例管理"];
    if (sub === "scores") return ["待办中心", "评分复核"];
    if (sub === "feedback") return ["待办中心", "反馈复核"];
    return ["教学管理", "学情统计"];
  }
  return [identity.user.role === "teacher" ? "教学管理" : "学习空间"];
}

export function Header({ identity, onLogout, route }: { identity?: Identity | null; onLogout?: () => void; route?: Route }) {
  const [mode, setMode] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [noticeVersion, setNoticeVersion] = useState(0);
  useEffect(() => {
    const refresh = () => setNoticeVersion(n => n + 1);
    window.addEventListener("review:saved", refresh);
    return () => window.removeEventListener("review:saved", refresh);
  }, []);
  const [noticeCount, setNoticeCount] = useState(0);
  useEffect(() => { get<{ patient_adapter: string; role_configuration?: Record<string,string> }>("/health").then((h) => setMode(Object.values(h.role_configuration || {}).includes("incomplete") ? "incomplete" : h.patient_adapter)).catch(() => setMode(null)); }, []);
  const name = identity ? identity.user.display_name || identity.user.username : "";
  const teacher = identity?.user.role === "teacher";
  useEffect(() => {
    let current = true;
    if (!identity || identity.mode !== "local" || identity.user.must_change_password) { setNoticeCount(0); return; }
    const load = teacher
      ? get<{ counts: Record<string, number> }>("/api/teacher/todo").then((r) => Object.values(r.counts || {}).reduce((n, v) => n + v, 0))
      : get<{ status: string; open_session_id: string | null }[]>("/api/assignments").then((rows) => rows.filter((r) => r.status !== "completed" || r.open_session_id).length);
    load.then((count) => { if (current) setNoticeCount(count); }).catch(() => { if (current) setNoticeCount(0); });
    return () => { current = false; };
  }, [identity?.user.id, identity?.mode, teacher, noticeVersion, route?.path.join("/")]);
  const [reviewCase, setReviewCase] = useState("");
  useEffect(() => {
    const change = (e: Event) => setReviewCase((e as CustomEvent<string>).detail);
    window.addEventListener("review:case", change);
    return () => window.removeEventListener("review:case", change);
  }, []);
  const reviewing = route?.path[0] === "teacher" && route?.path[1] === "scores";
  const crumbs = identity && route ? crumbsFor(route, identity) : [];
  if (reviewing && reviewCase) crumbs.push(reviewCase);
  const search = (e: FormEvent) => {
    e.preventDefault();
    if (!identity || !query.trim()) return;
    const target = teacher ? "/teacher/cases" : "/library";
    navigate(`${target}?query=${encodeURIComponent(query.trim())}`);
  };
  return (
    <header className={`header${identity ? "" : " login-header"}`}>
      <span className="product"><Brand/></span>
      {identity && <nav className="breadcrumbs" aria-label="面包屑">
        <button className="header-icon" aria-label="工作台首页" onClick={() => navigate(home(identity))}><Icon name="home"/></button>
        {crumbs.map((item, i) => <span key={item}>{i > 0 && <Icon name="chevron" size={13}/>}{item}</span>)}
      </nav>}
      {reviewing && <span className="review-tools" id="review-tools"/>}
      {identity && <form className="global-search" onSubmit={search} role="search">
        <label className="control-caption" htmlFor="case-search">搜索病例</label><input id="case-search" type="search" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="搜索病例"/>
        <button aria-label="提交病例搜索" disabled={!query.trim()} title="搜索病例"><Icon name="search" size={16}/></button>
      </form>}
      <div className="header-spacer"/>
      <span className={`engine ${mode ? "online" : "offline"}`}><i/>{mode === "incomplete" ? "模型配置不全" : mode === "spark" ? "星火直连" : mode === "nexent" ? "Nexent 智能体" : mode === "simulator" ? "本地规则引擎" : "服务未连接"}</span>
      {identity ? <div className="user">
        <button className="header-icon" aria-label="待办通知" title={noticeCount ? `${noticeCount} 项待办` : "暂无待办"} onClick={() => navigate(teacher ? identity.mode === "local" ? "/teacher/todo" : "/teacher/dashboard" : "/tasks")}><Icon name="bell"/>{noticeCount > 0 && <i className="notify-dot"/>}</button>
        {identity.mode === "local" && <button className="header-icon" aria-label="账号设置" onClick={() => navigate("/account")}><Icon name="settings"/></button>}
        <span className="user-name"><b>{name}</b><small>{teacher ? "教师" : "学生"}{identity.mode === "demo" ? " · 演示" : ""}</small></span>
        <span className="user-avatar">{name.slice(0, 1) || <Icon name="user"/>}</span>
        <button className="header-icon" onClick={onLogout} aria-label="退出登录"><Icon name="logout"/></button>
      </div> : <span className="login-env">{mode ? "服务已连接" : "正在连接服务"}</span>}
    </header>
  );
}

export function App() {
  const [identity, setLocal] = useState<Identity | null>(getIdentity);
  const route = useRoute();
  useEffect(() => { const off = onIdentityChange(() => setLocal(getIdentity())); return () => { off(); }; }, []);
  useEffect(() => {
    if (identity?.mode !== "local") return;
    // The session may have expired or changed while the profile was in flight.
    get("/api/auth/me").then(user => {
      if (getIdentity() === identity) setIdentity({ ...identity, user });
    }).catch(() => { if (getIdentity() === identity) setIdentity(null); });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const logout = async () => {
    if (identity?.mode === "local") await request("POST", "/api/auth/logout").catch(() => undefined);
    setIdentity(null);
    window.dispatchEvent(new Event("app:clear-toasts"));
    window.location.hash = "";
  };
  if (!identity) return <Login />;
  if (identity.user.must_change_password) return <ForcedPasswordChange identity={identity} onLogout={logout} />;

  const [section, sub, id] = route.path;
  const current = "/" + route.path.join("/");
  const teacher = identity.user.role === "teacher";
  let page: ReactNode = null;
  if (section === "training" && sub && canTrain(identity)) page = <Training key={sub} sessionId={sub} identity={identity} />;
  else if (section === "home" && identity.mode === "local" && !teacher) page = <StudentHome />;
  else if (section === "tasks" && identity.mode === "local") page = <Tasks />;
  else if (section === "library" && canTrain(identity)) page = <Library key={route.params.toString()} />;
  else if (section === "trainings" && canTrain(identity)) page = <MyTrainings filter={route.params.get("filter")} />;
  else if (section === "account" && identity.mode === "local") page = <Account identity={identity} />;
  else if (section === "teacher" && teacher) {
    page = sub === "overview" ? <TeachingOverview local={identity.mode === "local"} />
      : sub === "classes" && identity.mode === "local" ? <Classes classId={id} snapshots={route.params.get("tab") === "snapshots"} />
      : sub === "todo" && identity.mode === "local" ? <TodoCenter params={route.params} />
      : sub === "cases" ? <CaseManager key={route.params.toString()} selected={route.params.get("query") || undefined} />
      : sub === "feedback" ? <FeedbackReview key={route.params.toString()} params={route.params} />
      : sub === "scores" ? <ScoreReview key={route.params.toString()} params={route.params} />
      : <Dashboard params={route.params} />;
  }
  if (!page) {
    window.location.replace("#" + (identity.mode === "local" ? (teacher ? "/teacher/classes" : "/tasks") : home(identity)));
    return null;
  }
  const groups = navFor(identity);
  const active = (to: string) => (to === "/teacher/todo" && section === "teacher" && (sub === "scores" || sub === "feedback")) || current === to || current.startsWith(to + "/") || (to === "/trainings" && section === "training");
  const link = (item: NavItem) => (
    <a key={item.to} href={`#${item.to}`} aria-current={active(item.to) ? "page" : undefined}
      onClick={(e) => { e.preventDefault(); navigate(item.to); }}><Icon name={item.icon}/><span>{item.label}</span></a>
  );
  const name = identity.user.display_name || identity.user.username;
  return (
    <div className={`app clinical ${section} ${teacher ? "faculty" : "learner"} ${section === "teacher" && sub === "scores" ? "adjudication" : ""}`}>
      <aside className="nav">
        <button className="brand" onClick={() => navigate(home(identity))} aria-label="返回首页">
          <Brand/>
        </button>
        <div className="nav-scroll">
          {groups.map((g) => <div className="nav-group" key={g.title}><div className="nav-title">{g.title}</div>{g.items.map(link)}</div>)}
        </div>
        <Network/>
        <div className="nav-bottom">
          <details className="profile-menu">
            <summary className="nav-user"><span className="nav-avatar">{name.slice(0, 1)}</span><span><strong>{name}</strong><small>{teacher ? "教师" : "学生"}{identity.mode === "demo" ? " · 演示" : ""}</small></span><Icon name="chevron" size={17}/></summary>
            <div>{identity.mode === "local" && <button className="nav-settings" onClick={() => navigate("/account")}><Icon name="settings"/>系统设置</button>}
            <button className="nav-settings" aria-label="结束当前会话" onClick={logout}><Icon name="logout"/>退出登录</button></div>
          </details>
        </div>
      </aside>
      <div className="app-shell">
        <Header identity={identity} onLogout={logout} route={route}/>
        <div className="strip" role="note"><span><i/>{NOTICE}</span></div>
        <nav className="mobile-nav" aria-label="主导航">{groups.flatMap((g) => g.items).map(link)}</nav>
        <main className="content" id="main">{page}</main>
      </div>
    </div>
  );
}

function TeachingOverview({ local }: { local: boolean }) {
  const [counts, setCounts] = useState<Record<string, number>>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    get<{ counts: Record<string, number> }>("/api/teacher/todo")
      .then(r => { if (active) setCounts(r.counts); })
      .catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [local]);
  const links: [IconName, string, string, string][] = [
    ["classes", "班级与任务", "组织课程、维护名单和布置任务", "classes"],
    ["chart", "学情统计", "查看学习进度与五环节表现", "dashboard"],
    ["cases", "病例管理", "查阅病例、量表与教学依据", "cases"],
    ["score", "评分复核", "查看原始证据与教师裁定", "scores"],
    ["feedback", "反馈复核", "核对教学反馈与发布状态", "feedback"],
  ];
  return <div className="stack-lg"><div className="page-title"><h1>教学总览</h1></div>
    <div className="overview-banner"><Icon name="todo" size={34}/><div><h3>待办中心</h3>
      {counts ? `还有 ${Object.values(counts).reduce((x,y) => x+y,0)} 项教学待办` : failed ? "待办统计暂不可用" : "正在读取待办…"}</div>
      <button className="btn btn-primary" onClick={() => navigate(local ? "/teacher/todo" : "/teacher/dashboard")}>查看待办</button></div>
    <div className="overview-links">{links.filter(l => local || l[3] !== "classes").map(([icon, title, detail, path]) =>
      <button key={path} onClick={() => navigate("/teacher/" + path)}><Icon name={icon} size={26}/><strong>{title}</strong><span>{detail}</span><Icon name="chevron" size={18}/></button>)}</div>
  </div>;
}
