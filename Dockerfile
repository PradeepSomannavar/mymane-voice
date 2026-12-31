# Stage 1: Build the React + Vite dashboard bundle
FROM node:22-alpine AS web-builder
WORKDIR /build
RUN corepack enable && corepack prepare pnpm@9.15.9 --activate
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json apps/web/package.json
RUN pnpm install --frozen-lockfile --filter web...
COPY apps/web apps/web
RUN pnpm --filter web build

# Stage 2: Lean Python 3.12 runtime for both API and LiveKit Voice Agent
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_SYSTEM_PYTHON=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1 \
    MYMANE_VOICE_ISOLATOR_MODE=agent

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.6.14 /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
ENV PATH="/app/.venv/bin:${PATH}"

COPY apps ./apps
COPY packages ./packages
COPY scripts ./scripts
COPY --from=web-builder /build/apps/web/dist ./apps/web/dist

# Pre-download pinned ONNX primary-speaker isolator weights + Silero VAD into the image
# so container restarts and incoming calls start with zero network/model cold-start delay.
RUN python scripts/voice_isolator_setup.py \
    && python -c "from livekit.plugins import silero; silero.VAD.load()"

RUN mkdir -p /app/recordings
EXPOSE 5173
CMD ["uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--port", "5173", "--proxy-headers", "--forwarded-allow-ips", "*"]
