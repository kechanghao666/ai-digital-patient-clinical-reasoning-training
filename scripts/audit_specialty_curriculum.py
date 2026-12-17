"""Audit synthetic teaching content, reports and observation phases in disposable storage."""
from collections import Counter
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.case_store import CaseStore
from app.exam_catalog import CATALOG, AFTER_RESCUE, REFERENCE_REPORTS, case_exam_for, entry_for_name, practice_report
from app.immersive import COURSE
from app.models import ActionKind, ExamState, OrderInstance
from app.patient_voice import conversational_turn
from app.state_machine import StateMachine
from app.storage import SessionRepository
from app.student_views import _order_classification, report_rows


def check_samples(case):
    templates = 0
    for entry in CATALOG:
        focus = case_exam_for(case, entry)
        report = focus.result if focus else practice_report(case, entry)
        assert report, (case.public_id, entry.name)
        templates += report == REFERENCE_REPORTS.get(entry.name)
        order = OrderInstance(exam_id=focus.exam_id if focus else entry.catalog_id, ordered_sim_time=0,
                              sample_sim_time=0, return_sim_time=0, state=ExamState.READY, result=report)
        if _order_classification(case, order, instant=True) == "normal":
            assert all(row.get("flag") not in ("高", "低") for row in report_rows(case, order)), (
                case.public_id, entry.name, report)
    return templates


def check_course(case, store, repo, machine):
    state = store.new_session(case, "course-check")
    repo.create(state)

    def check(index):
        _, available, _ = conversational_turn(case, state, "现在感觉怎么样")
        assert [f.fact_id for f in available] == [f"course_{index}"], (case.public_id, index)

    def act(kind, **payload):
        machine.apply(state, f"step-{len(state.events)}", kind, payload)

    def treat(choice):
        act(ActionKind.EXECUTE_TREATMENT, treatment_id=choice, confirm_execution=True)

    check(0)
    if case.case_id in COURSE:
        name = next(iter(AFTER_RESCUE[case.case_id]))
        exam_id = entry_for_name(name).catalog_id
        act(ActionKind.ORDER_EXAM, exam_id=exam_id, instant=True)
        original = state.orders[0].result
        act(ActionKind.WAIT, minutes=30)
        check(1)
        act(ActionKind.ORDER_EXAM, exam_id=exam_id, instant=True)
        treat("consult")
        check(2)
        act(ActionKind.ORDER_EXAM, exam_id=exam_id, instant=True)
        treat("reassess")
        assert state.clinical_state.value == "stabilized", case.public_id
        saved = repo.get(state.session_id, state.owner_id)
        assert saved.orders[0].result == original and len({o.result for o in saved.orders}) == 3, case.public_id
    else:
        treat("assess")
        check(1)
        act(ActionKind.ORDER_EXAM, exam_id="ex_focus", instant=True)
        check(2)
        treat("consult")
        check(3)
        act(ActionKind.WAIT, minutes=1)
        check(4)
        # Re-open after prior evaluation. Ordering a report never counts as
        # correcting the decision, and the previous assessment must remain visible.
        state = store.new_session(case, "course-check")
        repo.create(state)
        treat("dismiss")
        check(1)
        act(ActionKind.ORDER_EXAM, exam_id="ex_focus", instant=True)
        assert state.events[-1].result.get("followup_stage") == "incomplete_result"
        check(2)
        treat("assess")
        assert state.events[-1].result.get("followup_stage") == "corrected"
        check(3)
        act(ActionKind.WAIT, minutes=1)
        check(4)
        assert repo.get(state.session_id, state.owner_id).events[0].payload["treatment_id"] == "dismiss"


def run(directory):
    store = CaseStore(ROOT / "cases", extended=True)
    repo = SessionRepository(directory / "course.db")
    machine = StateMachine(store, repo)
    for version in (5, 4, 6):
        counts = Counter()
        for row in store.list_all():
            if row["version"] != version or not row["case_id"].startswith("SP-"):
                continue
            case = store.get(row["case_id"], version)
            counts["reference_text"] += check_samples(case)
            counts["samples"] += len(CATALOG)
            check_course(case, store, repo, machine)
            counts["acute" if case.case_id in COURSE else "stable"] += 1
        assert counts["acute"] == 18 and counts["stable"] == 114
        print(version, dict(counts), flush=True)


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        run(Path(folder))
