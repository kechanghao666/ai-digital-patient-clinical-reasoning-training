"""Publish only aggregate counts and public case identifiers from an O9 run."""
import argparse
import json
import re
from pathlib import Path


def export(report):
    rows = []
    for case in report["cases"]:
        if not re.fullmatch(r"CASE-[0-9]{3}", case["public_id"]):
            raise ValueError("Invalid public case ID")
        row = {k: case[k] for k in ("public_id", "case_version_plan", "completed_runs", "failed_runs")}
        row["consistent"] = case["status"] == "consistent"
        rows.append(row)
    totals = {
        "cases": len(rows),
        "cases_consistent": sum(r["consistent"] for r in rows),
        "runs_required": sum(c["runs_required"] for c in report["cases"]),
        "runs_completed": sum(r["completed_runs"] for r in rows),
        "runs_failed": sum(r["failed_runs"] for r in rows),
        "retries": sum(len(c["retries"]) for c in report["cases"]),
    }
    if any(report["totals"][k] != v for k, v in totals.items()):
        raise ValueError("O9 totals disagree with case rows")
    passed = bool(rows) and totals["cases_consistent"] == len(rows) and not (
        report["version_conflicts"] or report["duplicate_runs"])
    formal = report["formal_o9_pass"]
    if not isinstance(formal, bool) or report["pass"] is not passed or (
        formal and (not passed or report["formal_errors"] or len(rows) != 5
                    or len({r["public_id"] for r in rows}) != 5
                    or any(r["completed_runs"] != 3 for r in rows))):
        raise ValueError("O9 verdict disagrees with case rows")
    return dict(kind="o9-three-independent-runs-summary", formal_o9_pass=report["formal_o9_pass"],
                totals=totals, cases=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error("Keep the original report")
    public = export(json.loads(args.source.read_text(encoding="utf-8-sig")))
    args.output.write_text(json.dumps(public, indent=2) + "\n", encoding="utf-8")
