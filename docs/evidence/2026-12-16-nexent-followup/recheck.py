"""Recompute the synthetic CASE-004 probe from saved first answers and MCP selections."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
COUGH = "f_cough#a1"
CHEST = "f_cough#a2"
HEAD = "f_ros#a1.2"
expected = [
    [("咳嗽咳痰吗？", [COUGH]), ("咳嗽有痰吗？", [COUGH])],
    [("咳嗽有痰吗？", [COUGH]), ("有没有胸痛？", [CHEST])],
    [("咳嗽咳痰吗？有没有胸痛？", [COUGH, CHEST])],
    [("咳嗽、头痛吗？", [COUGH, HEAD])],
]
phrases = {COUGH: "咳黄绿色的痰", CHEST: "咳得厉害时右侧胸口痛", HEAD: "没有头痛"}
if not __debug__:
    raise SystemExit("Run without -O")
for name, rounds, misses in (("before", 1, [3, 6]), ("after", 3, [])):
    data = json.loads((HERE / f"{name}.json").read_text("utf8"))
    assert (data["case"], data["version"]) == ("CASE-004", 2)
    assert len(data["runs"]) == rounds * len(expected)
    failed, times = [], []
    for run, questions in zip(data["runs"], expected * rounds):
        assert len(questions) == len(run["turns"])
        obtained = set()
        for number, (row, (question, atoms)) in enumerate(zip(run["turns"], questions), 1):
            assert row["question"] == question and row["seq"] == number
            assert row["matching"] and row["idempotent"] and row["trusted_completion"]
            assert row["platform_trace"] and row["tools"] == 1
            assert set(row["submitted_ids"]) <= set(row["authorized_ids"])
            assert all(a.split("#")[0] in row["submitted_ids"] for a in row["atom_ids"])
            times.append(row["elapsed_ms"])
            obtained.update(row["atom_ids"])
            if row["atom_ids"] != atoms or row["answer"] != "，".join(phrases[a] for a in atoms) + "。":
                failed.append(len(times))
        assert run["max_score"] == 1 and run["score"] == int({COUGH, CHEST} <= obtained)
    assert failed == misses
    print(name, len(times) - len(failed), "/", len(times), "misses", failed, "max API ms", max(times))

five = [json.loads(line) for line in (HERE / "five.jsonl").read_text("utf8").splitlines()]
assert [r["public_id"] for r in five] == [f"CASE-{i:03}" for i in range(1, 6)]
assert all(r["status"] == "complete" and r["feedback"] == "nexent" and not r["failure"] for r in five)
assert [r["score"] for r in five] == [14, 17, 17, 14.5, 17]
assert {i["item_id"]: i["max_score"] - i["score"] for i in five[3]["deductions"]} == {
    "f_cough": 1, "acute_bronchitis": 0.5,
}
print("five Nexent workflows complete")
