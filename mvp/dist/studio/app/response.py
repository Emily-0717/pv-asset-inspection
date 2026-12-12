# -*- coding: utf-8 -*-
"""统一响应信封：{"ok": bool, "data": ..., "error": {"code","msg"}}。"""
from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse


class UTF8JSONResponse(JSONResponse):
    """显式声明 charset=utf-8。

    为什么必须显式：Windows PowerShell 5.1 的 Invoke-RestMethod 在
    Content-Type 不带 charset 时，会按 ISO-8859-1 解码响应体，中文全变乱码。
    服务端补上 charset 后，旧版 PowerShell 也能正确显示中文。
    """

    media_type = "application/json; charset=utf-8"


def ok(data: Any) -> dict[str, Any]:
    """成功响应；error 必须显式为 None，避免前端出现两套判断。"""
    return {"ok": True, "data": data, "error": None}


def fail(code: str, msg: str, status: int) -> UTF8JSONResponse:
    """失败响应；ok=false 时 data 必须为 None（硬约束）。"""
    return UTF8JSONResponse(
        status_code=status,
        content={"ok": False, "data": None, "error": {"code": code, "msg": msg}},
    )
