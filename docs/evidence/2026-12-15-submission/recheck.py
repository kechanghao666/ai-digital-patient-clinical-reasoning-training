"""Verify retained engineering evidence without contacting Nexent."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf8"))


def lines(name):
    return [json.loads(x) for x in (HERE / name).read_text(encoding="utf8").splitlines()]


if not __debug__:
    raise SystemExit("Use Python without -O")

for label in "AB":
    for kind, count in (("first", 18), ("regression", 20)):
        batch = read(f"{kind}-{label}.json")
        rows = batch["rows"]
        assert len(rows) == 20 and batch["independent_holdout"] == (kind == "first")
        assert sum(r["actual"] == r["expected"] for r in rows) == count
        assert all(r["consistent"] and r["saved_and_replayed"] and not r["leaked_terms"] for r in rows)
    live = lines(f"live-{label}.jsonl")
    assert len(live) == 20
    for r, ref in zip(live, rows, strict=True):
        assert all(r[k] == ref[k] for k in ("case", "version", "question", "answer"))
        assert r["http"] == 200 and r["saved"] and r["replay"]
    print(label, "first 18/20, regression and live 20/20")

for name, n in (("main", 100), ("holdout", 40)):
    rows = read(f"strict-{name}.json")["rows"]
    assert len(rows) == n and all(r["consistent_3_runs"] and r["saved_3_runs"] for r in rows)
    print(name, sum(r["passed"] for r in rows), n, "outside", sum(bool(r["outside_scope_facts"]) for r in rows))

for name in ("original", "focused", "solo"):
    rows = lines(name + ".jsonl")
    assert len(rows) == len({(r["case"], r["question"], r["repeat"]) for r in rows}) == 24
    assert all(r["http"] == 200 and r["saved"] for r in rows)
    ok = sum(r["correct"] and r["first_ms"] <= 5000 and r["verified_ms"] <= 60000 for r in rows)
    assert ok == {"original": 21, "focused": 22, "solo": 24}[name]
    print(name, ok, max(r["first_ms"] for r in rows), max(r["verified_ms"] for r in rows))

five = lines("five.jsonl")
assert sorted(r["public_id"] for r in five) == [f"CASE-{i:03}" for i in range(1, 6)]
assert all(r["status"] == "complete" and r["feedback"] == "nexent" and not r["failure"] for r in five)
browser, draw = read("browser.json"), read("draw.json")
assert browser["case"] == draw["case"] and not browser["console_errors"]
assert len(browser["steps"]) == 18 and all(s["ok"] for s in browser["steps"])
assert read("random.json")["selected_samples"] == draw["samples"]
for name, n in (("random", 3), ("samples", 12)):
    rows = read(name + ".json")["rows"]
    assert len(rows) == n and all(r["engineering_pass"] and r["complete"] for r in rows)
print("Nexent 5/5, browser 18/18, samples 12/12, draw 3/3")
