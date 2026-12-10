# 五病例 × 五环节教学依据核查（2026-11-30）

本页是工程核查，不是医学审核。数据来自 `knowledge/teaching_basis/manifest.json` 与正文文件，按五个冻结病例版本逐环节计算；审核状态全部为 `draft_unreviewed`。

## 覆盖分布

| 类别 | 环节数 |
| --- | ---: |
| 有专科临床依据 | **5/25**（仅 STEMI-001 v3 的五个环节） |
| 仅通用教学材料、无专科依据 | **20/25**（APPY-001 v2、STROKE-001 v2、CAP-001 v2、DKA-001 v2 各五环节） |
| 专科依据缺失 | **20/25** |
| 通用反馈规范覆盖 | 25/25（只作为反馈撰写规范，不填补专科依据） |

详细 25 行、每行依据 ID、标题、原文文件、适用版本、来源、修订和审核状态见 [`audit.json`](audit.json)。审核入口：教师工作台 → 病例编写与发布 → 选择病例版本 → 展开“25 项教学依据明细（按环节）”；接口为 `GET /api/teacher/cases/{case_id}/versions/{version}/teaching-basis`，响应新增 `entries` 字段。

## 关联问题（沿用原编号，不新增分类）

- 错误决策未定 15 个槽位：见 `audit.json` 的 `linked_issues.unresolved_error_slots`，对应原审计 `docs/evidence/2026-11-29-error-decision-audit/audit.json`。
- CAP 4 个评分差异：见 `linked_issues.cap_4_scoring_differences`，报告行号沿用 `evaluation/reports/o3_compound_post_c5c50ce.json` 的 `index`（35、36、39、40）。
- 10 个教学歧义：见 `linked_issues.teaching_ambiguities_10`，沿用同一报告的 `for_teaching_review` 行号。
- 正式专业审核材料仍见 `docs/clinical-review-and-evaluation.md`；本页不改变原有分类、分母或判定。

## 版本核对

每个依据条目的 `applies_to_versions` 已按病例版本过滤；教师页面选择不同版本时只显示适用当前版本的条目。对 STEMI-001 v1/v2/v3 均显示 1–3 的适用版本；其他病例没有专科条目，页面显示“缺少专科依据”而不是借用 STEMI 材料。