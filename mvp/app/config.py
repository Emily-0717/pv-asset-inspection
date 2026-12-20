# -*- coding: utf-8 -*-
"""配置加载与校验：阈值、地址、超时全部来自 config.yaml，代码不写死。"""
from __future__ import annotations

import ipaddress
import os
import re
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .errors import AppError, ErrorCode

_ENV_PATTERN = re.compile(r"\$\{([A-Z0-9_]+)\}")  # 只认大写环境变量，避免误伤正文


class AppCfg(BaseModel):
    """应用级开关。"""

    model_config = ConfigDict(extra="forbid")

    env: str = "dev"
    synthetic_only: bool = True
    timezone: str = "Asia/Shanghai"
    audit_retention_days: int = Field(default=180, ge=180)  # 红线：不得低于 180 天

    @field_validator("audit_retention_days")
    @classmethod
    def _check_retention(cls, v: int) -> int:
        """留存低于 180 天直接拒绝启动，避免"配置一改就违规"。"""
        if v < 180:
            raise ValueError("audit_retention_days 不得小于 180")
        return v


class ServerCfg(BaseModel):
    """监听地址；MVP 默认只绑本机。"""

    model_config = ConfigDict(extra="forbid")

    host: str = "127.0.0.1"
    port: int = 8010


class StorageCfg(BaseModel):
    """SQLite 位置与 SQL 脚本目录。"""

    model_config = ConfigDict(extra="forbid")

    db_path: str = "./data/mvp.db"
    sql_dir: str = "./sql"


class ModelCfg(BaseModel):
    """OpenAI 兼容模型配置；缺少 key 时整体降级而不是报错退出。"""

    model_config = ConfigDict(extra="forbid")

    # remote = 调外部 OpenAI 兼容接口；local = 进程内加载 transformers 模型（ModelScope Studio 用）
    provider: Literal["remote", "local"] = "remote"
    local_model: str = "Qwen/Qwen2.5-0.5B-Instruct"
    local_device: str = "cpu"
    local_max_new_tokens: int = Field(default=512, ge=32, le=2048)

    base_url: str = ""
    api_key: str = ""
    model: str = ""
    embedding_model: str = ""
    # Bound remote model calls so malformed environment overrides cannot create
    # unbounded waits or retry storms.
    timeout_seconds: float = Field(default=20.0, gt=0, le=300)
    max_retries: int = Field(default=2, ge=0, le=5)
    temperature: float = 0.0
    # Qwen3 等思考型模型可用 "/no_think" 关闭思考链，本地小模型能快 2–3 倍
    disable_thinking: bool = False
    # 单次生成长度上限：0 表示不限制（Qwen3 思考链会占 token，限制过小会导致正文为空）
    max_tokens: int = Field(default=0, ge=0, le=8192)
    # Ollama 专用：true/false 控制是否输出思考过程；留空不发送（云端接口不认识该字段）
    think: bool | None = None
    # Ollama 常驻参数：数字 -1 表示不卸载；字符串需带单位（如 "24h"）
    keep_alive: str | int = ""

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, v: str) -> str:
        """SSRF 防护：只允许 http/https，禁止云元数据与链路本地地址。

        为什么不封所有内网：本项目支持本地 Ollama（127.0.0.1 / 局域网），
        真正危险的是云元数据地址与链路本地段，所以按“拒绝已知危险目标”来拦。
        """
        value = (v or "").strip()
        if not value:
            return value
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https"):
            raise ValueError("model.base_url 只允许 http/https")
        host = (parts.hostname or "").lower()
        if not host:
            raise ValueError("model.base_url 缺少主机名")
        blocked = {
            "169.254.169.254", "metadata.google.internal", "100.100.100.200",
            "169.254.170.2", "fd00:ec2::254",
        }
        if host in blocked:
            raise ValueError("model.base_url 不允许指向云元数据地址")
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            ip = None
        if ip is not None and (ip.is_link_local or ip.is_multicast or ip.is_unspecified):
            raise ValueError("model.base_url 禁止链路本地/组播/未指定地址")
        return value

    @property
    def chat_enabled(self) -> bool:
        """local 模式看模型名；remote 模式三项齐全才认为可用。"""
        if self.provider == "local":
            return bool(self.local_model)
        return bool(self.base_url and self.api_key and self.model)

    @property
    def embedding_enabled(self) -> bool:
        """向量检索需要单独的 embedding 模型名。"""
        return bool(self.base_url and self.api_key and self.embedding_model)


class RagCfg(BaseModel):
    """检索参数：分块、召回量、检索模式。"""

    model_config = ConfigDict(extra="forbid")

    chunk_size: int = Field(default=380, ge=80, le=2000)
    chunk_overlap: int = Field(default=60, ge=0, le=400)
    top_k: int = Field(default=5, ge=1, le=20)
    mode: str = "hybrid"  # fts / vector / hybrid
    max_scan: int = Field(default=500, ge=10, le=5000)  # 向量暴力扫描上限


class HarnessCfg(BaseModel):
    """Agent 循环的预算与超时。"""

    model_config = ConfigDict(extra="forbid")

    max_steps: int = Field(default=4, ge=1, le=8)
    tool_timeout_seconds: float = Field(default=8.0, gt=0)


