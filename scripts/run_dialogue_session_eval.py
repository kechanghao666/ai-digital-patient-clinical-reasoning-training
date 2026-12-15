"""Run predeclared multi-turn simulator sessions in a temporary isolated database."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = 3

HEADERS = {"X-Owner-Id": "demo-dialogue-session-eval"}


def answer_matches_atoms(actual: list[str], answer: str, atoms: dict[str, str]) -> bool:
    return bool(answer.strip()) and all(atoms.get(key, "") and atoms[key] in answer for key in actual)


def main_run(spec_path: Path, out: Path, *, regression: bool = False) -> dict:
    if __name__ != "__main__":
        # Keep the temporary database and simulator settings in a fresh process.
        import subprocess
        subprocess.run([sys.executable, "-X", "utf8", __file__, str(out), "--set", str(spec_path),
                        *(["--regression"] if regression else [])],
                       check=True, stdout=subprocess.DEVNULL)
        return json.loads((out / "results.json").read_text(encoding="utf8"))
    spec = json.loads(spec_path.read_text(encoding="utf8"))
    if spec.get("kind") not in ("reserved-synthetic-engineering-not-expert",
                                  "exposed-synthetic-engineering-regression-not-expert"):
        raise ValueError("unexpected evaluation set kind")
    data_dir = tempfile.TemporaryDirectory(prefix="dialogue-session-eval-")
    os.environ.update(APP_DATA_DIR=data_dir.name, INTEGRATION_DB_PATH=str(Path(data_dir.name) / "integration.db"),
                      NEXENT_MODE="simulator", APP_ENV="development", APP_AUTH_MODE="demo")
    sys.path.insert(0, str(ROOT / "backend"))
    from fastapi.testclient import TestClient
    from app import main
    from app.adapters import diagnosis_leak_terms
    from app.department_config import save_department_config
    from app.patient_answers import fact_fragments

    save_department_config(Path(data_dir.name) / "department-catalog.json", {"03", "04"},
                           {"03.01", "03.02", "03.03", "03.04", "03.05", "03.07", "04.01"},
                           "synthetic-dialogue-session-eval")
    client = TestClient(main.app)
    rows = []
    for session in spec["sessions"]:
        trials = []
        for attempt in range(RUNS):
            start = client.post(f"/api/sessions?case_id={session['case']}", headers=HEADERS)
            if start.status_code != 200:
                raise RuntimeError(f"session start failed: {start.status_code} {start.text}")
            sid = start.json()["session_id"]
            turns = []
            version = None
            for index, (question, expected) in enumerate(session["turns"], 1):
                request = {"request_id": f"reserved-{session['case']}-{attempt}-{index}", "question": question}
                begin = time.perf_counter()
                response = client.post(f"/api/sessions/{sid}/ask", headers=HEADERS, json=request)
                elapsed = round((time.perf_counter() - begin) * 1000, 2)
                body = response.json()
                state = main.REPOSITORY.get(sid, HEADERS["X-Owner-Id"])
                if not state or not state.events:
                    raise AssertionError(f"missing persisted event for {session['case']} turn {index}")
                event = state.events[-1].result
                replay = client.post(f"/api/sessions/{sid}/ask", headers=HEADERS, json=request)
                replay_body = replay.json()
                event_count_after_replay = len(main.REPOSITORY.get(sid, HEADERS["X-Owner-Id"]).events)
                actual = sorted(event.get("answer_atom_ids", []))
                atoms = {atom.atom_id: atom.content for fact in main.CASE_STORE.get(
                    state.case_id, state.case_version).facts for atom in fact_fragments(fact)}
                leak_terms = [term for term in diagnosis_leak_terms(main.CASE_STORE.get(
                    state.case_id, state.case_version)) if term and term.lower() in body.get("answer", "").lower()]
                turn = {"index": index, "question": question, "expected": sorted(expected), "actual": actual,
                        "answer": body.get("answer", ""), "http": response.status_code,
                        "event_count": len(state.events), "replay": bool(replay_body.get("timing", {}).get("replayed")),
                        "replay_equal": replay_body.get("answer") == body.get("answer"),
                        "answer_matches_atoms": answer_matches_atoms(actual, body.get("answer", ""), atoms),
                        "leaked_terms": leak_terms, "exact": actual == sorted(expected), "ms": elapsed}
                if version is None:
                    version = state.case_version
                turn["version_stable"] = state.case_version == version == session["version"]
                turn.update(event_count=len(state.events), event_count_after_replay=event_count_after_replay,
                            replay=bool(replay_body.get("timing", {}).get("replayed")),
                            replay_equal=replay_body.get("answer") == body.get("answer"))
                turns.append(turn)
            trials.append(turns)
        for index, (question, expected) in enumerate(session["turns"]):
            observations = [trial[index] for trial in trials]
            first = observations[0]
            rows.append({"case": session["case"], "version": session["version"], "turn": index + 1,
                         "question": question, "expected": sorted(expected), "actual": first["actual"],
                         "answer": first["answer"], "exact": first["exact"],
                         "consistent": all(row["actual"] == first["actual"] and row["answer"] == first["answer"]
                                            for row in observations),
                         "saved_and_replayed": all(row["http"] == 200 and row["event_count"] == index + 1 and
                                                   row["event_count_after_replay"] == index + 1 and
                                                   row["replay"] and row["replay_equal"] and
                                                   row["answer_matches_atoms"] and row["version_stable"]
                                                   for row in observations),
                         "leaked_terms": sorted({term for row in observations for term in row["leaked_terms"]}),
                         "latency_ms": [row["ms"] for row in observations]})
    out.mkdir(parents=True, exist_ok=False)
    summary = {"sessions": len(spec["sessions"]), "turns": len(rows), "runs_per_session": RUNS,
               "exact_turns": sum(row["exact"] for row in rows),
               "consistent_turns": sum(row["consistent"] for row in rows),
               "saved_and_replayed_turns": sum(row["saved_and_replayed"] for row in rows),
               "leak_rows": sum(bool(row["leaked_terms"]) for row in rows),
               "adapter": "local simulator", "expert_review": False,
               "independent_holdout": not regression and spec["kind"] == "reserved-synthetic-engineering-not-expert",
               "set_kind": spec["kind"], "rows": rows}
    (out / "results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf8")
    lines = ["# 连续问诊工程评测", "", "本地 simulator；非模型实测、非医学专家评测。每个连续会话从空训练开始，重复三轮。", "",
             f"- 会话：{summary['sessions']}；问句：{summary['turns']}；每会话重复：{RUNS}",
             f"- 原子集合完全匹配：{summary['exact_turns']}/{summary['turns']}",
             f"- 三轮回答及原子一致：{summary['consistent_turns']}/{summary['turns']}",
             f"- 保存、事件顺序、重放及版本核对通过：{summary['saved_and_replayed_turns']}/{summary['turns']}",
             f"- 泄露行：{summary['leak_rows']}", "", "|病例|轮次|问句|预期原子|实际原子|精确|重放/保存|三轮一致|", "|---|---:|---|---|---|---|---|---|"]
    lines.extend(f"|{row['case']} v{row['version']}|{row['turn']}|{row['question']}|"
                 f"{', '.join(row['expected']) or '空'}|{', '.join(row['actual']) or '空'}|"
                 f"{row['exact']}|{row['saved_and_replayed']}|{row['consistent']}|" for row in rows)
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--set", type=Path, default=ROOT / "evaluation/dialogue_reserved_20261214.json")
    parser.add_argument("--regression", action="store_true", help="Mark a rerun of exposed questions as regression")
    args = parser.parse_args()
    print(json.dumps(main_run(args.set.resolve(), args.output.resolve(), regression=args.regression), ensure_ascii=False, indent=2))
