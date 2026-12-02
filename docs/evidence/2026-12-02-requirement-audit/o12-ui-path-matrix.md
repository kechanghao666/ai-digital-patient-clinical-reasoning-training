# O12 前端路径与验收矩阵

这是基于 `web/src/App.tsx` 的实际 Hash 路由与导航条件整理的实现地图，便于现场逐项复核；它不是“所有页面都已完整验收”的声明。页面在 `#/` 下使用 hash 路径。未登录时显示登录页；有 `must_change_password` 的本地账号先被强制导向改密页。未知/未授权顶层路径会按角色/模式回到首页；未知的 `#/teacher/:sub` 子路径目前回退到教师 Dashboard。

| 角色 | 认证模式 | 路径 | 功能 / 实际导航 | 当前证据与尚未覆盖 |
| --- | --- | --- | --- | --- |
| 未登录 | local/demo | `#/` 或任意路径 | 登录页；成功后按角色与模式回到首页 | 登录流程见[浏览器演练](../2026-11-25-clean-copy-deployment.json)；真实学校身份源未接入 |
| 首次登录本地用户 | local | 强制改密页（由 `must_change_password` 状态控制，不是独立 hash 路径） | 设置初始密码后再进入业务页面 | 页面/接口由 `web/src/pages/Account.tsx` 与 auth API 实现；完整账户策略和真实用户测试未完成 |
| 学生 | local | `#/tasks` | 教师布置的我的任务；本地学生首页 | 使用手册描述完整教学流程；工程浏览器链为合成学生 |
| 可训练学生/教师 | local/demo（演示教师除外） | `#/library` | 病例库与可用训练入口 | 本地病例与演示案例均为合成；平台/医学发布状态不由路径测试证明 |
| 可训练学生/教师 | local/demo（演示教师除外） | `#/trainings` | 训练记录 | 合成流程有封存/复盘证据；全部空态、跨用户拒绝和错误恢复未逐入口现场签验 |
| 可训练学生/教师 | local/demo（演示教师除外） | `#/training/:sessionId` | 单次训练工作台；`sessionId` 为训练标识 | [13步合成师生流程](../2026-11-25-clean-copy-deployment.json)及[12组API样本](../2026-12-02-engineering-samples-12-final/summary.json)；不是 Nexent 真人课堂 |
| 本地用户（学生/教师） | local | `#/account` | 账号设置/改密；强制改密期间先显示强制改密页 | 有页面与 API；本轮未对全部凭证失效/错误态做独立人工签验 |
| 教师 | local | `#/teacher/classes`、`#/teacher/classes/:classId` | 班级、名册和任务管理；local 模式导航可见 | `web/src/pages/teacher/Classes.tsx`、roster 测试；跨校策略/真实教师流程待校方确认 |
| 教师 | local/demo | `#/teacher/dashboard`（可带 `?class_id=`） | 学情看板；首页分别是 local 的班级页、demo 的看板 | UI 与导出已有工程回归；可见范围受账号班级授权控制；真人课堂未测 |
| 教师 | local/demo | `#/teacher/cases` | 病例草稿与管理 | 结构与生命周期测试存在；病例仍为 draft，真实医学审核与发布未完成 |
| 教师 | local/demo | `#/teacher/scores`（可带筛选 query） | 评分复核 | `ScoreReview.tsx` 与相关测试；真实专家分项对照缺失 |
| 教师 | local/demo | `#/teacher/feedback`（可带筛选 query） | 反馈复核 | `FeedbackReview.tsx` 与相关测试；临床建议准确性及完整真人流程未完成 |
| 演示教师 | demo | 训练路径不提供；教师管理路径仍可用 | `canTrain` 为 false；导航不出现训练组，不出现班级管理 | 路由守卫在 `web/src/App.tsx`；角色/路径矩阵全组合仍需现场 E2E |

## 统一的验收边界

- 页面路由实现不等于每个按钮、空态、拒绝态、错误态、窄屏、键盘和读屏路径均已验证。
- `2026-12-02-continuation-validation/browser-probe.json` 的 5/5 是隔离合成探针；13/13 是一条预设合成师生流程，不是本矩阵每一行的独立验收。
- 当前有桌面键盘和缩放历史证据；手机真机、软键盘、完整无障碍审计、真实学生/教师操作仍未完成。
- 验收路径时同时记录角色、认证模式、入口 URL、候选 SHA、浏览器、步骤、失败/恢复及证据路径；不得仅靠侧边栏显示推断 API 授权正确。

**复核源：** `web/src/App.tsx`、`web/src/pages/`、`web/e2e/`、[使用手册](../../user-guide.md)、[工作区截图索引](../../ui-workspace.md)。
