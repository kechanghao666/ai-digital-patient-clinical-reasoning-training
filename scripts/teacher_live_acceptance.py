"""Explicit live teacher API check with synthetic sessions and temporary storage."""
import argparse
import json
import math
import os
from pathlib import Path
import sys
import tempfile

import pytest
from phase2_compare import HOST
from phase2_holdout import checklist, check_sheet, check_sheet_columns

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "backend")]
from app.integration.selected_models import TEACHER_MODELS

QUERIES = {
    "kb_chest_pain_history": "胸痛病史需要问哪些部位和时间信息",
    "kb_ecg_first": "疑似急性冠脉综合征首份心电图检查",
    "kb_troponin_role": "心肌损伤生物标志物肌钙蛋白",
    "kb_ddx_aortic_dissection": "鉴别主动脉夹层",
    "kb_ddx_pulmonary_embolism": "鉴别肺栓塞",
    "kb_aspirin_consideration": "阿司匹林使用前要核对什么",
    "kb_reperfusion_timing": "再灌注的时间要求",
    "kb_stemi_ecg_criteria": "ST段抬高型心肌梗死的心电图诊断标准",
}


def run(tmp, patch, font):
    patch.setenv("APP_DATA_DIR", str(tmp))
    patch.setenv("APP_ENV", "development")
    patch.delenv("APP_AUTH_MODE", raising=False)
    patch.setenv("NEXENT_MODE", "simulator")
    from app import main
    from app.department_config import save_department_config
    from app.integration.runtime import IntegrationRuntime
    from test_basis_search import OWNER, TEACHER, seal_session, search
    from test_rerank import rerank
    from teacher_scope_helpers import bind_demo_class
    from test_integration import Env, settings_for

    key = os.environ["PHASE2_API_KEY"]
    save_department_config(tmp / "department-catalog.json", {"03", "04"},
                           {"03.01", "03.02", "03.03", "03.04", "03.05", "03.07", "04.01"},
                           "synthetic-teacher-live")
    env = Env(tmp, patch, mode="simulator")
    settings = settings_for(tmp, mode="simulator",
        embedding_model=TEACHER_MODELS["EMBEDDING_MODEL"], embedding_base_url=HOST+"/v2/embeddings", embedding_api_key=key,
        rerank_model=TEACHER_MODELS["RERANK_MODEL"], rerank_base_url=HOST+"/v2/rerank", rerank_api_key=key,
        ocr_model=TEACHER_MODELS["OCR_MODEL"], ocr_base_url=HOST+"/v2/chat/completions", ocr_api_key=key)
    patch.setattr(main, "RUNTIME", IntegrationRuntime(settings))
    bind_demo_class(tmp, patch, [TEACHER["X-Owner-Id"]], [OWNER])
    api = env.client
    sid = seal_session(api)
    path = "/api/teacher/feedback/" + sid

    def read():
        response = api.get(path, params={"owner_id": OWNER}, headers=TEACHER)
        response.raise_for_status()
        return response.json()

    before = read()
    order = [b["basis_id"] for b in before["teaching_basis"] if b["kind"] == "clinical"]
    assert set(order) == set(QUERIES)
    report = dict(synthetic=True, case=before["case"], models=[
        settings.embedding_model, settings.rerank_model, settings.ocr_model], rankings=[])
    for target, query in QUERIES.items():
        a = search(api, query, sid).json()
        b = rerank(api, sid, query=query, stage=None, order=order).json()
        row = dict(target=target, original_rank=order.index(target)+1)
        for label, body in (("search", a), ("rerank", b)):
            ids = [r["basis_id"] for r in body["results"]]
            assert set(ids) <= set(order)
            if not body["available"] or (label == "rerank" and not body["reranked"]):
                row[label+"_failure"] = body.get("reason", "unavailable")
                row[label] = None
            else:
                row[label] = ids.index(target)+1 if target in ids else None
        report["rankings"].append(row)
    for k in ("original_rank", "search", "rerank"):
        ranks = [r[k] for r in report["rankings"] if r[k] and r[k] <= 3]
        report[k] = dict(hits3=len(ranks), denominator=len(QUERIES),
                         ndcg3=round(sum(1/math.log2(i+1) for i in ranks)/len(QUERIES), 4))
    report["paraphrases"] = []
    for target, query in (
        ("kb_troponin_role", "抽血查什么可提示心肌有没有受到损伤"),
        ("kb_ecg_first", "病人刚到急诊就要做的十二导联检查"),
        ("kb_ddx_pulmonary_embolism", "突然气促伴胸痛，要不要考虑肺动脉血栓"),
        ("kb_aspirin_consideration", "给抗血小板药之前需要确认哪些过敏和出血风险"),
    ):
        row = dict(target=target, query=query)
        for label, result in (("search", search(api, query, sid)),
                              ("rerank", rerank(api, sid, query=query, stage=None, order=order[::-1]))):
            result.raise_for_status()
            body = result.json()
            ids = [b["basis_id"] for b in body["results"]]
            assert set(ids) <= set(order)
            ok = body["available"] and (label == "search" or body["reranked"])
            row[label] = ids.index(target) + 1 if ok and target in ids else None
        report["paraphrases"].append(row)
    report["paraphrases_top3"] = all(0 < (row[k] or 0) <= 3
                                      for row in report["paraphrases"] for k in ("search", "rerank"))
    stage = "检查选择"
    allowed = [b["basis_id"] for b in before["teaching_basis"]
               if b["kind"] == "clinical" and stage in b["stages"]]
    query = QUERIES["kb_aspirin_consideration"]
    assert "kb_aspirin_consideration" not in allowed and allowed
    scoped = search(api, query, sid, stage=stage).json()
    ranked = rerank(api, sid, query=query, stage=stage, order=allowed[::-1]).json()
    report["stage_isolation"] = bool(scoped["available"] and ranked["reranked"]
        and {b["basis_id"] for b in scoped["results"]} <= set(allowed)
        and {b["basis_id"] for b in ranked["results"]} == set(allowed))
    report["invalid_orders_rejected"] = all(
        rerank(api, sid, query=query, stage=stage, order=bad).status_code == 422
        for bad in (order, allowed + allowed[:1], ["unknown"]))
    other = seal_session(api, "CASE-002")
    negative = search(api, "心电图", other).json()
    report["case_isolation"] = negative["available"] and not negative["results"] and (
        rerank(api, other, query="心电图", stage=None, order=order).status_code == 422)
    ocr = api.post("/api/teacher/feedback/ocr/draft", headers=TEACHER,
                   json={"image_data_url": checklist(0, font)}).json()
    if not ocr.get("available"):
        report["ocr_error"] = ocr.get("reason", "unknown")
        return report
    draft = ocr["draft_text"]
    report["fields"] = check_sheet(draft, 0)
    report["columns"] = check_sheet_columns(draft, 0)
    if not all(report["fields"].values()) or not report["columns"]:
        return report
    reason = "合成演练（自动核对）：" + draft.strip().replace("血钾", "血钾（原图空栏）")
    items = [dict(stage=stage, comment="合成演练：本环节未执行。", improvement="请按教学任务完成本环节。",
                  evidence_event_ids=[], basis_ids=["kb_feedback_principles"])
             for stage in ("病史采集", "检查选择", "鉴别诊断", "诊断", "治疗")]
    hashes = {b["basis_id"]: b["content_hash"] for b in before["teaching_basis"]
              if b["basis_id"] == "kb_feedback_principles"}
    body = dict(owner_id=OWNER, request_id="teacher-live", expected_revision=0,
                reason=reason, items=items, basis_hashes=hashes)
    for _ in range(2):
        result = api.post(path, headers=TEACHER, json=body)
        if result.status_code != 200:
            report["review_error"] = result.json().get("detail")
            return report
    after = read()
    report["revisions"] = len(after["reviews"])
    report["saved_once"] = report["revisions"] == 1 and after["reviews"][0]["reason"] == reason
    report["score_unchanged"] = before["score_snapshot"] == after["score_snapshot"]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--font", default="C:/Windows/Fonts/msyh.ttc")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output path")
    with tempfile.TemporaryDirectory() as folder, pytest.MonkeyPatch.context() as patch:
        data = run(Path(folder), patch, args.font)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False)
    print(json.dumps(data, ensure_ascii=False))
    if not all(data.get(k) for k in ("paraphrases_top3", "case_isolation", "stage_isolation", "invalid_orders_rejected", "saved_once", "score_unchanged")) or any(
            data[k]["hits3"] != len(QUERIES) for k in ("search", "rerank")) or any(
            k.endswith("_failure") for r in data["rankings"] for k in r):
        raise SystemExit(1)
