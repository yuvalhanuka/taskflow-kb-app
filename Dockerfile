FROM python:3.13.9-slim

COPY --from=ghcr.io/astral-sh/uv:0.9.18 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY config.yaml main.py ./
COPY src ./src
COPY services ./services
COPY api ./api
COPY web ./web
COPY data/seed ./data/seed

EXPOSE 8000
CMD ["python", "main.py"]
