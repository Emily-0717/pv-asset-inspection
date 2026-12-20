# -*- coding: utf-8 -*-
"""把 MVP 打包成可直接上传 ModelScope Studio（Docker 类型）的目录。

为什么不直接上传 mvp/：Studio 要求入口是 app.py、端口 7860，
且构建上下文里不能带 .venv/data 等本地文件；这里做一次干净拷贝。
"""
from __future__ import annotations

import shutil
from pathlib import Path

MVP = Path(__file__).resolve().parents[1]
STUDIO = MVP / "studio"
OUT = MVP / "dist" / "studio"


def copy_tree(src: Path, dst: Path) -> None:
    shutil.copytree(
        src, dst,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", "data", ".pytest_cache"),
    )


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    copy_tree(MVP / "app", OUT / "app")
    # Optional: bundle only a pre-staged, locally reviewed model directory.
    models_dir = MVP / "models"
    if models_dir.is_dir():
        copy_tree(models_dir, OUT / "models")
    else:
        print("warning: mvp/models/ not found; local model inference will remain disabled until model files are supplied")
    (OUT / "data").mkdir(exist_ok=True)
    (OUT / "data" / ".gitkeep").write_text("", encoding="utf-8")

    for name in ["requirements.txt"]:
        shutil.copy2(MVP / name, OUT / name)
    for name in ["app.py", "Dockerfile", "requirements-studio.txt"]:
        shutil.copy2(STUDIO / name, OUT / name)
    shutil.copy2(STUDIO / "config.studio.yaml", OUT / "config.yaml")

    total = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"studio bundle: {OUT}")
    print(f"files: {sum(1 for p in OUT.rglob('*') if p.is_file())}, size: {total / 1024 / 1024:.1f} MB")
    print("next: 新建 Docker 类型创空间，上传该目录内容（端口 7860）")


if __name__ == "__main__":
    main()
