"""Run exposed regression against a local Nexent demo instance with fresh synthetic trainings."""
import argparse
import json
import time
import uuid
from pathlib import Path

import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path, help="run_dialogue_session_eval results.json")
    parser.add_argument("output", type=Path)
    parser.add_argument("--set", type=Path, default=Path(__file__).resolve().parents[1] /
                        "evaluation/dialogue_reserved_20261214.json")
    parser.add_argument("--port", type=int, default=8000, help="Local isolated Nexent demo port")
    args = parser.parse_args()
    expected = json.loads(args.reference.read_text(encoding="utf8"))
    plan = json.loads(args.set.read_text(encoding="utf8"))
    if not expected["rows"] or not all(r["exact"] and r["consistent"] and r["saved_and_replayed"]
                                       and not r["leaked_terms"] for r in expected["rows"]):
        parser.error("reference must pass the local session checks")
    if [(s["case"], s["version"], i, q, sorted(atoms)) for s in plan["sessions"]
            for i, (q, atoms) in enumerate(s["turns"], 1)] != [
            (r["case"], r["version"], r["turn"], r["question"], r["expected"]) for r in expected["rows"]]:
        parser.error("reference does not match the selected questions, versions or expected atoms")
    rows = []
    with httpx.Client(base_url=f"http://127.0.0.1:{args.port}", timeout=65, trust_env=False,
                      headers={"X-Owner-Id": "demo-live-" + uuid.uuid4().hex[:12]}) as client:
        health = client.get("/health").raise_for_status().json()
        assert health["patient_adapter"] == "nexent"
        with args.output.open("x", encoding="utf8") as out:
            for ref in expected["rows"]:
                if ref["turn"] == 1:
                    start = client.post("/api/sessions", params={"case_id": ref["case"]}).raise_for_status().json()
                    url = "/api/sessions/" + start["session_id"]
                    assert start["case"]["version"] == ref["version"]
                req = dict(request_id=uuid.uuid4().hex, question=ref["question"])
                row = dict(case=ref["case"], version=ref["version"], question=req["question"],
                           reference=ref["answer"], exact=False, saved=False, replay=False)
                begin = time.perf_counter()
                try:
                    first = client.post(url + "/ask", json=req)
                    row.update(http=first.status_code, api_ms=round((time.perf_counter() - begin)*1000, 1))
                    answer = first.raise_for_status().json()
                    event = answer["event"]
                    row.update(answer=answer["answer"], exact=answer["answer"] == ref["answer"])
                    repeated = client.post(url + "/ask", json=req).raise_for_status().json()
                    row["replay"] = (repeated["answer"] == row["answer"] and
                                     repeated["event"]["event_id"] == event["event_id"])
                    events = client.get(url).raise_for_status().json()["state"]["events"]
                    hits = [e for e in events if e["request_id"] == req["request_id"]]
                    row["saved"] = (len(hits) == 1 and hits[0]["intent"] == req["question"]
                                    and hits[0]["result"]["answer"] == row["answer"])
                except httpx.HTTPError as exc:
                    row["error"] = type(exc).__name__
                rows.append(row)
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                out.flush()
    print({key: sum(r[key] for r in rows) for key in ["exact", "replay", "saved"]})


if __name__ == "__main__":
    main()
