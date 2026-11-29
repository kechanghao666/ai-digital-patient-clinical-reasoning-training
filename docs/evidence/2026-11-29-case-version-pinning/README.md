# 病例改版到 A/B 版本续训演练（合成）

本演练使用临时合成教师病例 `TEACH-VER-001`，不是正式病例或真实学生。

## 版本绑定结论

- 布置任务只保存公开病例号；学生首次开始训练时，按当时最新已发布版本创建并保存 `case_version`。已打开会话续训时直接返回同一 `session_id`，不重新解析版本。
- 学生甲在 A 版（v1，腹部超声 2 分）开始并留下未封存会话；B 版（v2，超声 4 分）发布后，甲继续得到 **v1**；学生乙从正常入口新开得到 **v2**。
- 甲封存评分仍是 A 版 `ex_us=2/2`，乙为 B 版 `ex_us=4/4`；教师成绩册、会话详情、训练回放和导出均显示各自 `case_version`。
- 教师对甲的复核 revision 独立保存；`original_score.ex_us=2` 未被复核值覆盖。

## 实测数字

- 甲训练 `1` 版，封存 4.0/17.0，`ex_us` 2.0/2.0
- 乙训练 `2` 版，封存 5.0/19.0，`ex_us` 4.0/4.0
- 教师复核：原分 `ex_us` 2.0/2.0，复核值 1.0/2.0，revision 1
- 导出 `case_versions`：[1, 2]

完整字段见 [`rehearsal.json`](rehearsal.json)。已有 API 级版本固定测试：`tests/test_teacher_cases.py::test_editing_after_publication_creates_a_new_version_and_pins_sessions`。
