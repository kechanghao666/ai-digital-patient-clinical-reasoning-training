"""Start the existing single/compact pair on a local Nexent v2.8.4 installation."""
from getpass import getpass
import os
from pathlib import Path
import socket

import httpx

ROOT = Path(__file__).resolve().parents[1]
ROLES = ROOT / "local-only" / "shared-1216-run" / "shared-roles.env"
MCP_URL = "http://host.docker.internal:8765/mcp"


def credentials(path):
    if path is None:
        return input("Nexent 租户邮箱：").strip(), getpass("租户密码：")
    if path.resolve().is_relative_to(ROOT):
        raise SystemExit("请使用项目目录外的本机安装记录。")
    fields = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, _, value = line.partition("：")
        if key in {"租户管理员", "租户管理员密码"}:
            fields[key] = value.strip()
    return fields["租户管理员"], fields["租户管理员密码"]


def fetch_settings(client, roles, login):
    email, password = login
    response = client.post("user/signin", json={"email": email, "password": password})
    if response.status_code != 200:
        raise SystemExit("登录失败，请先在本机 Nexent 页面确认租户邮箱和密码。")
    uid = response.json()["data"]["user"]["id"]
    published = client.get("agent/published_list").raise_for_status().json()
    available = {item["name"] for item in published if item.get("is_available")}
    patient = roles["NEXENT_PATIENT_AGENT_SINGLE"]
    feedback = roles["NEXENT_FEEDBACK_AGENT"]
    if (patient == feedback or not {patient, feedback} <= available
            or roles["NEXENT_PATIENT_PROTOCOL"] != "single" or roles["NEXENT_FEEDBACK_PROTOCOL"] != "compact"):
        raise SystemExit("请核对已发布的两个角色及 single / compact 协议。")
    response = client.get("mcp/list").raise_for_status().json()
    services = response.get("data", response)["remote_mcp_server_list"]
    matches = [s for s in services if s["remote_mcp_server_name"] == "digital_patient_trusted"
               and s["remote_mcp_server"].rstrip("/") == MCP_URL and s["permission"] == "EDIT" and s["enabled"]]
    if len(matches) != 1:
        raise SystemExit("需启用本机 digital_patient_trusted 服务并有编辑权限，请核对登记地址和端口。")
    headers = httpx.Headers(matches[0].get("custom_headers") or {})
    scheme, _, token = headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or len(token) < 16 or "*" in token:
        raise SystemExit("MCP 的自定义 Authorization 头未配置或已隐藏。请使用部署手册的服务环境变量。")
    keys = client.get("user/tokens", params={"user_id": uid}).raise_for_status().json()["data"]
    if not keys or not keys[0].get("can_copy") or not keys[0].get("access_key"):
        raise SystemExit("当前账号没有可用的个人 API 密钥。请在个人信息中核对，不要重置共享配置。")
    return dict(NEXENT_MODE="nexent", NEXENT_BASE_URL="http://127.0.0.1:5013",
                NEXENT_PATIENT_AGENT=patient, NEXENT_PATIENT_AGENT_SINGLE=patient,
                NEXENT_FEEDBACK_AGENT=feedback, NEXENT_PATIENT_PROTOCOL="single",
                NEXENT_FEEDBACK_PROTOCOL="compact", NEXENT_API_KEY=keys[0]["access_key"],
                MCP_SERVICE_TOKEN=token)


def configure(login_file, roles_file=ROLES):
    try:
        roles = dict(line.split("=", 1) for line in roles_file.read_text(encoding="utf-8-sig").splitlines()
                     if line.startswith("NEXENT_") and "=" in line)
        with httpx.Client(base_url="http://127.0.0.1:3000/api/", trust_env=False, timeout=20) as client:
            settings = fetch_settings(client, roles, credentials(login_file))
        with socket.create_connection(("127.0.0.1", 5013), timeout=3):
            pass
    except (httpx.HTTPError, KeyError, TypeError, ValueError, OSError):
        raise SystemExit("请检查 Docker、3000/5013 端口、本机安装记录和角色文件。") from None
    os.environ.update(settings)
    print("本机租户登录成功，已确认发布角色、个人 API 配置和 MCP 登记。")


def start_tools(settings):
    from app.mcp_server import build_asgi_app
    from app.loopback_server import LiveServer
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", 8765))
        except OSError:
            raise SystemExit("8765 正在使用，请先结束本机测试批次或切换回原服务。") from None
    return LiveServer(build_asgi_app(settings), 8765).start()
