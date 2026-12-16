"""Deployment choices; Nexent resolves the chat name to a tenant-specific ID."""

CHAT = "spark-x2.6-4b"
MAAS_HOST = "https://maas-api.cn-huabei-1.xf-yun.com"
TEACHER_ENDPOINTS = {
    "EMBEDDING": MAAS_HOST + "/v2/embeddings",
    "RERANK": MAAS_HOST + "/v2/rerank",
    "OCR": MAAS_HOST + "/v2/chat/completions",
}
TEACHER_MODELS = {
    "EMBEDDING_MODEL": "xop3qwen8bembedding",
    "RERANK_MODEL": "xop3qwen8breranker",
    "OCR_MODEL": "xoppaddleocrv16",
}


def teacher_environment(env):
    """Only use the shared MaaS key for the selected models and fixed URLs."""
    if env.get("TEACHER_MAAS_PRESET", "").strip() != "1":
        return env
    resolved = dict(env)
    for service, endpoint in TEACHER_ENDPOINTS.items():
        url, model, key = (service + suffix for suffix in ("_BASE_URL", "_MODEL", "_API_KEY"))
        resolved[url] = env.get(url, "").strip() or endpoint
        resolved[model] = env.get(model, "").strip() or TEACHER_MODELS[model]
        if (resolved[url].rstrip("/") == endpoint and resolved[model] == TEACHER_MODELS[model]
                and not env.get(key, "").strip()):
            resolved[key] = env.get("PHASE2_API_KEY", "").strip()
    return resolved
