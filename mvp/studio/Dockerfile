# ModelScope Studio（Docker 类型）镜像
# 构建上下文 = dist/studio 目录（由 scripts/build_studio.py 生成）
# 与 Runtime 一样使用 Ubuntu 24.04：Debian slim 的 perl 存在未修复的 Critical CVE。
FROM ubuntu:24.04@sha256:6a06111c3b0a8600feadb270aec771dc239bf407b25625f93f44ab00e11f4d3c

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SOLAR_MVP_CONFIG=/app/config.yaml \
    PORT=7860

WORKDIR /app

# curl 用于健康检查；git 供个别模型依赖使用
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl git python3 python3-venv passwd \
 && rm -rf /var/lib/apt/lists/*

RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt requirements-studio.txt ./
# 先单独装 CPU 版 torch（--extra-index-url 会让 pip 从 PyPI 选 CUDA 版，镜像暴涨到数 GB）
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.16.0 \
 && pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt -r requirements-studio.txt

COPY . .

RUN useradd --create-home --uid 10001 app \
 && mkdir -p /app/data /app/models \
 && chown -R app:app /app

USER app

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:7860/health')" || exit 1

# 模型权重必须预先放入 /app/models/Qwen2.5-0.5B-Instruct；运行时不联网下载
CMD ["python", "app.py"]
