"""Local, isolated teaching preview. Never reuse production databases or print secrets."""
import argparse
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def configure_spark(path):
    # Read only the explicitly selected first line, never URLs or model IDs from the file.
    with path.open(encoding="utf-8-sig") as f:
        first = f.readline(512).strip()
    pattern = r"([a-zA-Z0-9_.=+:/-]{16,256})"
    match = re.fullmatch(pattern, first) or re.fullmatch(r"[^:：=\s]{1,32}[:：=\s]\s*" + pattern, first)
    if not match:
        raise SystemExit("请在指定的本机文件首行填写讯飞 MaaS Key，或使用 SPARK_CHAT_API_KEY。")
    os.environ.update(SPARK_CHAT_API_KEY=match[1], PHASE2_API_KEY=match[1], TEACHER_MAAS_PRESET="1")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maas-file", type=Path, help="Explicit local MaaS key file; never a Nexent tenant key")
    parser.add_argument("--port", type=int, default=8019)
    parser.add_argument("--check", action="store_true", help="Inspect settings without starting the preview")
    parser.add_argument("--local-nexent", action="store_true", help="Sign in to local Nexent and start the trusted MCP companion")
    parser.add_argument("--tenant-login", type=Path, help="Local installer login record outside the project; default: prompt")
    parser.add_argument("--roles-file", type=Path, help="Local role names for single/compact")
    args = parser.parse_args()
    if args.local_nexent:
        from local_nexent import configure, ROLES
        configure(args.tenant_login, args.roles_file or ROLES)
    elif args.tenant_login or args.roles_file:
        parser.error("--tenant-login and --roles-file require --local-nexent")
    if args.maas_file:
        configure_spark(args.maas_file)
    from app.integration.config import IntegrationSettings
    folder = ROOT / "local-only" / ("nexent-preview" if args.local_nexent else "practice-preview")
    os.environ.update(APP_ENV="development", APP_AUTH_MODE="demo", APP_DATA_DIR=str(folder),
                      INTEGRATION_DB_PATH=str(folder / "integration.db"))
    settings = IntegrationSettings.from_env()
    print("本机预览 · 问诊配置:", settings.patient_mode(), "反馈配置:", settings.role_mode("feedback"),
          "（实际调用以每轮回执为准）", flush=True)
    if "incomplete" in (settings.patient_mode(), settings.role_mode("feedback")):
        raise SystemExit("模型配置不完整，请核对 docs/deployment.md。")
    if args.check:
        return
    if not (ROOT / "web/dist/index.html").is_file():
        raise SystemExit("需先执行 npm.cmd --prefix web run build")
    from app.department_catalog_data import DEPARTMENT_NAMES, SUBSPECIALTY_NAMES
    from app.department_config import save_department_config
    config = folder / "department-catalog.json"
    if not config.exists():
        folder.mkdir(parents=True, exist_ok=True)
        save_department_config(config, set(DEPARTMENT_NAMES), set(SUBSPECIALTY_NAMES), "local-preview")
    import uvicorn
    from app.main import app
    tools = None
    if args.local_nexent:
        from local_nexent import start_tools
        tools = start_tools(settings)
    try:
        uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)
    finally:
        if tools:
            tools.stop()


if __name__ == "__main__":
    main()