class SecurityCfg(BaseModel):
    """登录态参数。"""

    model_config = ConfigDict(extra="forbid")

    session_hours: int = Field(default=12, ge=1, le=168)
    # 演示口令只能来自 SOLAR_DEMO_PASSWORD 环境变量，这里不再保留默认值


class ThresholdsCfg(BaseModel):
    """业务阈值：只放配置，代码里不写死；version 会随决策一起落库。"""

    model_config = ConfigDict(extra="forbid")

    version: str = "2026.11-v1"
    deviation_warn: float = Field(default=0.12, ge=0.0, le=1.0)
    deviation_alert: float = Field(default=0.20, ge=0.0, le=1.0)
    confidence_floor: float = Field(default=0.60, ge=0.0, le=1.0)
    review_sample_ratio: float = Field(default=0.20, ge=0.0, le=1.0)
    min_other_deviation: float = Field(default=0.03, ge=0.0, le=1.0)


class Settings(BaseModel):
    """配置树根节点；source_path 记录来源，便于 /health 回显。"""

    model_config = ConfigDict(extra="forbid")

    app: AppCfg = AppCfg()
    server: ServerCfg = ServerCfg()
    storage: StorageCfg = StorageCfg()
    model: ModelCfg = ModelCfg()
    rag: RagCfg = RagCfg()
    harness: HarnessCfg = HarnessCfg()
    thresholds: ThresholdsCfg = ThresholdsCfg()
    security: SecurityCfg = SecurityCfg()
    source_path: str = ""

    @property
    def threshold_version(self) -> str:
        """阈值版本取配置里的 version；缺失时退回文件修改时间，避免空值。"""
        if self.thresholds.version:
            return self.thresholds.version
        try:
            return str(int(Path(self.source_path).stat().st_mtime)) if self.source_path else "0"
        except OSError:
            return "0"


def _expand(value: Any) -> Any:
    """递归展开 ${VAR}；未设置的变量展开为空串。

    为什么是空串而不是保留占位符：config.yaml 里用 ${SOLAR_MODEL_*} 时，
    未配置的环境变量应当表示"该能力关闭"，若保留 "${...}" 字符串，
    chat_enabled 会把占位符误判成已配置，线上就会出现假启用。
    """
    if isinstance(value, str):
        return _ENV_PATTERN.sub(lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand(v) for v in value]
    return value


def load_settings(path: str | None = None) -> Settings:
    """读取并校验 config.yaml。

    入参：
        path: 配置文件路径；为空时读环境变量 SOLAR_MVP_CONFIG，再退回 ./config.yaml
    出参：Settings 实例，相对路径已解析为绝对路径
    失败行为：文件缺失或字段非法抛 AppError(CONFIG_INVALID)，由启动流程直接退出。
    """
    raw_path = path or os.environ.get("SOLAR_MVP_CONFIG", "config.yaml")
    cfg_path = Path(raw_path).expanduser().resolve()
    if not cfg_path.exists():
        raise AppError(ErrorCode.CONFIG_INVALID, 500, f"配置文件不存在: {cfg_path}")

    try:
        data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:  # YAML 语法错误必须给出可定位信息
        raise AppError(ErrorCode.CONFIG_INVALID, 500, f"YAML 解析失败: {exc}") from exc

    data = _expand(data)
    try:
        settings = Settings(**data)
    except Exception as exc:  # Pydantic 的校验信息保留，便于定位是哪个键
        raise AppError(ErrorCode.CONFIG_INVALID, 500, f"配置校验失败: {exc}") from exc

    # 相对路径按配置文件所在目录解析，避免"从别的目录启动就找不到库"
    base = cfg_path.parent
    if not Path(settings.storage.db_path).is_absolute():
        settings.storage.db_path = str((base / settings.storage.db_path).resolve())
    if not Path(settings.storage.sql_dir).is_absolute():
        settings.storage.sql_dir = str((base / settings.storage.sql_dir).resolve())
    settings.source_path = str(cfg_path)

    # 模型超时/重试允许用环境变量覆盖：本地 Ollama 慢，云上必须能单独调大超时
    if os.environ.get("SOLAR_MODEL_TIMEOUT"):
        try:
            timeout = float(os.environ["SOLAR_MODEL_TIMEOUT"])
        except ValueError as exc:
            raise AppError(ErrorCode.CONFIG_INVALID, 500, "SOLAR_MODEL_TIMEOUT 必须是数字") from exc
        if not 0 < timeout <= 300:
            raise AppError(ErrorCode.CONFIG_INVALID, 500, "SOLAR_MODEL_TIMEOUT 必须大于 0 且不超过 300 秒")
        settings.model.timeout_seconds = timeout
    if os.environ.get("SOLAR_MODEL_MAX_RETRIES"):
        try:
            retries = int(os.environ["SOLAR_MODEL_MAX_RETRIES"])
        except ValueError as exc:
            raise AppError(ErrorCode.CONFIG_INVALID, 500, "SOLAR_MODEL_MAX_RETRIES 必须是整数") from exc
        if not 0 <= retries <= 5:
            raise AppError(ErrorCode.CONFIG_INVALID, 500, "SOLAR_MODEL_MAX_RETRIES 必须在 0 到 5 之间")
        settings.model.max_retries = retries
    if os.environ.get("SOLAR_MODEL_NO_THINK"):
        settings.model.disable_thinking = os.environ["SOLAR_MODEL_NO_THINK"] == "1"
    return settings
