"""Generate the teacher-facing report matrix without starting an API or touching session data."""
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.case_store import CaseStore
from app.exam_catalog import (AFTER_DECLINE, AFTER_RESCUE, CATALOG, RELATED,
                              adjuncts, case_exam_for, practice_report)
from app.models import ExamState, OrderInstance
from app.student_views import _order_classification, report_rows


def index(store):
    totals = Counter()
    lines = ["# 教师用：模拟报告逐例索引", "",
             "按当前内置版本生成。辅助项目不代替主项；不同分支的数值是合成观察。"
             "核心五例的原有演进规则不列入新增专科复查数。", "",
             "|病例与版本|专科|病例检查|可选或关联项目|正常 / 异常 / 待判断|含区间|",
             "|---|---|---|---|---|---|"]
    course = ["", "## 急性场景复查", "",
              "|病例|项目|初次|恶化后|补救后|", "|---|---|---|---|---|"]
    for info in sorted(store.list_public(), key=lambda i: i["public_id"]):
        case = store.get_by_public_id(info["public_id"])
        stats = Counter()
        for entry in CATALOG:
            exam = case_exam_for(case, entry)
            value = exam.result if exam else practice_report(case, entry)
            order = OrderInstance(exam_id=exam.exam_id if exam else entry.catalog_id, state=ExamState.READY,
                                  result=value, ordered_sim_time=0, sample_sim_time=0, return_sim_time=0)
            verdict = _order_classification(case, order, instant=True)
            rows = report_rows(case, order)
            if verdict not in {"normal", "abnormal", "undeterminable"} or not rows:
                raise ValueError((case.public_id, entry.name, verdict))
            stats[verdict] += 1
            stats["不适用"] += value.startswith("不适用")
            stats["含区间"] += any(r.get("reference") for r in rows)
            stats["高低标记"] += any(r.get("flag") in {"高", "低"} for r in rows)
            stats["影像所见"] += any(r["label"] == "影像所见" for r in rows)
            if entry.name in AFTER_DECLINE.get(case.case_id, {}):
                later = AFTER_DECLINE[case.case_id][entry.name]
                rescued = AFTER_RESCUE[case.case_id][entry.name]
                course.append(f"|{case.public_id}|{entry.name}|{value}|{later}|{rescued}|")
        totals.update(stats)
        targets = [e.standard_name for e in case.exams if e.configured]
        optional = sorted((set(case.acceptable_exams) | adjuncts(case)) - set(targets))
        counts = " / ".join(str(stats[k]) for k in ("normal", "abnormal", "undeterminable"))
        lines.append(f"|{case.public_id} v{case.version}|{case.specialty}|{'、'.join(targets)}|"
                     f"{'、'.join(optional) or '—'}|{counts}|{stats['含区间']}|")
    lines.insert(3, f"关联结果配置 {len(RELATED)} 例。参考范围内 {totals['normal']}，异常 {totals['abnormal']}，"
                    f"需判断 {totals['undeterminable']}（含不适用 {totals['不适用']}）。"
                    f"含区间 {totals['含区间']}，含高低标记 {totals['高低标记']}，含影像所见 {totals['影像所见']}。")
    return "\n".join(lines + course) + "\n"


if __name__ == "__main__":
    print(index(CaseStore(ROOT / "cases", extended=True)), end="")
