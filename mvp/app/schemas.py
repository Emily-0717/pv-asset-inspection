# -*- coding: utf-8 -*-
"""请求/响应模型：入参在这里收口，业务层不再做类型判断。"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DocIn(BaseModel):
    """知识文档入库参数。"""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=2, max_length=120)
    content: str = Field(min_length=20, max_length=20000)
    doc_type: Literal["manual", "case", "sop", "faq", "regulation"] = "manual"
    source: str = Field(default="manual", max_length=120)
    version: str = Field(default="v1", max_length=32)
    synthetic: bool = True


class WikiNodeIn(BaseModel):
    """知识图谱节点；kind 限定枚举，避免出现"随手写个类型"。"""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["cause", "evidence", "action", "metric", "component", "role"] = "cause"
    label: str = Field(min_length=2, max_length=60)
    summary: str = Field(default="", max_length=500)
    props: dict[str, Any] = Field(default_factory=dict)


class WikiEdgeIn(BaseModel):
    """知识图谱边；src/dst 使用 node_id。"""

    model_config = ConfigDict(extra="forbid")

    src_id: str
    dst_id: str
    relation: Literal["suggests", "requires", "mitigates", "caused_by", "measured_by"] = "suggests"
    weight: float = Field(default=1.0, ge=0.0, le=5.0)
    evidence_id: str | None = None


class AskIn(BaseModel):
    """Agent 问答入参。"""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=2, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=10)
    use_wiki: bool = True


class TriageIn(BaseModel):
    """分流建议入参；只能给建议，不落最终结论。"""

    model_config = ConfigDict(extra="forbid")

    unit_code: str = Field(min_length=1, max_length=40)
    actual_kwh: float = Field(ge=0)
    theoretical_kwh: float = Field(gt=0)
    irradiance: float = Field(ge=0, default=700)
    alarms: list[str] = Field(default_factory=list)
    days_since_cleaning: int | None = Field(default=None, ge=0)
    shading_logged: bool = False
    data_quality_ok: bool = True


class UserIn(BaseModel):
    """创建用户；role 必须是 ROLE_POLICY 中已登记角色。"""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=40)
    role: str = Field(min_length=3, max_length=40)


class UserPatchIn(BaseModel):
    """调整角色或状态；变更前后都写审计。"""

    model_config = ConfigDict(extra="forbid")

    role: str | None = None
    status: Literal["active", "disabled"] | None = None


class LoginIn(BaseModel):
    """登录入参；用户名与口令都不回显在日志里。"""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=2, max_length=40)
    password: str = Field(min_length=4, max_length=128)


class TenantIn(BaseModel):
    """租户创建（仅平台管理员）。"""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=60)
    plan: Literal["trial", "standard", "enterprise"] = "trial"


class AssetIn(BaseModel):
    """资产台账节点；parent_id 为空表示站点根节点。"""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["site", "unit", "string", "inverter"]
    label: str = Field(min_length=1, max_length=60)
    parent_id: str | None = None
    unit_code: str | None = Field(default=None, max_length=40)
    capacity_kw: float | None = Field(default=None, ge=0)


class InspectionIn(BaseModel):
    """创建巡检任务（计划态）。items 只放检查项名称，结果在提交时填。"""

    model_config = ConfigDict(extra="forbid")

    asset_id: str
    scheduled_at: str = Field(min_length=4, max_length=40)
    items: list[str] = Field(min_length=1, max_length=30)

    @field_validator("items")
    @classmethod
    def _validate_items(cls, value: list[str]) -> list[str]:
        """检查项名称去除首尾空白，拒绝空项、过长项和重复项。"""
        cleaned = [item.strip() for item in value]
        if any(not item or len(item) > 60 for item in cleaned):
            raise ValueError("检查项名称须为 1–60 个字符")
        if len(cleaned) != len(set(cleaned)):
            raise ValueError("检查项名称不能重复")
        return cleaned


class ItemResult(BaseModel):
    """单个检查项结果；result=issue 时会自动生成缺陷。"""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60)
    result: Literal["ok", "issue"] = "ok"
    severity: Literal["low", "medium", "high"] = "medium"
    note: str = Field(default="", max_length=300)


class InspectionSubmitIn(BaseModel):
    """提交巡检结果；提交后任务不可再改，缺陷进入 open。"""

    model_config = ConfigDict(extra="forbid")

    results: list[ItemResult] = Field(min_length=1, max_length=30)


class DefectCloseIn(BaseModel):
    """消缺；必须写说明，证据编号可选但建议填。"""

    model_config = ConfigDict(extra="forbid")

    note: str = Field(min_length=2, max_length=300)
    evidence_id: str | None = Field(default=None, max_length=60)


class DecisionIn(BaseModel):
    """落库版分流请求；与 /triage/advise 同参，区别是会产生待确认结论。"""

    model_config = ConfigDict(extra="forbid")

    unit_code: str = Field(min_length=1, max_length=40)
    actual_kwh: float = Field(ge=0)
    theoretical_kwh: float = Field(gt=0)
    irradiance: float = Field(default=700, ge=0)
    alarms: list[str] = Field(default_factory=list)
    days_since_cleaning: int | None = Field(default=None, ge=0)
    shading_logged: bool = False
    data_quality_ok: bool = True


class SafetyIn(BaseModel):
    """安全审查结论；block 时结论只能停在"仅供人工参考"。"""

    model_config = ConfigDict(extra="forbid")

    result: Literal["pass", "block"]
    note: str = Field(min_length=2, max_length=300)


class ConfirmIn(BaseModel):
    """人工确认；reject 会终止该结论，不允许再次确认。"""

    model_config = ConfigDict(extra="forbid")

    action: Literal["confirm", "reject"]
    note: str = Field(min_length=2, max_length=300)


class ExportIn(BaseModel):
    """导出只读建议草稿；格式目前只支持 markdown。"""

    model_config = ConfigDict(extra="forbid")

    format: Literal["md"] = "md"
