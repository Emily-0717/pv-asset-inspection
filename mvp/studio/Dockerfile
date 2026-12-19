# ModelScope Studio（Docker 类型）镜像
# 构建上下文 = dist/studio 目录（由 scripts/build_studio.py 生成）
FROM python:3.12.16-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SOLAR_MVP_CONFIG=/app/config.yaml \
    PORT=7860

WORKDIR /app

# curl 用于健康检查；git 供个别模型依赖使用
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && apt-get install -y --no-install-recommends curl git \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-studio.txt ./
# 先单独装 CPU 版 torch（--extra-index-url 会让 pip 从 PyPI 选 CUDA 版，镜像暴涨到数 GB）
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.16.0 \
 && pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt -r requirements-studio.txt

COPY . .

EXPOSE 7860

# 模型权重必须预先放入 /app/models/Qwen2.5-0.5B-Instruct；运行时不联网下载
CMD ["python", "app.py"]
