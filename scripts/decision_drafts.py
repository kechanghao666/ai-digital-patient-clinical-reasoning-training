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


def add_treatment_exercise(raw, primary):
    """Isolated simulation only. The facilitator sets the exception in the scenario brief."""
    raw['title'] += '（合成处置及补救）'
    raw['sources'].append('合成教学分支：仅演练操作顺序，不推断具体治疗效果或真实禁忌。例外须由带教者事先设定。')
    raw['treatments'].extend([
        dict(treatment_id='sim_wrong', name='仅作对症处理并终止必要评估（演练）', trigger='sim_wrong_done'),
        dict(treatment_id='sim_alternative', name='执行演练事先指定的例外替代路径', trigger='sim_alternative_done')])
    # Use a unique trigger even if a source case shared the default across multiple actions.
    for treatment in raw['treatments']:
        if treatment['treatment_id'] == primary:
            original_trigger = treatment['trigger']
            treatment['trigger'] = 'sim_primary_done'
    for rule in raw['rules']:
        rule['exclusions'] = ['sim_primary_done' if x == original_trigger else x for x in rule['exclusions']]
    for label, before, trigger, after, message in (
        ('wrong', 'initial', 'sim_wrong_done', 'deteriorating', '模拟处置错误：对症处理后终止必要评估。'),
        ('alternative', 'initial', 'sim_alternative_done', 'stabilized', '演练指定的例外路径已执行。'),
        ('corrected', 'deteriorating', 'sim_primary_done', 'stabilized', '演练中已补做主要处置，模拟状态稳定；保留此前错误。'),
        ('alternative_rescue', 'deteriorating', 'sim_alternative_done', 'stabilized', '演练中已执行例外补救，保留此前错误。'),
    ):
        raw['rules'].append(dict(rule_id='sim_path_' + label, from_state=before, anchor_event=trigger,
                            delay_minutes=0, effect=dict(to_state=after, message=message)))


def prepare(data_dir: Path, treatment_exercise=False):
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
        if treatment_exercise:
            add_treatment_exercise(raw, delay.delay_exclusion_treatments[0])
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
    parser.add_argument('--treatment-exercise', action='store_true', help='仅生成隔离的合成处置演练版本')
    args = parser.parse_args()
    for draft in prepare(args.data_dir, args.treatment_exercise):
        print(draft.public_id, draft.version, draft.review_status.value)
