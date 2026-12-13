"""Teacher class/task and gradebook pages backed by existing roster and dashboard APIs."""
from __future__ import annotations

import csv
import io

import pandas as pd
import streamlit as st



def _classes(api):
    return api("GET", "/api/teacher/classes") or []


def _case_options(api):
    cases = api("GET", "/api/teacher/cases") or []
    labels = {case["public_id"]: f"{case['title']} · {case['public_id']} v{case['version']} · {case['review_status']}"
              for case in cases}
    return cases, labels


def _class_selector(api):
    classes = _classes(api)
    if not classes:
        st.info("尚无班级。先建立班级，再导入学生和布置任务。")
        return classes, None, {}
    names = {item["id"]: item["name"] for item in classes}
    selected = st.selectbox("选择班级", list(names), format_func=names.get, key="classroom_class")
    return classes, selected, names


def _create_class(api):
    with st.expander("新建班级"):
        with st.form("classroom_create_class"):
            name = st.text_input("班级名称", key="classroom_new_name")
            if st.form_submit_button("建立班级", type="secondary") and name.strip():
                if api("POST", "/api/teacher/classes", json={"name": name.strip()}):
                    st.rerun()


def _add_students(api, class_id):
    with st.expander("导入学生"):
        with st.form("classroom_add_students"):
            raw = st.text_area("学生账号（每行一个，可写 账号,姓名）", key="classroom_students")
            if st.form_submit_button("导入班级"):
                rows = []
                for line in raw.splitlines():
                    parts = [part.strip() for part in line.split(",", 1)]
                    if parts and parts[0]:
                        rows.append({"username": parts[0], "display_name": parts[1] if len(parts) > 1 else parts[0]})
                if rows and api("POST", f"/api/teacher/classes/{class_id}/students", json={"students": rows}):
                    st.rerun()


def _group_controls(api, class_id, detail):
    members = detail.get("members", [])
    groups = detail.get("groups", [])
    with st.expander("分组"):
        with st.form("classroom_create_group"):
            name = st.text_input("分组名称", key="classroom_group_name")
            if st.form_submit_button("建立分组") and name.strip():
                if api("POST", f"/api/teacher/classes/{class_id}/groups", json={"name": name.strip()}):
                    st.rerun()
        if groups and members:
            group_names = {g["id"]: g["name"] for g in groups}
            member_names = {m["id"]: f"{m['display_name'] or m['username']} ({m['username']})" for m in members}
            group_id = st.selectbox("加入分组", list(group_names), format_func=group_names.get, key="classroom_join_group")
            member_id = st.selectbox("学生", list(member_names), format_func=member_names.get, key="classroom_join_member")
            if st.button("加入分组", key="classroom_join_button"):
                if api("PUT", f"/api/teacher/classes/{class_id}/groups/{group_id}/students/{member_id}"):
                    st.success("已加入分组。")


def _create_assignment(api, class_id, detail):
    cases, labels = _case_options(api)
    groups = detail.get("groups", [])
    group_names = {None: "整班", **{g["id"]: g["name"] for g in groups}}
    with st.expander("布置任务"):
        with st.form("classroom_assignment"):
            if cases:
                public_id = st.selectbox("病例", list(labels), format_func=labels.get, key="classroom_case")
                title = st.text_input("任务标题（留空使用病例标题）", key="classroom_title")
                due = st.text_input("截止日期 YYYY-MM-DD（可空）", key="classroom_due")
                group_id = st.selectbox("分组任务", list(group_names), format_func=group_names.get, key="classroom_group")
                if st.form_submit_button("布置任务", type="primary"):
                    payload = {"case_public_id": public_id, "title": title.strip(), "due_date": due.strip() or None}
                    if group_id:
                        payload["group_id"] = group_id
                    if api("POST", f"/api/teacher/classes/{class_id}/assignments", json=payload):
                        st.rerun()
            else:
                st.caption("当前没有可布置的病例版本。")


def _copy_assignments(api, class_id, names):
    targets = {cid: name for cid, name in names.items() if cid != class_id}
    with st.expander("把本班任务复制到另一班"):
        if not targets:
            st.caption("至少需要两个班级。")
            return
        target = st.multiselect("目标班级", list(targets), format_func=targets.get, key="classroom_copy_targets")
        due = st.text_input("新截止日期 YYYY-MM-DD（可空）", key="classroom_copy_due")
        if st.button("复制任务设置", key="classroom_copy_button") and target:
            result = api("POST", f"/api/teacher/classes/{class_id}/copy-assignments",
                         json={"target_class_ids": target, "due_date": due.strip() or None})
            if result:
                st.success(result.get("notice", "已处理复制请求。"))


