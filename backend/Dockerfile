FROM python:3.12-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app app
COPY backend/alembic alembic
COPY backend/alembic.ini .
RUN useradd --system --no-create-home mes
USER mes
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0"]

FROM base AS test
USER root
COPY backend/requirements-test.txt .
RUN pip install --no-cache-dir -r requirements-test.txt
COPY tests/backend tests/backend
USER mes
CMD ["sh", "-ec", "alembic upgrade head && alembic check && python -m pytest -p no:cacheprovider tests/backend"]

FROM base AS runtime
