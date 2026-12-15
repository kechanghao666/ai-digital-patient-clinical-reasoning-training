# 可选的评分对照工具

课题要求至少 3 名学生的系统分项评分与教师人工评分对照，一致率 ≥85%。已有记录可以直接用于对照，无需转填本目录的 CSV。以下格式和参数只适用于本项目的统计脚本。

## 用两份 CSV 计算示例结果

[教师表](teacher-blind.csv)和[系统表](system-blind.csv)分别记录同一次训练的五环节分数。前四列标识同一匿名学生、训练、病例版本和环节，顺序可不同。填写副本时保留原始成绩，含个人信息的材料仅在受限位置处理。

```powershell
python scripts/compare_stage_scores.py local-only/teacher.csv local-only/system.csv local-only/compare.csv --tolerance 0
```

示例按分项等权、零容差统计相同分数的比例。官方未指定该计算公式。评审采用其他口径时按其口径计算。问答抽检和错误演进可直接使用原始轨迹。目录中其他样表、清单和工具仅用于复现过往工程演练。
