"""Recount the recorded cases and first attempts, without live credentials."""
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent


def lines(name):
    return [json.loads(row) for row in (HERE / name).read_text("utf8").splitlines()]


def read(name):
    return json.loads((HERE / name).read_text("utf8"))


if not __debug__:
    raise SystemExit("Use Python without -O")
spec = read("../../../evaluation/dialogue_compound_20261216.json")
expected = [(s["case"], s["version"], q, sorted(ids)) for s in spec["sessions"] for q, ids in s["turns"]]
for name, n in (("first", 2), ("after", 12)):
    records = read(name + ".json")["rows"]
    assert [(r["case"], r["version"], r["question"], r["expected"]) for r in records] == expected
    assert sum(r["actual"] == r["expected"] for r in records) == n
    assert all(r["consistent"] and r["saved_and_replayed"] and not r["leaked_terms"] for r in records)
    print(name, n, "/", len(records))

for name in ("live", "solo-live"):
    batch = lines(name + ".jsonl")
    for row, ref in zip(batch, records, strict=True):
        assert all(row[k] == ref[k] for k in ("case", "version", "question", "answer"))
        assert row["http"] == 200 and row["saved"] and row["replay"]
    print(name, len(batch), max(r["api_ms"] for r in batch))

plan = read("../../../evaluation/o10_latency_plan_20261209.json")["batches"]["release-24"]
focus = read("../../../evaluation/focused_latency_20261215.json")
for name, n in (("latency", 23), ("latency2", 24), ("release24", 0),
                ("timing", 24), ("confirm", 24)):
    rows = lines(name + ".jsonl")
    assert len(rows) == 24
    good = []
    for i, (row, ref) in enumerate(zip(rows, plan["questions"] * plan["repetitions"], strict=True)):
        assert row["repeat"] == i // len(plan["questions"]) + 1
        assert all(row[k] == ref[k] for k in ("case", "question"))
        answer = focus["expected"] if all(ref[k] == focus[k] for k in ("case", "question")) else ref["expected"]
        if row["http"] != 200:
            assert name == "latency" and row["http"] == 502
            continue
        assert row["visible"] == answer and row["saved"] and row["correct"]
        good.append(row)
    times = [r["first_ms"] for r in good]
    assert len(good) == (23 if name == "latency" else 24)
    assert sum(r["first_ms"] <= 5000 and r["verified_ms"] <= 60000
               and r.get("workspace_retry_ms") is None for r in good) == n
    print(name, n, "/ 24, median, max, verified max", median(times), max(times), max(r["verified_ms"] for r in good))

traces = read("platform-times.json")
assert all(t["question"] == r["question"] and t["total_ms"] <= r["adapter_ms"] + 1
           for t, r in zip(traces, lines("release24.jsonl"), strict=True))
print("turns with rollback", sum(t["attempt_summary"]["rollback"] > 0 for t in traces))
five = read("five.json")
assert sorted(r["public_id"] for r in five) == [f"CASE-{i:03}" for i in range(1, 6)]
assert all(r["status"] == "complete" and r["feedback"] == "nexent" and not r["failure"] for r in five)
print("five live workflows verified")

for name, count, passed, partial in (("main", 100, 47, 52), ("holdout", 40, 21, 13)):
    rows = lines(name + ".jsonl")
    assert len(rows) == count
    assert all(r["http_ok"] and r["saved_3_runs"] and r["consistent_3_runs"] for r in rows)
    assert not any(r["outside_scope_facts"] or r["leaked_terms"] or r["hidden_disclosed"] for r in rows)
    assert sum(r["passed"] for r in rows) == passed
    assert sum(bool(r["partial_expected"]) and not r["passed"] for r in rows) == partial
    print(name, "strict", passed, "partial", partial, "no target", count - passed - partial)
