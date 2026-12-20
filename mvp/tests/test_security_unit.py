# -*- coding: utf-8 -*-
"""针对模型开关、口令哈希、数据库权限与 SSRF 防护的单元测试。"""
from __future__ import annotations

import asyncio
import os
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import ModelCfg  # noqa: E402
from app.db import connect
from app.errors import AppError, ErrorCode
from app.security import hash_password, verify_password
from app.services.llm import ModelGateway


def test_base_url_rejects_metadata_and_link_local() -> None:
    """模型地址不允许指向云元数据/链路本地（SSRF 防护），但本机 Ollama 仍可用。"""
    with pytest.raises(ValidationError):
        ModelCfg(base_url="http://169.254.169.254/latest")
    with pytest.raises(ValidationError):
        ModelCfg(base_url="http://[fe80::1]/v1")
    with pytest.raises(ValidationError):
        ModelCfg(base_url="ftp://example.com/v1")
    # 本地模型服务必须仍被允许
    assert ModelCfg(base_url="http://127.0.0.1:11434/v1").base_url == "http://127.0.0.1:11434/v1"
    assert ModelCfg(base_url="http://192.168.1.10:11434/v1").base_url.endswith("/v1")
    assert ModelCfg(base_url="https://api.deepseek.com/v1").base_url == "https://api.deepseek.com/v1"


def test_embedding_not_blocked_by_disabled_chat(monkeypatch) -> None:
    """embedding 只看 embedding_enabled，不应被聊天开关（model 为空）误伤。"""
    cfg = ModelCfg(
        base_url="http://127.0.0.1:11434/v1",
        api_key="k",
        embedding_model="nomic-embed-text",
        model="",
    )
    assert cfg.embedding_enabled and not cfg.chat_enabled
    gateway = ModelGateway(SimpleNamespace(model=cfg))

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"data": [{"index": 0, "embedding": [0.1, 0.2]}]}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, json=None, headers=None):
            assert url.endswith("/embeddings")
            return FakeResponse()

    monkeypatch.setattr("app.services.llm.httpx.AsyncClient", FakeClient)
    assert asyncio.run(gateway.embed(["hello"])) == [[0.1, 0.2]]
    with pytest.raises(AppError) as exc_info:
        asyncio.run(gateway.chat([{"role": "user", "content": "hi"}]))
    assert exc_info.value.code == ErrorCode.MODEL_DISABLED


def test_verify_password_rejects_extreme_rounds_and_bad_format() -> None:
    """库里的轮数异常时直接失败：不能借大轮数打 CPU，也不能接受弱哈希。"""
    stored = hash_password("correct horse battery")
    assert verify_password("correct horse battery", stored) is True
    assert verify_password("wrong", stored) is False

    algo, rounds, salt, digest = stored.split("$")
    assert verify_password("correct horse battery", f"pbkdf2$1000000000${salt}${digest}") is False
    assert verify_password("correct horse battery", f"pbkdf2$1000${salt}${digest}") is False
    assert verify_password("correct horse battery", f"pbkdf2$120000$abcd${digest}") is False
    assert verify_password("x", "not-a-hash") is False
    assert verify_password("x", None) is False


@pytest.mark.skipif(os.name == "nt", reason="POSIX 文件权限位在 Windows 上不适用")
def test_database_files_are_owner_only(tmp_path) -> None:
    """数据库与 WAL/SHM 创建后应收紧到 0600。"""
    db_path = tmp_path / "private.db"
    conn = connect(str(db_path))
    try:
        conn.execute("CREATE TABLE t (id INTEGER)")
        conn.commit()
    finally:
        conn.close()
    for suffix in ("", "-wal", "-shm"):
        path = tmp_path / f"private.db{suffix}"
        if path.exists():
            mode = stat.S_IMODE(path.stat().st_mode)
            assert mode & 0o077 == 0, f"{path.name} mode={oct(mode)}"
