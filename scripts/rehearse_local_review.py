"""Three synthetic learners, five cases. No expert labels or production data."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
STAGES = ["病史采集", "检查选择", "鉴别诊断", "诊断", "治疗"]
ANCHORS = {1: "ex_ecg", 2: "ex_us", 3: "ex_ct_head", 4: "ex_cxr", 5: "ex_abg"}


def exercise(client, main, number, learner):
    public = f"CASE-{number:03}"
    headers = {"X-Owner-Id": f"demo-rehearsal-{learner}"}
    start = client.post("/api/sessions", params={"case_id": public}, headers=headers)
    start.raise_for_status()
    sid = start.json()["session_id"]
    base = "/api/sessions/" + sid
    case = main.CASE_STORE.get_by_public_id(public)

    def post(endpoint, request_id, **body):
        response = client.post(base + "/" + endpoint, headers=headers,
                               json={"request_id": request_id, **body})
        response.raise_for_status()
        return response.json()

    post("ask", "open", question="您哪里不舒服？")
    orders = [r.item_id for r in case.rubric if r.stage == "检查选择"]
    selected = [[], orders[:1], orders][learner]
    for exam in selected:
        post("action", exam, action="order_exam", payload={"exam_id": exam})
    changes = []
    for i in range(2):
        wait = post("action", f"wait-{i}", action="wait", payload={"minutes": 240})
        changes.append(dict(seq=wait["event"]["seq"], state=wait["state"]["clinical_state"],
                            updates=wait["response"]["clinical_updates"]))
    post("seal", "seal")
    response = client.get(base + "/score", headers=headers)
    response.raise_for_status()
    items = response.json()["items"]
    feedback = post("feedback", "feedback")["items"]
    results = {}
    for stage in STAGES:
        subset = [r for r in items if r["stage"] == stage]
        results[stage] = dict(score=sum(r["score"] for r in subset),
                              maximum=sum(r["max_score"] for r in subset),
                              missed=[r["item_id"] for r in subset if not r["hit"]])
    checks = {r["item_id"]: r["hit"] for r in items if r["item_id"] in orders}
    expected = ANCHORS[number] in selected
    observed = sum(len(change["updates"]) for change in changes)
    state_ok = changes[-1]["state"] == ("deteriorating" if expected else "initial")
    treatment = [f["comment"] for f in feedback if f["stage"] == "治疗"]
    triggers = [change["seq"] for change in changes if change["updates"]]
    linked = len(treatment) == 1 and (
        (len(triggers) == 1 and f"事件 #{triggers[0]}" in treatment[0]
         and "错误环节：治疗" in treatment[0]) if expected
        else not triggers and "已触发病情演进" not in treatment[0]
    )
    return dict(case=public, version=case.version, learner=learner, orders=selected,
                expected_delay=expected, branch_ok=state_ok and observed == int(expected),
                changes=changes, stages=results, feedback_stages=[f["stage"] for f in feedback],
                treatment_feedback=treatment, feedback_linked=linked,
                order_hits_match=checks == {exam: exam in selected for exam in orders})


def decision_control(client, main, number, path):
    from app import exam_catalog

    public = f"CASE-{number:03}"
    case = main.CASE_STORE.get_by_public_id(public)
    rule, = [r for r in case.rules if r.delay_anchor_exam == ANCHORS[number]]
    treatment, = rule.delay_exclusion_treatments
    headers = {"X-Owner-Id": "demo-control-" + path}
    start = client.post("/api/sessions", params={"case_id": public}, headers=headers)
    start.raise_for_status()
    base = "/api/sessions/" + start.json()["session_id"]
    history = []

    def act(action, **payload):
        response = client.post(base + "/action", headers=headers, json={
            "action": action, "request_id": "step-" + str(len(history)), "payload": payload})
        response.raise_for_status()
        body = response.json()
        history.append(dict(seq=body["event"]["seq"], action=action, payload=payload,
                            state=body["state"]["clinical_state"],
                            updates=len(body["response"].get("clinical_updates", []))))
        return body["state"]

    if path == "extra":
        echo = next(e.catalog_id for e in exam_catalog.CATALOG if e.name == "心脏超声")
        act("order_exam", exam_id=echo)
    elif path != "omit":
        act("order_exam", exam_id=rule.delay_anchor_exam)
    if path == "boundary":
        exam = next(e for e in case.exams if e.exam_id == rule.delay_anchor_exam)
        act("wait", minutes=exam.return_after_minutes + rule.delay_minutes - 1)
        act("wait", minutes=1)
    if path in ("early", "plan"):
        act("execute_treatment" if path == "early" else "plan_treatment",
            treatment_id=treatment, confirm_execution=path == "early")
    state = act("wait", minutes=240)
    if path == "late":
        act("execute_treatment", treatment_id=treatment, confirm_execution=True)
        act("wait", minutes=1)
    client.post(base + "/seal", headers=headers, json={"request_id": "seal"}).raise_for_status()
    result = client.post(base + "/feedback", headers=headers, json={"request_id": "feedback"})
    result.raise_for_status()
    comment, = [i["comment"] for i in result.json()["items"] if i["stage"] == "治疗"]
    expected = path in ("late", "plan", "boundary")
    triggers = [e["seq"] for e in history if e["action"] == "wait" and e["updates"]]
    linked = (len(triggers) == 1 and f"事件 #{triggers[0]}" in comment if expected
              else not triggers and "已触发病情演进" not in comment)
    extra_ok = path != "extra" or any(o["classification"] == "not_provided" for o in state["orders"])
    boundary_ok = path != "boundary" or (
        triggers == [history[2]["seq"]] and history[1]["state"] == "initial"
        and history[2]["state"] == "deteriorating" and history[2]["updates"] == 1)
    return dict(case=public, version=case.version, path=path, history=history, expected_delay=expected,
                treatment_feedback=comment, feedback_linked=linked, ok=linked and extra_ok and boundary_ok)


def main_run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--controls", action="store_true")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output")
    with tempfile.TemporaryDirectory(prefix="synthetic-review-") as folder:
        os.environ.update(APP_DATA_DIR=folder, INTEGRATION_DB_PATH=str(Path(folder)/"integration.db"),
                          APP_ENV="development", APP_AUTH_MODE="demo", NEXENT_MODE="simulator")
        sys.path.insert(0, str(ROOT/"backend"))
        from fastapi.testclient import TestClient
        from app import main
        from app.department_config import save_department_config
        save_department_config(Path(folder)/"department-catalog.json", {"03", "04"},
                               {"03.01", "03.02", "03.03", "03.04", "03.05", "03.07", "04.01"},
                               "synthetic-review")
        with TestClient(main.app) as client:
            if args.controls:
                controls = [decision_control(client, main, i, path) for i in range(1, 6)
                            for path in ("omit", "extra", "plan", "early", "late", "boundary")]
                count = sum(r["ok"] for r in controls)
                args.output.parent.mkdir(exist_ok=True, parents=True)
                with args.output.open("x", encoding="utf8") as stream:
                    json.dump(dict(synthetic=True, clinical_review=False, passed=count, rows=controls),
                              stream, ensure_ascii=False, indent=2)
                print(f"controls {count}/{len(controls)}")
                if count != len(controls):
                    raise SystemExit(1)
                return
            rows = [exercise(client, main, i, j) for i in range(1, 6) for j in range(3)]
    report = dict(synthetic=True, clinical_review=False, expert_comparison=False, sessions=len(rows),
                  branch_ok=sum(r["branch_ok"] for r in rows),
                  feedback_linked=sum(r["feedback_linked"] for r in rows),
                  expected_delay=sum(r["expected_delay"] for r in rows),
                  five_stage=sum(sorted(r["feedback_stages"]) == sorted(STAGES) for r in rows),
                  order_hits_match=sum(r["order_hits_match"] for r in rows),
                  changed=sum(any(c["updates"] for c in r["changes"]) for r in rows))
    print(json.dumps(report))
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(dict(summary=report, rows=rows), stream, ensure_ascii=False, indent=2)
    if any(report[k] != 15 for k in ("five_stage", "order_hits_match", "branch_ok", "feedback_linked")):
        raise SystemExit(1)


if __name__ == "__main__":
    main_run()
