# One image for the API (with the interface), the worker and the migration job.
FROM --platform=$BUILDPLATFORM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY web ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv
WORKDIR /srv
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-cache
COPY backend/agent agent
COPY backend/app app
COPY backend/blocks blocks
COPY backend/connect connect
COPY backend/data data
COPY backend/engine engine
COPY backend/migrations migrations
COPY backend/model model
COPY backend/packs packs
COPY backend/sim sim
COPY LICENSE NOTICE ./
COPY --from=web /web/dist web
ENV PATH=/srv/.venv/bin:$PATH PYTHONUNBUFFERED=1
RUN useradd --system --uid 10001 simulora
USER simulora
EXPOSE 8000
CMD ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8000"]
