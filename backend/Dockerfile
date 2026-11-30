FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY pyproject.toml ./
COPY app ./app
RUN pip install .

COPY alembic.ini docker-entrypoint.sh ./
COPY alembic ./alembic

RUN useradd --create-home --uid 10001 mayak
USER mayak

EXPOSE 8000
CMD ["./docker-entrypoint.sh"]
