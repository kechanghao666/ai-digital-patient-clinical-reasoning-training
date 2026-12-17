# 课题 1 复验清单

固定安装版 637b5ca：[工程 CI](https://github.com/kechanghao666/ai-digital-patient-clinical-reasoning-training/actions/runs/50134948419) · [师生操作、问答原文与三批真实平台记录](https://gitcode.com/kechanghao/AgentsHub/blob/46c7fb7c00b8812da2f916fbbcd637b978b4d6ff/docs/evidence/clinical-closure/README.md)。复测材料在 46c7fb7，五例浏览器检查 152 项通过。现场验收仍需在目标环境核对。

[固定源码 637b5ca](https://gitcode.com/kechanghao/AgentsHub/tree/637b5ca26234c0864bbfa922f9dddc49925a6afd) · [导入步骤](IMPORT.md) · [历史演示记录](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/evidence/2026-12-16-delivery/README.md) · [现场方案](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/acceptance-plan.md)

## 在工程根目录复核

| 操作 | 判定依据 |
|---|---|
| `python scripts/verify_delivery_package.py` | 两份角色结构校验通过。目标租户另行验证实际调用和知识库。 |
| `python scripts/run_engineering_samples.py` | 查看正常、异常及边界样本的完成数和原库不变标记。 |
| `python web/e2e/demo.py` | 使用 Chrome 或 Edge 及隔离模拟器，检查师生流程、断网草稿、窄屏复盘及裁定读回。 |
| `python web/e2e/demo.py --practice-pair` | 检查合成配对病例、两次封存、可比项与异议处理。 |
| `python scripts/verify_product_followup.py` | 复算历史批次，保留失败和分母，不调用真实模型。 |

## 本轮复核

- 全量 1588 项通过，正常、异常及边界工程样本 12/12，五例均完成师生回读。独立副本重新安装及构建，同机新目录恢复后验证分数和反馈一致。
- 真实 Nexent 隔离账号五例各三轮，首批 14/15（问诊 504），后两批各 15/15，无重试。三组浏览器 59/60 在 5 秒内，最长 5267 毫秒。后续新增问法出现漏答，最后一次修订后同题 19 次平台选取、1 次本地澄清，最长 4378 毫秒。不同批次和版本见[逐轮记录](https://gitcode.com/kechanghao/AgentsHub/blob/46c7fb7c00b8812da2f916fbbcd637b978b4d6ff/docs/evidence/clinical-closure/README.md)。
- 另检出证据提交 46c7fb7，执行 `python docs/evidence/clinical-closure/recheck.py`。此脚本离线复算，不连接服务。

## 历史证据与验收边界

| 项目 | 已记录结果 | 需要核验 |
|---|---|---|
| 五个专科 | [真实平台五例](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/evidence/2026-12-16-nexent-followup/README.md)完成问诊至反馈 | 干净环境一次部署，现场随机至少 3 条用例、专项随机 1 例 |
| 20 轮问答 | [两组首测](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/evidence/2026-12-15-submission/README.md)各 18/20，修正后同题各 20/20 | 评审对照设定，至少 19/20 一致 |
| 评分 | [合成师生演练](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/evidence/2026-12-16-score-simulation/README.md)为 11/15 和 14/15 | 至少 3 名学生与教师独立分项对照 ≥85%；演练适用性待确认 |
| 错误决策 | [五例三类错误](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/evidence/2026-12-15-default-decisions/README.md)触发及定位 15/15，正常误触发 0/15 | 核对事件、病情变化与反馈引用 |
| 重复运行与时延 | [五批问诊](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/evidence/2026-12-16-close/README.md)首次正确且满足时限 95/120，末两批 48/48；[反馈](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/evidence/product-followup/README.md)末两批各 15/15 | 同输入独立运行三次方向一致；首字 ≤5 秒、完整 ≤60 秒。保留整批超时记录 |
| 可选语音 | [转写及校对](https://gitcode.com/kechanghao/AgentsHub/blob/637b5ca26234c0864bbfa922f9dddc49925a6afd/docs/voice.md) | 对照原话校正用药、数字、单位和否定词 |

[工程报告](https://gitcode.com/kechanghao/AgentsHub/blob/46c7fb7c00b8812da2f916fbbcd637b978b4d6ff/docs/test-report.md)按提交和批次记录。仓库 CI 需核对对应安装版本的构建、测试和依赖审计。主仓合入后，在原 PR 或活动帖附合入链接申请验收。

[课题 1 原始要求](https://gitcode.com/ModelEngine/AgentsHub/blob/main/需求包详情与交付要求.md#topic-01) · [活动公告](https://gitcode.com/org/ModelEngine/discussions/26)
