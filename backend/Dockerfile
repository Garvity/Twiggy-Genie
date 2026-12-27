FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/backend/.venv/bin:$PATH"

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY backend/pyproject.toml backend/uv.lock /app/backend/
WORKDIR /app/backend
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/alembic.ini /app/backend/alembic.ini
COPY backend/alembic /app/backend/alembic
COPY backend/app /app/backend/app
COPY backend/scripts /app/backend/scripts
COPY backend/evals /app/backend/evals
COPY data /app/data

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && python -m scripts.seed && python -m scripts.setup_agent_db && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
