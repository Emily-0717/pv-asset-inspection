# -*- coding: utf-8 -*-
"""进程内本地模型网关：用 transformers 直接加载小模型，不依赖外部接口。

为什么需要：ModelScope Studio 的容器里跑不了 Ollama 服务，但可以
`pip install torch/transformers` 后把 0.5B~1.5B 模型加载进进程；
这样“数据不出域”成立，代价是首次加载慢、CPU 推理慢。

接口与 ModelGateway 保持一致（chat/warmup），上层 Harness 无感知。
"""
from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from typing import Any

from ..errors import AppError, ErrorCode


class LocalGateway:
    """本地模型网关：懒加载 + 线程池推理，避免阻塞事件循环。"""

    def __init__(self, settings: Any) -> None:
        self.cfg = settings.model
        self._tokenizer: Any = None
        self._model: Any = None

    def _ensure_loaded(self) -> None:
        """加载分词器与模型；只做一次，失败直接抛错不吞。"""
        if self._model is not None:
            return
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer
        except ImportError as exc:  # 没装依赖时给出明确指引
            raise AppError(
                ErrorCode.MODEL_DISABLED, 503,
                "本地模型依赖未安装，请先 pip install -r requirements-studio.txt",
            ) from exc
        # nosec B615: _resolve_path returns a local directory and local_files_only forbids Hub downloads.
        self._tokenizer = AutoTokenizer.from_pretrained(self._resolve_path(), trust_remote_code=False, local_files_only=True)  # nosec B615
        self._model = AutoModelForCausalLM.from_pretrained(
            self._resolve_path(), torch_dtype="auto", trust_remote_code=False, use_safetensors=True, local_files_only=True,  # nosec B615
        )
        self._model.to(self.cfg.local_device)
        self._model.eval()

    def _resolve_path(self) -> str:
        """优先用本地目录；只有显式开启 allow_model_download 时才从 ModelScope 拉取。

        默认不联网下载（供应链安全）；Studio 演示在 config 里打开开关，
        且始终 trust_remote_code=False、use_safetensors=True。
        """
        model_path = Path(self.cfg.local_model).expanduser().resolve()
        if model_path.is_dir():
            return str(model_path)
        if not self.cfg.allow_model_download:
            raise AppError(
                ErrorCode.MODEL_DISABLED, 503,
                "本地模型目录不存在；请先离线准备模型，或在 config 中开启 model.allow_model_download",
            )
        try:
            from modelscope import snapshot_download

            cache = os.environ.get("MODELSCOPE_CACHE", "/app/.cache/modelscope")
            return snapshot_download(self.cfg.local_model, cache_dir=cache)
        except Exception as exc:  # 下载失败不静默，转人工看日志
            raise AppError(
                ErrorCode.MODEL_DISABLED, 503,
                "模型下载失败，请检查网络或改为离线预置（model.allow_model_download=false）",
            ) from exc

    def _generate(self, messages: list[dict[str, str]]) -> str:
        """同步生成：套 chat 模板 → 生成 → 去掉输入部分。"""
        import torch

        self._ensure_loaded()
        text = self._tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
        inputs = self._tokenizer([text], return_tensors="pt").to(self.cfg.local_device)
        with torch.no_grad():
            output = self._model.generate(
                **inputs,
                max_new_tokens=self.cfg.local_max_new_tokens,
                do_sample=self.cfg.temperature > 0,
                temperature=max(self.cfg.temperature, 0.01),
                pad_token_id=self._tokenizer.eos_token_id,
            )
        generated = output[0][inputs["input_ids"].shape[1]:]
        return self._tokenizer.decode(generated, skip_special_tokens=True).strip()

    async def chat(self, messages: list[dict[str, str]]) -> str:
        """异步包装：推理放线程池，返回纯文本；空结果按不合规处理。"""
        loop = asyncio.get_running_loop()
        answer = await loop.run_in_executor(None, self._generate, messages)
        if not answer:
            raise AppError(ErrorCode.MODEL_INVALID_OUTPUT, 502, "本地模型返回空内容")
        return answer

    async def warmup(self) -> int:
        """预热：只加载权重，不生成；返回耗时毫秒。"""
        loop = asyncio.get_running_loop()
        started = time.perf_counter()
        await loop.run_in_executor(None, self._ensure_loaded)
        return int((time.perf_counter() - started) * 1000)
