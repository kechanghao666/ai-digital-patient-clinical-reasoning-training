"""Student-facing practice catalogue. Organization labels never change authorization."""
from fastapi import APIRouter, Depends
from .department_catalog import catalog_for_student
from .student_views import _patient_profile


def build_router(current_owner, settings, get_config, available_cases, resolve, advanced=lambda case: False, challenge=lambda case: False, variant=None):
    router = APIRouter(prefix="/api", dependencies=[Depends(current_owner)])

    @router.get("/training-options")
    def training_options():
        config = settings()
        return {"adapter": config.mode, "efforts": config.efforts()}

    @router.get("/cases")
    def list_cases() -> list[dict]:
        config = get_config()
        listed = available_cases(config)
        for item in listed:
            try:
                case = resolve(item["public_id"])
            except KeyError:
                item["patient"] = {"age": None, "sex": None}
                continue
            item["patient"] = _patient_profile(case)
            if case.case_id.startswith("SP-") and case.review_status.value == "draft":
                item["practice_only"] = True
            if not config.configured and config.updated_by == "starter-course":
                item["starter"] = True
            if challenge(case):
                item["challenge"] = True
            if advanced(case):
                item["advanced"] = True
            if variant and (item.get("challenge") or item.get("advanced")):
                item["variants"] = {}
                for label, key, version in (("进阶", "advanced", 4), ("深度情境", "challenge", 6)):
                    if item.get(key):
                        alternate = variant(case.case_id, version)
                        item["variants"][label] = {"version": alternate.version,
                                                  "chief_complaint": alternate.chief_complaint}
            # Coarse workload and non-diagnostic skills only; no expected findings or rubric text.
            item["workload"] = "进阶" if len(case.rubric) >= 12 else "基础"
            skills = ["病史采集", "检查选择", "鉴别推理", "诊疗决策"]
            if any(r.required_atom_ids and len(r.required_atom_ids) > 1 for r in case.rubric):
                skills.append("连续追问")
            if any(r.ordering_constraint for r in case.rubric):
                skills.append("检查先后顺序")
            item["skills"] = skills
            sub = item["subspecialty_code"]
            parent = config.organization.get(sub, {}).get("parent", item["department_code"])
            item["department_terms"] = [term for code in (parent, sub) for row in [config.organization.get(code, {})]
                                        for term in [row.get("name"), *row.get("aliases", [])] if term]
        return listed

    @router.get("/department-catalog")
    def student_department_catalog() -> dict:
        config = get_config()
        paths = set()
        for item in available_cases(config):
            sub = item["subspecialty_code"]
            parent = config.organization.get(sub, {}).get("parent", item["department_code"])
            paths.add((parent, sub))
        catalog = catalog_for_student(paths)
        for dept in catalog["departments"]:
            for node in [dept, *dept["subspecialties"]]:
                node["name"] = config.organization.get(node["code"], {}).get("name", node["name"])
        return {**catalog, "configured": config.configured}

    return router
