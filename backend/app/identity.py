"""FastAPI dependencies backed by the active deployment's account store."""
import os
from typing import Callable

from fastapi import Header, HTTPException

from .accounts import AccountStore, auth_mode


def _development() -> bool:
    return os.getenv("APP_ENV", "production").lower() == "development"


def identity_dependencies(accounts: Callable[[], AccountStore]):
    def _account(authorization: str | None) -> dict:
        user = accounts().authenticate(authorization)
        if user.get("must_change_password"):
            raise HTTPException(status_code=403, detail="请先修改初始密码后再继续使用")
        return user

    def current_owner(x_owner_id: str | None = Header(default=None), authorization: str | None = Header(default=None)) -> str:
        if authorization is not None or auth_mode() == "local":
            return _account(authorization)["id"]
        if not x_owner_id:
            raise HTTPException(status_code=401, detail="需要业务身份")
        if _development() and (
            x_owner_id.startswith("demo-") or x_owner_id.startswith("student-")
        ):
            return x_owner_id
        raise HTTPException(status_code=401, detail="需要经验证的业务身份；本地自填身份仅在 APP_ENV=development 时可用")

    def current_teacher(x_owner_id: str | None = Header(default=None), authorization: str | None = Header(default=None)) -> str:
        if authorization is not None or auth_mode() == "local":
            user = _account(authorization)
            if user["role"] != "teacher":
                raise HTTPException(status_code=403, detail="需要教师角色")
            return user["id"]
        if not x_owner_id:
            raise HTTPException(status_code=401, detail="需要业务身份")
        if _development() and x_owner_id.startswith("teacher-"):
            return x_owner_id
        raise HTTPException(status_code=403, detail="需要教师角色；自填教师身份仅在本地演示模式可用")

    return current_owner, current_teacher