def _gradebook_csv(rows):
    stream = io.StringIO()
    fields = ["学生", "账号", "任务", "病例", "版本", "训练号", "状态", "系统原分", "满分",
              "得分率", "教师复核版本", "复核总分", "复核满分", "任务编号", "任务已撤回"]
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        review = row.get("review") or {}
        writer.writerow({
            "学生": row.get("display_name") or row.get("username"),
            "账号": row.get("username"), "任务": row.get("assignment_title", ""),
            "病例": row.get("case_public_id"), "版本": row.get("case_version"),
            "训练号": row["session_id"], "状态": row.get("status"),
            "任务编号": row["assignment_id"], "任务已撤回": row["assignment_archived"] if row["assignment_id"] else None,
            "系统原分": row.get("total_score"), "满分": row.get("max_score"),
            "得分率": row.get("ratio"), "教师复核版本": review.get("revision"),
            "复核总分": review.get("total_score"), "复核满分": review.get("max_score"),
        })
    return stream.getvalue()


def render_classroom(api) -> None:
    st.subheader("班级任务与成绩册")
    st.caption("任务只保存公开病例号；学生首次开训时固定最新已发布版本。系统原分与教师复核分开显示，未封存训练不按零分计入。")
    _create_class(api)
    classes, class_id, names = _class_selector(api)
    if not class_id:
        return
    detail = api("GET", f"/api/teacher/classes/{class_id}")
    if not detail:
        return
    st.markdown(f"**{detail['name']}** · {len(detail.get('members', []))} 名学生 · {len(detail.get('assignments', []))} 项任务")
    _add_students(api, class_id)
    _group_controls(api, class_id, detail)
    _create_assignment(api, class_id, detail)
    _copy_assignments(api, class_id, names)

    gradebook = api("GET", f"/api/teacher/classes/{class_id}/gradebook")
    if not gradebook:
        return
    st.markdown("**完成矩阵**")
    assignment_rows = []
    for task in detail.get("assignments", []):
        group = task.get("group")
        audience = len(task.get("progress", {}))
        assignment_rows.append({
            "任务": task["title"], "病例": task["case_public_id"], "分组": group or "整班",
            "应完成人数": audience, "已完成": task.get("completed", 0), "进行中": task.get("in_progress", 0),
            "完成率": task.get("completed", 0) / audience if audience else None,
            "平均原始分得分率": task.get("average_ratio"),
        })
    st.dataframe(pd.DataFrame(assignment_rows), hide_index=True, width="stretch",
                 column_config={"完成率": st.column_config.NumberColumn(format="%.1f%%"),
                                "平均原始分得分率": st.column_config.NumberColumn(format="%.1f%%")})

    rows = gradebook.get("rows", [])
    st.markdown("**成绩册（系统原分 + 已有复核）**")
    table = []
    for row in rows:
        review = row.get("review") or {}
        table.append({
            "学生": row.get("display_name") or row.get("username"), "账号": row.get("username"),
            "任务": (row["assignment_title"] or row["assignment_id"] or "自主练习") + ("（已撤回）" if row["assignment_archived"] else ""),
            "病例": row.get("case_public_id"),
            "版本": f"v{row.get('case_version')}", "训练号": row.get("summary_id"),
            "状态": row.get("status"), "系统原分": row.get("total_score"), "满分": row.get("max_score"),
            "得分率": row.get("ratio"), "教师复核": (f"第{review.get('revision')}版 {review.get('total_score')}/{review.get('max_score')}"
                                                   if review else "—"),
        })
    st.dataframe(pd.DataFrame(table), hide_index=True, width="stretch",
                 column_config={"得分率": st.column_config.NumberColumn(format="%.1f%%")})
    item_rows = []
    for row in rows:
        for item in row.get("item_scores", []):
            item_rows.append({"学生": row.get("display_name") or row.get("username"), "病例": row.get("case_public_id"),
                              "版本": f"v{row.get('case_version')}", "训练号": row.get("summary_id"),
                              "环节": item["stage"], "评分项": item["item_id"],
                              "得分": item["score"], "满分": item["max_score"], "命中": item["hit"]})
    if item_rows:
        with st.expander("分项得分（系统原分）"):
            st.dataframe(pd.DataFrame(item_rows), hide_index=True, width="stretch")

    st.download_button("下载本班成绩 CSV", data=_gradebook_csv(rows),
                       file_name=f"class-{class_id}-gradebook.csv", mime="text/csv", key="classroom_csv")
    reviewable = [row for row in rows if row.get("sealed")]
    if reviewable:
        labels = {row["session_id"]: f"{row.get('display_name') or row.get('username')} · {row.get('case_public_id')} v{row.get('case_version')} · {row.get('summary_id')}"
                  for row in reviewable}
        target = st.selectbox("选择训练进行评分复核", list(labels), format_func=labels.get, key="classroom_review_target")
        if st.button("打开评分复核与裁定", key="classroom_open_review"):
            row = next(item for item in reviewable if item["session_id"] == target)
            st.session_state.score_review_owner = row["owner_id"]
            st.session_state.score_review_session = row["session_id"]
            st.session_state.teacher_task_next = "评分复核与裁定"
            st.rerun()
