"""Create opt-in, unreviewed teaching variants in a NEW data directory."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.case_store import CaseStore
from app.models import CaseDefinition, ReviewStatus

# The 10-minute clock is a synthetic exercise boundary, not a clinical threshold.
SCENARIOS = {"STEMI-001": 3, "APPY-001": 2, "STROKE-001": 2, "CAP-001": 2, "DKA-001": 2}


def prepare(data_dir: Path):
    store = CaseStore(ROOT / "cases")
    drafts = []
    for cid, version in SCENARIOS.items():
        case = store.get(cid, version)
        if case.review_status != ReviewStatus.DRAFT or store.get(cid).version != version:
            raise ValueError(f"Review the exercise assumptions for {cid} before generating drafts")
        delay, = case.rules
        anchor = next(e for e in case.exams if e.exam_id == delay.delay_anchor_exam)
        raw = case.model_dump()
        raw.update(version=version + 1,
                   title=case.title + "（模拟检查决策演练）")
        for name, diversion in (("diversion", "肿瘤标志物"), ("omission", None)):
            message = ("本次合成演练中先选了肿瘤标志物，" if diversion else "本次合成演练中，")
            message += f"到模拟第10分钟仍未开立{anchor.standard_name}，触发模拟恶化。"
            raw["rules"].append(dict(rule_id=f"r_{cid}_{name}", from_state="initial",
                anchor_event="missing_exam:" + anchor.exam_id, diversion_exam=diversion,
                delay_minutes=10, exclusions=delay.delay_exclusion_treatments,
                effect=dict(to_state="deteriorating", message=message)))
        drafts.append(CaseDefinition.model_validate(raw))
    data_dir.mkdir(parents=True, exist_ok=False)
    folder = data_dir / "teacher_cases"
    folder.mkdir()
    for case in drafts:
        (folder / f"{case.case_id}_v{case.version}.json").write_text(
            case.model_dump_json(indent=2), encoding="utf8")
    return drafts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_dir", type=Path)
    for draft in prepare(parser.parse_args().data_dir):
        print(draft.public_id, draft.version, draft.review_status.value)
