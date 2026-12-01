from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "backend")]

PASSWORD = "Teacher-Pass-2026"
STUDENT_PASSWORD = "Student-Pass-2026"


def login(api, username, password):
    response = api.client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["token"]}, response.json()["user"]


def transition(api, case_id, version, name, headers, body=None):
    return api.client.post(f"/api/teacher/cases/{case_id}/versions/{version}/{name}", headers=headers, json=body)


def item(score, item_id):
    return next(value for value in score["items"] if value["item_id"] == item_id)


def make_students(api, teacher, class_id, usernames):
    result = api.client.post(f"/api/teacher/classes/{class_id}/students", headers=teacher,
                             json={"students": [{"username": name, "display_name": name} for name in usernames]}).json()
    tokens, ids = {}, {}
    for row in result["results"]:
        token, _ = login(api, row["username"], row["temporary_password"])
        changed = api.client.post("/api/auth/password", headers=token,
                                  json={"current_password": row["temporary_password"], "new_password": STUDENT_PASSWORD})
        assert changed.status_code == 200, changed.text
        tokens[row["username"]] = {"Authorization": "Bearer " + changed.json()["token"]}
        ids[row["username"]] = changed.json()["user"]["id"]
    return tokens, ids


def run():
    with tempfile.TemporaryDirectory(prefix="teacher-batch-") as temp:
        tmp = Path(temp)
        with pytest.MonkeyPatch.context() as mp:
            mp.setenv("APP_AUTH_MODE", "local")
            mp.setenv("APP_DATA_DIR", str(tmp))
            mp.setenv("INTEGRATION_DB_PATH", str(tmp / "integration.db"))
            mp.setenv("NEXENT_MODE", "simulator")
            mp.setenv("APP_ENV", "development")
            # Importing the application opens its stores, so select the temporary paths first.
            from test_cases_config import Api
            from test_teacher_cases import new_case, PUBLISH
            from reviewer_helpers import activate_synthetic_qualification
            from app import main
            from app.accounts import AccountStore
            from app.integration.config import IntegrationSettings
            from app.integration.runtime import IntegrationRuntime

            api = Api(tmp, mp, env="development")
            store = AccountStore(tmp / "accounts.db")
            mp.setattr(main, "ACCOUNTS", store)
            store.create("teacher_batch", PASSWORD, "teacher", "批次演练教师")
            activate_synthetic_qualification(store, "teacher_batch", "04", "04.01")
            mp.setattr(main, "RUNTIME", IntegrationRuntime(replace(
                IntegrationSettings.from_env(), mode="simulator",
                integration_db_path=tmp / "integration.db", knowledge_dir=ROOT / "knowledge")))
            teacher, _ = login(api, "teacher_batch", PASSWORD)

            draft = new_case("TEACH-BATCH-001")
            draft["title"] = "批次演练 A（超声 2 分）"
            saved = api.client.put(f"/api/teacher/cases/{draft['case_id']}", headers=teacher, json=draft)
            assert saved.status_code == 200, saved.text
            public_id = saved.json()["public_id"]
            for name in ("validate", "submit-review", "publish"):
                assert transition(api, "TEACH-BATCH-001", 1, name, teacher, PUBLISH if name == "publish" else None).status_code == 200

            class_a = api.client.post("/api/teacher/classes", headers=teacher, json={"name": "批次班A"}).json()
            class_b = api.client.post("/api/teacher/classes", headers=teacher, json={"name": "批次班B"}).json()
            tokens_a, ids_a = make_students(api, teacher, class_a["id"], ["student_a", "student_b", "student_c"])
            tokens_b, ids_b = make_students(api, teacher, class_b["id"], ["student_d", "student_e"])
            group = api.client.post(f"/api/teacher/classes/{class_b['id']}/groups", headers=teacher, json={"name": "B组"}).json()
            assert api.client.put(f"/api/teacher/classes/{class_b['id']}/groups/{group['id']}/students/{ids_b['student_d']}",
                                  headers=teacher).status_code == 200

            task_a = api.client.post(f"/api/teacher/classes/{class_a['id']}/assignments", headers=teacher,
                                     json={"case_public_id": public_id, "title": "批次主任务", "due_date": "2026-12-31"}).json()
            duplicate = api.client.post(f"/api/teacher/classes/{class_a['id']}/assignments", headers=teacher,
                                        json={"case_public_id": public_id, "title": "重复任务", "due_date": "2026-12-31"})
            assert duplicate.status_code == 422, duplicate.text
            task_b = api.client.post(f"/api/teacher/classes/{class_b['id']}/assignments", headers=teacher,
                                     json={"case_public_id": public_id, "title": "B组任务", "due_date": "2026-12-31",
                                           "group_id": group["id"]}).json()

            start_a = api.client.post(f"/api/assignments/{task_a['id']}/start", headers=tokens_a["student_a"]).json()
            sid_a = start_a["session_id"]
            api.client.post(f"/api/sessions/{sid_a}/action", headers=tokens_a["student_a"],
                            json={"request_id": "a-exam", "action": "order_exam", "payload": {"exam_id": "ex_us"}})
            sid_c = api.client.post(f"/api/assignments/{task_a['id']}/start", headers=tokens_a["student_c"]).json()["session_id"]

            revised = new_case("TEACH-BATCH-001", public_id=public_id)
            revised["title"] = "批次演练 B（超声 4 分）"
            next(row for row in revised["rubric"] if row["item_id"] == "ex_us")["weight"] = 4
            assert api.client.put(f"/api/teacher/cases/{revised['case_id']}", headers=teacher, json=revised).json()["version"] == 2
            for name in ("validate", "submit-review", "publish"):
                assert transition(api, "TEACH-BATCH-001", 2, name, teacher, PUBLISH if name == "publish" else None).status_code == 200

            assert api.client.post(f"/api/assignments/{task_a['id']}/start", headers=tokens_a["student_a"]).json()["session_id"] == sid_a
            api.client.post(f"/api/sessions/{sid_a}/seal", headers=tokens_a["student_a"], json={"request_id": "a-seal"})
            score_a = api.client.get(f"/api/sessions/{sid_a}/score", headers=tokens_a["student_a"]).json()
            sid_b = api.client.post(f"/api/assignments/{task_a['id']}/start", headers=tokens_a["student_b"]).json()["session_id"]
            api.client.post(f"/api/sessions/{sid_b}/action", headers=tokens_a["student_b"],
                            json={"request_id": "b-exam", "action": "order_exam", "payload": {"exam_id": "ex_us"}})
            api.client.post(f"/api/sessions/{sid_b}/seal", headers=tokens_a["student_b"], json={"request_id": "b-seal"})
            score_b = api.client.get(f"/api/sessions/{sid_b}/score", headers=tokens_a["student_b"]).json()

            assert all(row["id"] != task_b["id"] for row in api.client.get("/api/assignments", headers=tokens_b["student_e"]).json())
            assert api.client.post(f"/api/assignments/{task_b['id']}/start", headers=tokens_b["student_e"]).status_code == 404
            assert api.client.post(f"/api/assignments/{task_b['id']}/start", headers=tokens_b["student_d"]).json()["resumed"] is False

            original = api.client.get(f"/api/teacher/scores/{sid_a}", headers=teacher,
                                      params={"owner_id": ids_a["student_a"]}).json()["original_score"]
            evidence_id = item(score_a, "ex_us")["evidence_event_ids"][0]
            decisions = [{"item_id": row["item_id"], "score": 1 if row["item_id"] == "ex_us" else 0,
                          "reason": "合成批次演练", "evidence_event_ids": [evidence_id] if row["item_id"] == "ex_us" else []}
                         for row in original["items"]]
            payload = {"owner_id": ids_a["student_a"], "request_id": "batch-review-1", "expected_revision": 0,
                       "reason": "合成批次演练", "confirmed": True, "items": decisions}
            first = api.client.post(f"/api/teacher/scores/{sid_a}", headers=teacher, json=payload)
            assert first.status_code == 200 and first.json()["revision"] == 1, first.text
            stale = api.client.post(f"/api/teacher/scores/{sid_a}", headers=teacher,
                                    json={**payload, "request_id": "batch-review-stale"})
            assert stale.status_code == 409, stale.text
            retry = api.client.post(f"/api/teacher/scores/{sid_a}", headers=teacher, json=payload)
            assert retry.status_code == 200 and retry.json()["revision"] == 1
            second_decisions = [{"item_id": row["item_id"], "score": 0, "reason": "第二页面复核后意见",
                                 "evidence_event_ids": []} for row in original["items"]]
            second = api.client.post(f"/api/teacher/scores/{sid_a}", headers=teacher,
                                     json={"owner_id": ids_a["student_a"], "request_id": "batch-review-2",
                                           "expected_revision": 1, "reason": "第二页面复核后意见",
                                           "confirmed": True, "items": second_decisions})
            assert second.status_code == 200 and second.json()["revision"] == 2, second.text
            history = api.client.get(f"/api/teacher/scores/{sid_a}", headers=teacher,
                                     params={"owner_id": ids_a["student_a"]}).json()
            store.create("other_teacher", PASSWORD, "teacher", "其他教师")
            other, _ = login(api, "other_teacher", PASSWORD)
            denied_teacher = api.client.get(f"/api/teacher/scores/{sid_a}", headers=other,
                                            params={"owner_id": ids_a["student_a"]}).status_code
            denied_student = api.client.get(f"/api/teacher/scores/{sid_a}", headers=tokens_a["student_a"],
                                            params={"owner_id": ids_a["student_a"]}).status_code

            grade_a = api.client.get(f"/api/teacher/classes/{class_a['id']}/gradebook", headers=teacher).json()
            grade_b = api.client.get(f"/api/teacher/classes/{class_b['id']}/gradebook", headers=teacher).json()
            records_a = api.client.post("/api/teacher/export", headers=teacher, json={"class_id": class_a["id"]}).json()["records"]
            records_b = api.client.post("/api/teacher/export", headers=teacher, json={"class_id": class_b["id"]}).json()["records"]
            csv_a = api.client.get(f"/api/teacher/classes/{class_a['id']}/gradebook.csv", headers=teacher)
            dashboard_a = api.client.get(f"/api/teacher/dashboard?class_id={class_a['id']}", headers=teacher).json()
            rows_a = grade_a["rows"]
            sealed = [row for row in rows_a if row["sealed"]]
            manual = round(sum(row["ratio"] for row in sealed) / len(sealed), 4) if sealed else None
            checks = {
                "duplicate_assignment_rejected": duplicate.status_code == 422,
                "resume_A_stays_v1": api.client.get(f"/api/sessions/{sid_a}", headers=tokens_a["student_a"]).json()["case"]["version"] == 1,
                "B_new_session_v2": api.client.get(f"/api/sessions/{sid_b}", headers=tokens_a["student_b"]).json()["case"]["version"] == 2,
                "C_unsealed_no_zero": any(row["session_id"] == sid_c and not row["sealed"] and row["total_score"] is None for row in rows_a),
                "A_ex_us_2_B_ex_us_4": item(score_a, "ex_us")["score"] == 2 and item(score_b, "ex_us")["score"] == 4,
                "manual_average_per_ratio": manual == dashboard_a["overview"].get("average_ratio"),
                "gradebook_versions": sorted({row["case_version"] for row in rows_a}) == [1, 2],
                "review_revision_two": [row["revision"] for row in history["reviews"]] == [1, 2],

                "stale_review_conflict": stale.status_code == 409,
                "exact_retry_same_revision": retry.json()["revision"] == 1,
                "group_outsider_blocked": api.client.post(f"/api/assignments/{task_b['id']}/start", headers=tokens_b["student_e"]).status_code == 404,
                "cross_class_export_isolated": len(records_a) == 3 and len(records_b) == 1,
                "csv_has_versions": csv_a.status_code == 200 and "系统原分" in csv_a.text and "分项明细" in csv_a.text,
            }
            report = {
                "baseline_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                "case": {"case_id": "TEACH-BATCH-001", "public_id": public_id, "A_version": 1, "B_version": 2,
                         "A_ex_us": item(score_a, "ex_us"), "B_ex_us": item(score_b, "ex_us")},
                "students": {"class_a": list(ids_a), "class_b": list(ids_b)},
                "assignment": {"class_a": task_a, "class_b_group": task_b, "group_id": group["id"],
                               "duplicate_status": duplicate.status_code},
                "gradebook_a": {"members": grade_a["members"], "rows": rows_a, "manual_average_of_sealed": manual},
                "gradebook_b": {"members": grade_b["members"], "rows": grade_b["rows"]},
                "export": {"class_a_records": len(records_a), "class_b_records": len(records_b),
                           "class_a_versions": sorted({row["case_version"] for row in records_a}),
                           "class_b_versions": sorted({row["case_version"] for row in records_b})},
                "csv": {"status": csv_a.status_code, "header": csv_a.text.splitlines()[0] if csv_a.text else "",
                        "line_count": len(csv_a.text.splitlines())},
                "review": {"first_revision": first.json()["revision"], "stale_status": stale.status_code,
                           "retry_revision": retry.json()["revision"],
                           "second_revision": second.json()["revision"],
                           "history": [{"revision": row["revision"], "teacher_id": row["teacher_id"],
                                        "created_at": row["created_at"]} for row in history["reviews"]],
                           "other_teacher_http": denied_teacher,
                           "student_http": denied_student, "original_ex_us": item(original, "ex_us")},
                "checks": checks,
            }
            output = ROOT / "local-only" / "teacher-batch-rehearsal.json"
            output.parent.mkdir(exist_ok=True)
            output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(checks, ensure_ascii=False))
            assert all(checks.values()), checks


if __name__ == "__main__":
    run()
