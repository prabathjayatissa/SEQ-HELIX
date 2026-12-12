# syntax=docker/dockerfile:1.7
# SEQ-HELIX — single-image build (API + bundled web UI + engines).
# Multi-arch: docker buildx build --platform linux/amd64,linux/arm64 ...

# ------------------------------------------------------------------ web build
FROM node:20-bookworm-slim AS web
WORKDIR /src/apps/web
COPY apps/web/package.json apps/web/package-lock.json* ./
RUN npm install --no-audit --no-fund
COPY apps/web/ ./
RUN npm run build

# ------------------------------------------------------------------ python deps
FROM python:3.12-slim-bookworm AS pybuild
ENV DEBIAN_FRONTEND=noninteractive \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential automake libtool pkg-config \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY pyproject.toml README.md ./
COPY services ./services
# parasail has no aarch64 Linux wheel; it is compiled here for the target arch.
RUN pip wheel --wheel-dir /wheels .

# ------------------------------------------------------------------ runtime
FROM python:3.12-slim-bookworm
ARG TARGETARCH
ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SEQAL_DATA_DIR=/data \
    SEQAL_ENGINE_PATH="" \
    SEQAL_HOST=0.0.0.0 \
    SEQAL_PORT=8010
RUN apt-get update \
 && apt-get install -y --no-install-recommends mafft libstdc++6 curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*
# Pin MUSCLE v5.3 per architecture (upstream release binaries).
RUN set -eux; \
    case "${TARGETARCH:-$(dpkg --print-architecture)}" in \
      amd64) asset="muscle-linux-x86.v5.3" ;; \
      arm64) asset="muscle-aarch64.v5.3" ;; \
      *) echo "unsupported arch: ${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    curl -fsSL -o /usr/local/bin/muscle \
      "https://github.com/rcedgar/muscle/releases/download/v5.3/${asset}"; \
    chmod 0755 /usr/local/bin/muscle; \
    muscle -version

WORKDIR /app
COPY --from=pybuild /wheels /wheels
RUN pip install /wheels/*.whl && rm -rf /wheels
COPY --from=web /src/apps/web/dist ./apps/web/dist
COPY data/examples ./data/examples
COPY LICENSE NOTICE ./

RUN useradd --system --uid 10001 --create-home seqal \
 && mkdir -p /data && chown -R seqal:seqal /data /app
USER seqal

EXPOSE 8010
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8010/api/v1/health', timeout=4)"

CMD ["python", "-m", "seqal.cli", "serve", "--host", "0.0.0.0", "--port", "8010"]
