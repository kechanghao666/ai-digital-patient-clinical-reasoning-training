import json
import importlib
import os
import re
from pathlib import Path

from scripts.run_dialogue_session_eval import answer_matches_atoms
import scripts.run_dialogue_session_eval as evaluator
from app.case_store import CaseStore
from app.patient_answers import fact_fragments


ROOT = Path(__file__).parents[1]


def test_compound_questions_only_disclose_requested_details(tmp_path):
    result = evaluator.main_run(ROOT / "evaluation/dialogue_compound_20261216.json",
                                tmp_path / "compound", regression=True)
    assert not [row for row in result["rows"] if not (
        row["exact"] and row["consistent"] and row["saved_and_replayed"] and not row["leaked_terms"]
    )]


def test_predeclared_sessions_have_fixed_versions_and_valid_atom_shape():
    spec = json.loads((ROOT / "evaluation/dialogue_reserved_20261214.json").read_text(encoding="utf8"))
    assert spec["kind"] == "exposed-synthetic-engineering-regression-not-expert"
    assert len(spec["sessions"]) == 5
    assert sum(len(session["turns"]) for session in spec["sessions"]) == 20
    cases = {"CASE-001": "STEMI-001", "CASE-002": "APPY-001", "CASE-003": "STROKE-001",
             "CASE-004": "CAP-001", "CASE-005": "DKA-001"}
    store = CaseStore(ROOT / "cases")
    for session in spec["sessions"]:
        case = store.get(cases[session["case"]], session["version"])
        valid = {atom.atom_id for fact in case.facts for atom in fact_fragments(fact)}
        assert all(re.fullmatch(r"f_[a-z0-9_]+#a[1-9][0-9]*", atom) and atom in valid
                   for _, atoms in session["turns"] for atom in atoms)


def test_fact_free_unknown_answer_is_valid_without_fabricated_atom():
    assert answer_matches_atoms([], "这个我没太注意，说不好。", {})
    assert answer_matches_atoms(["f_gi#a1"], "恶心呕吐。", {"f_gi#a1": "恶心呕吐"})
    assert not answer_matches_atoms(["f_gi#a1"], "恶心呕吐。", {"f_gi#a1": "肚子隐隐作痛"})


def test_importing_evaluator_does_not_change_runtime_environment():
    keys = ("APP_DATA_DIR", "INTEGRATION_DB_PATH", "NEXENT_MODE", "APP_ENV", "APP_AUTH_MODE")
    before = {key: os.environ.get(key) for key in keys}
    from scripts import run_dialogue_eval
    importlib.reload(run_dialogue_eval)
    importlib.reload(evaluator)
    assert {key: os.environ.get(key) for key in keys} == before
