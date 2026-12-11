# -*- coding: utf-8 -*-
"""人效与成本指标定义（T/R/C），全部标注当前采集状态。

为什么指标写死在代码里：这是"口径"，不是业务数据；口径变更应当走评审与版本，
而不是让某个人在库里改一行。数值一律从 events/metrics 表回填，未回填即 pending_collection。
"""
from __future__ import annotations

from typing import Any

# 12 项指标：编码、名称、分子、分母、时间窗、来源、责任人
METRICS: list[dict[str, str]] = [
    {"code": "T1", "name": "发现到登记", "numerator": "已登记事件数", "denominator": "发现事件数",
     "window": "发现时刻起 24h", "source": "值班记录 / 事件台账", "owner": "数据工程师"},
    {"code": "T2", "name": "登记到分流完成", "numerator": "完成分流数", "denominator": "已登记数",
     "window": "登记起 8 工作小时", "source": "系统 decisions", "owner": "数据工程师"},
    {"code": "T3", "name": "分流到人工确认", "numerator": "确认数", "denominator": "分流数",
     "window": "分流起 24h", "source": "系统 decisions", "owner": "资产经理"},
    {"code": "T4", "name": "确认到交接闭环", "numerator": "闭环数", "denominator": "确认数",
     "window": "确认起 3 工作日", "source": "工单 / 交接记录", "owner": "清洗调度"},
    {"code": "R1", "name": "结论被否决返工", "numerator": "被否决候选数", "denominator": "候选总数",
     "window": "单事件", "source": "decisions + audit", "owner": "资产经理"},
    {"code": "R2", "name": "证据缺失返工", "numerator": "needs_evidence 次数", "denominator": "分流次数",
     "window": "单事件", "source": "decisions", "owner": "巡检员"},
    {"code": "R3", "name": "交接退回", "numerator": "退回次数", "denominator": "交接次数",
     "window": "单事件", "source": "交接记录", "owner": "清洗调度"},
    {"code": "R4", "name": "口径争议重算", "numerator": "重算次数", "denominator": "结论数",
     "window": "单事件", "source": "audit", "owner": "财务经理"},
    {"code": "C1", "name": "单次复核耗时", "numerator": "复核工时合计", "denominator": "复核单数",
     "window": "单事件", "source": "工时记录", "owner": "安全专员"},
    {"code": "C2", "name": "复核覆盖", "numerator": "被复核结论数", "denominator": "结论总数",
     "window": "单事件", "source": "audit", "owner": "安全专员"},
    {"code": "C3", "name": "错误分流成本", "numerator": "误判工时+无效出车成本", "denominator": "事件数",
     "window": "单事件", "source": "工单 / 财务口径", "owner": "财务经理"},
    {"code": "C4", "name": "审计追溯耗时", "numerator": "追溯工时", "denominator": "追溯请求数",
     "window": "单事件", "source": "审计查询记录", "owner": "安全专员"},
]


def summary() -> dict[str, Any]:
    """返回指标口径与采集状态。

    当前没有任何样本回填，所以状态一律 pending_collection；
    这不是"没做"，而是明确告诉使用者：基线尚未采集，不得进验收。
    """
    items = [
        {**m, "status": "pending_collection", "value": None, "unit": ""}
        for m in METRICS
    ]
    return {
        "items": items,
        "collected": 0,
        "total": len(items),
        "note": "全部指标待按最近一次事件样本回填；未回填前不得进入验收或对外引用。",
    }
