# 晨曦光伏 · 知识增强分流 MVP —— 单容器部署
# 基础镜像用 Ubuntu 24.04 而不是 Debian slim：截至 2026-12-20，Debian 的 perl 尚未修复
# CVE-2026-151128 / CVE-2026-151129（perl-base 为 Essential 包，无法安全移除），
# Ubuntu 24.04 已在 perl 5.38.2-3.2ubuntu0.9 修复；镜像仍按 digest 固定。
FROM ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HOST=0.0.0.0 \
    PORT=8080 \
    SOLAR_MVP_CONFIG=/app/config.yaml

WORKDIR /app

# Refresh OS security updates (this is what pulls the fixed perl into the image),
# then install Python 3.12 from the distro and isolate app dependencies in a venv.
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && apt-get install -y --no-install-recommends \
      ca-certificates python3 python3-venv passwd \
 && rm -rf /var/lib/apt/lists/*

RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# 依赖单独一层，代码改动不会触发重装
COPY . .
RUN test -s requirements.lock \
 && pip install --require-hashes -r requirements.lock

# SQLite 落在容器内 ./data；要持久化就挂卷到 /app/data
RUN useradd --create-home --uid 10001 app \
 && mkdir -p /app/data \
 && chown -R app:app /app

USER app

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/health')" || exit 1

CMD ["python", "run.py"]
