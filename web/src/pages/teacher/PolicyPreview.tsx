import { useState } from "react";
import { enc, get } from "../../api";
import { preference, remember } from "../../preferences";
import { Loading, pct, useLoad } from "../../ui";

type Attempt = {owner_id:string; assignment_id:string|null; sealed_at:string|null; ratio:number|null; score_status?:string;
  review:{total_score:number; max_score:number}|null};
type Group = {id:string; name:string; member_ids:string[]};
type Member = {id:string; display_name:string; username:string};
type Task = {id:string; title:string; group_id:string|null};
const defaults = {rotation:"", mentor:"", group:"", task:"", retries:1, rule:"最高分", reviewed:false};

export function PolicyPreview({classId, tasks, groups, members}: {classId:string;tasks:Task[];groups:Group[];members:Member[]}) {
  const storage = "policy:" + classId;
  const [form, setForm] = useState<typeof defaults>(() => {
    try { return {...defaults, ...JSON.parse(preference(storage,"{}"))}; } catch { return defaults; }
  });
  const [notice, setNotice] = useState("");
  const change = (patch:Partial<typeof defaults>) => { setNotice(""); setForm({...form,...patch}); };
  const {data, error, reload} = useLoad(()=>get<{rows:Attempt[]}>("/api/teacher/classes/"+enc(classId)+"/gradebook"),[classId]);
  const task = tasks.find(t=>t.id === form.task);
  const assigned = (group:string|null, id:string) => !group || groups.some(g=>g.id===group && g.member_ids.includes(id));
  const rows = members.filter(m=>task && assigned(form.group,m.id) && assigned(task.group_id,m.id));
  return <div className="stack">
    <p>本机方案预演。以选定任务的封存顺序计算，首次加允许补考次数，不改变正式成绩、带教权限或实际开训次数。</p>
    <div className="row">
      <label>轮转科室与周期<input className="input" value={form.rotation} onChange={e=>change({rotation:e.target.value})}/></label>
      <label>带教教师<input className="input" value={form.mentor} onChange={e=>change({mentor:e.target.value})}/></label>
      <label>分组<select className="select" value={form.group} onChange={e=>change({group:e.target.value})}><option value="">全班</option>
        {groups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label>
      <label>任务<select className="select" value={form.task} onChange={e=>change({task:e.target.value})}><option value="">选择任务</option>
        {tasks.map(t=><option key={t.id} value={t.id}>{t.title}</option>)}</select></label>
      <label>允许补考次数<select className="select" value={form.retries} onChange={e=>change({retries:Number(e.target.value)})}>{[0,1,2,3].map(n=><option key={n}>{n}</option>)}</select></label>
      <label>取值<select className="select" value={form.rule} onChange={e=>change({rule:e.target.value})}>{["最高分","首次","末次","平均分"].map(v=><option key={v}>{v}</option>)}</select></label>
      <label><input type="checkbox" checked={form.reviewed} onChange={e=>change({reviewed:e.target.checked})}/>优先采用教师裁定，缺少裁定时用原分</label>
      <button className="btn" disabled={!task || !form.rotation.trim() || !form.mentor.trim() || !rows.length} onClick={()=>setNotice(remember(storage,JSON.stringify(form)) ? "方案已保存到本机" : "无法保存")}>保存模拟方案</button><span role="status">{notice}</span>
    </div>
    {!data ? <Loading error={error} onRetry={reload}/> : task && rows.map(m=>{
      const attempts = data.rows.filter(r=>r.assignment_id===task.id && r.owner_id===m.id && r.sealed_at && r.ratio!=null)
        .sort((a,b)=>Date.parse(a.sealed_at!)-Date.parse(b.sealed_at!)).slice(0,form.retries+1);
      if (attempts.some(a => a.score_status === "needs_review" && !a.review))
        return <div key={m.id}>{m.display_name || m.username}　待教师复核，暂不取分</div>;
      const scores = attempts.map(a=>form.reviewed && a.review?.max_score ? a.review.total_score/a.review.max_score : a.ratio!);
      const score = form.rule==="最高分" ? Math.max(...scores) : form.rule==="首次" ? scores[0] : form.rule==="平均分" ? scores.reduce((a,b)=>a+b,0)/scores.length : scores[scores.length-1];
      return <div key={m.id}>{m.display_name || m.username}　{scores.length ? scores.map(x=>pct(x)).join(" / ")+" → "+pct(score) : "暂无封存成绩"}</div>;
    })}
  </div>;
}
