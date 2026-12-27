# One image for the API, the worker and the migration job.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv
WORKDIR /srv
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-cache
COPY backend/agent agent
COPY backend/app app
COPY backend/migrations migrations
COPY backend/packs packs
COPY backend/sim sim
COPY LICENSE NOTICE ./
ENV PATH=/srv/.venv/bin:$PATH PYTHONUNBUFFERED=1
RUN useradd --system --uid 10001 orsimul
USER orsimul
EXPOSE 8000
CMD ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8000"]
