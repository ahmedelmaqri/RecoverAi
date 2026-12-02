FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && \
    apt-get install -y --no-install-recommends curl && \
    rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md* ./

RUN pip install --no-cache-dir .[dev]

COPY . .

EXPOSE 8000

ENV PYTHONUNBUFFERED=1
ENV APP_ENV=dev

# Migrations + seeds + admin initial (idempotents), puis démarrage de l'API.
CMD ["sh", "-c", "python -m app.database.bootstrap && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"]
