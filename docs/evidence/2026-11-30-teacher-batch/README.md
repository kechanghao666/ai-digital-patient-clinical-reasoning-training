# 班级批量教学与成绩核对演练（合成）

本演练全部使用临时合成账号、临时数据库和合成教师病例 `TEACH-BATCH-001`；不是正式教学或医学审核。

## 结果
- 班级A：3 名学生；甲 A 版封存 `3.0/17.0`，乙 B 版封存 `5.0/19.0`，丙未提交且原分为空。
- 手工按训练得分率复算已封存平均：`0.2198`，与看板 `average_ratio` 一致。
- 教师复核：第 1 版保存；第二页面旧修订返回 409，重新载入后形成第 2 版；同 request_id 重试仍为第 1 版；原分 `ex_us` 仍为 2.0/2.0。
- 权限：其他教师读复核详情 HTTP 404；学生读教师复核 HTTP 403。
- 班B分组：组外学生不能看到/开始分组任务；组内学生可开始。
- 导出：班A 3 条，班B 1 条；版本分别 [1, 2]、[2]；CSV 状态 200。

完整字段见 [`rehearsal.json`](rehearsal.json)。所有检查：duplicate_assignment_rejected=True、resume_A_stays_v1=True、B_new_session_v2=True、C_unsealed_no_zero=True、A_ex_us_2_B_ex_us_4=True、manual_average_per_ratio=True、gradebook_versions=True、review_revision_two=True、stale_review_conflict=True、exact_retry_same_revision=True、group_outsider_blocked=True、cross_class_export_isolated=True、csv_has_versions=True。

## 结论
- 同一任务下甲/乙保留各自封存时的病例版本与原始分项；丙未封存不计零分。
- 教师复核是独立修订历史，不覆盖封存原分；旧页面修订会收到冲突而不是静默覆盖。
- 分组任务与外班/组外权限由服务端拒绝；班级导出按班级范围隔离。
- 正式成绩采用原分还是复核值仍由学校确定，本页不代选。
