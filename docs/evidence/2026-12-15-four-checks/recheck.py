from pathlib import Path
import json
import hashlib

D = Path(__file__).resolve().parent
ROOT = D.parents[2]


def read(file):
    return json.loads((D / file).read_text(encoding="utf-8"))


def lines(file):
    return [json.loads(line) for line in (D / file).read_text(encoding="utf-8").splitlines()]


def check():
    questions = read("questions.json")
    marks = read("judgments.json")
    assert len(marks) == len(questions) == 20
    for filename, column in [("live.jsonl", "first"), ("clean-live.jsonl", "repeat")]:
        rows = lines(filename)
        assert len(rows) == len({r["event"] for r in rows}) == 20
        for n, (q, r, m) in enumerate(zip(questions, rows, marks), 1):
            assert n == r["n"] == m["n"] and r["question"] == q["question"]
            assert r["saved"] and r["status"] == 200 and m[column]["answer"] == r["answer"]
            assert m[column]["pass"] in (True, False)
        print(filename, sum(m[column]["pass"] for m in marks), "/20")

    stages = read("ai-grades.json")["stages"]
    seen = set()
    for prefix, file in [("", "ai-grades.json"), ("B", "predeclared-B.json")]:
        expected = read(file)["scores"]
        assert len(expected) == 3
        hits = 0
        for i, scores in enumerate(expected, 1):
            suffix = f"{prefix}{i}.json"
            trace, score = read("trace-" + suffix), read("score-" + suffix)
            assert trace["session"] == score["session_id"] not in seen
            seen.add(trace["session"])
            assert trace["seal"] == score["seal_seq"] and score["status"] == "complete"
            ids = {e["event_id"] for e in trace["events"] if e["seq"] <= trace["seal"]}
            assert all(set(item["evidence_event_ids"]) <= ids for item in score["items"])
            actual = [sum(item["score"] for item in score["items"] if item["stage"] == s) for s in stages]
            assert sum(actual) == score["total_score"] and len(scores) == len(stages) == 5
            hits += sum(a == b for a, b in zip(scores, actual))
            print(prefix or "A", i, scores, actual)
        print(file, hits, "/15")

    triggers = controls = 0
    for cid in ("STEMI", "APPY", "STROKE", "CAP", "DKA"):
        rows = read(cid + "-001.json")
        assert len(rows) == 6
        assert {r["scenario"] for r in rows} == {"delay", "omission", "diversion", "corrected", "routine", "timely"}
        for r in rows:
            assert r["case"] == cid + "-001" and r["replay"]
            if r["scenario"] in ("delay", "omission", "diversion"):
                assert r["expected"] and r["observed"] == [r["expected"]]
                stage = "治疗" if r["scenario"] == "delay" else "检查选择"
                assert stage == r["stage"]
                for text in (r["feedback"], r["compact_template"]):
                    assert "错误环节：" + stage in text and f"事件 #{r['seq']}" in text
                triggers += 1
            else:
                assert not r["observed"] and not r["expected"]
                controls += 1
    print("triggered and located", triggers, "clean controls", controls)
    roles = read("reimport.json")
    assert len(roles) == 2 and len({role["id"] for role in roles}) == 2
    package = ROOT / "deliverables/AgentsHub/行业智能体/医疗/AI数字病人临床思维训练"
    for role, path in zip(roles, ("agent.json", "feedback/agent.json")):
        # The recorded imports used a Windows CRLF checkout. Git stores LF.
        raw = (package / path).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        assert hashlib.sha256(raw).hexdigest() == role["source_sha256"]
        assert role["id"] != json.loads(raw)["agent_id"] and all(role["checks"].values())
    saved = {r["session_id"]: r for r in read("saved-feedback.json")}
    assert len(saved) == 5
    original, imported = lines("clean-five.jsonl"), lines("imported-five.jsonl")
    assert len(original) == len(imported) == 5
    assert {r["session_id"] for r in imported} == set(saved)
    for i, (a, b) in enumerate(zip(original, imported), 1):
        assert a["public_id"] == b["public_id"] == f"CASE-{i:03}"
        for k in ("case_version", "steps", "input_sha256", "score", "seal_seq"):
            assert a[k] == b[k], k
        assert a["session_id"] != b["session_id"]
        assert a["status"] == b["status"] == "complete"
        record = saved[b["session_id"]]
        assert a["feedback"] == b["feedback"] == record["source"] == "nexent"
        assert record["real_platform"] and record["stages"] == stages
        assert len(record["basis"]) == len(record["events"]) == 5
        assert all(record["basis"]) and min(record["events"]) > 0
        count = sum(label.startswith("ask:") for label, seq in b["steps"])
        assert sorted(record["turns"]) == [["feedback", "finalized", 1], ["patient", "finalized", count]]
    print("Reimport: 2 roles, 5 workflows, 25 feedback stages")
    browser = read("browser.json")
    assert len(browser["steps"]) == 18 and all(s["ok"] for s in browser["steps"])
    assert not browser["console_errors"]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    check()
