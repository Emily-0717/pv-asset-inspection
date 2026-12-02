# -*- coding: utf-8 -*-
"""95% 口径的离线评测：固定样本、固定分母、输出混淆矩阵。

为什么单独一个脚本：验收条件是"限发与设备故障/积灰遮挡区分准确率 95%"，
但没有标注样本、没有分母定义，这个数字就无法复核。这里把三件事固定下来：
    1) 样本集（scripts/eval_cases.json，24 条合成标注）
    2) 分母（全部标注样本，含 none 正常样本，不排除误报）
    3) 判定规则（规则链路 top-1 候选，与线上 /triage/advise 同一实现）

用法：
    python scripts/evaluate.py            # 打印报告
    python scripts/evaluate.py --json     # 机读输出
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from app.config import load_settings  # noqa: E402
from app.db import connect, init_schema  # noqa: E402
from app.services.triage import advise  # noqa: E402
from bootstrap import seed_users, seed_wiki  # noqa: E402

LABELS = ["dust", "curtailment", "shading", "data_quality", "other", "none"]


def predict(conn, settings, case: dict) -> str:
    """用与线上一致的规则链路预测 top-1；无候选视为 none。"""
    result = advise(
        conn, settings, "t_solar",
        unit_code=case["unit_code"], actual_kwh=case["actual_kwh"],
        theoretical_kwh=case["theoretical_kwh"], irradiance=case["irradiance"],
        alarms=case["alarms"], days_since_cleaning=case["days_since_cleaning"],
        shading_logged=case["shading_logged"], data_quality_ok=case["data_quality_ok"],
    )
    cands = result["candidates"]
    return cands[0]["type"] if cands else "none"


def main() -> int:
    """跑完评测并打印报告；准确率低于 0.9 时以退出码 2 提醒（不是 CI 断言）。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true", help="只输出 JSON")
    args = parser.parse_args()

    cases = json.loads((ROOT / "scripts" / "eval_cases.json").read_text(encoding="utf-8"))
    tmp = Path(tempfile.mkdtemp(prefix="solar_eval_"))
    cfg = tmp / "config.yaml"
    cfg.write_text(
        json.dumps({
            "app": {"env": "test", "synthetic_only": True},
            "storage": {"db_path": str(tmp / "eval.db"), "sql_dir": str(ROOT / "app" / "sql")},
            "model": {"base_url": "", "api_key": "", "model": "", "embedding_model": ""},
            "rag": {"mode": "fts"},
        }),
        encoding="utf-8",
    )
    settings = load_settings(str(cfg))
    init_schema(settings)
    conn = connect(settings.storage.db_path)
    seed_users(conn)
    seed_wiki(conn)  # 只为让证据列有内容；预测不依赖证据

    confusion = {a: {b: 0 for b in LABELS} for a in LABELS}
    rows = []
    for case in cases:
        pred = predict(conn, settings, case)
        confusion[case["label"]][pred] += 1
        rows.append((case["id"], case["label"], pred, case["label"] == pred))

    total = len(cases)
    correct = sum(1 for *_, ok in rows if ok)
    accuracy = correct / total if total else 0.0

    per_class = {}
    for label in LABELS:
        tp = confusion[label][label]
        support = sum(confusion[label].values())
        predicted = sum(confusion[other][label] for other in LABELS)
        precision = tp / predicted if predicted else 0.0
        recall = tp / support if support else 0.0
        per_class[label] = {"support": support, "precision": round(precision, 3),
                            "recall": round(recall, 3)}

    # 误报率只对"正常样本"有意义：预测成任何异常的比例
    normal_support = sum(confusion["none"].values())
    false_alarm = sum(confusion["none"][l] for l in LABELS if l != "none")
    fpr = false_alarm / normal_support if normal_support else 0.0

    report = {
        "threshold_version": settings.threshold_version,
        "samples": total,
        "correct": correct,
        "accuracy": round(accuracy, 4),
        "false_positive_rate": round(fpr, 4),
        "per_class": per_class,
        "confusion": confusion,
        "denominator": "全部 24 条标注样本（含 2 条正常），不排除误报、不剔除难例",
    }

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("# 分流规则离线评测\n")
        print(f"- 样本：{total} 条（合成标注）")
        print(f"- 分母：{report['denominator']}")
        print(f"- 阈值版本：{report['threshold_version']}")
        print(f"- **Top-1 准确率：{accuracy:.1%}**（{correct}/{total}）")
        print(f"- 正常样本误报率：{fpr:.1%}（{false_alarm}/{normal_support}）\n")
        print("| 类别 | 样本 | 精确率 | 召回率 |")
        print("|---|---:|---:|---:|")
        for label in LABELS:
            m = per_class[label]
            print(f"| {label} | {m['support']} | {m['precision']:.1%} | {m['recall']:.1%} |")
        print("\n| 真值 \\ 预测 | " + " | ".join(LABELS) + " |")
        print("|---|" + "---:|" * len(LABELS))
        for a in LABELS:
            print(f"| {a} | " + " | ".join(str(confusion[a][b]) for b in LABELS) + " |")

    return 0 if accuracy >= 0.9 else 2


if __name__ == "__main__":
    raise SystemExit(main())
