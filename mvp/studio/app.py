# -*- coding: utf-8 -*-
"""ModelScope Studio 入口：监听 0.0.0.0:7860（平台唯一允许的端口）。"""
import os

import uvicorn

from app.main import create_app

app = create_app()

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "7860")), log_level="info")
