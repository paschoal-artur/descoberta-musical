FROM node:24-bookworm-slim AS interface
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 dupla
FROM base AS airflow
RUN apt-get update && apt-get install -y --no-install-recommends util-linux \
    && rm -rf /var/lib/apt/lists/*
COPY config/*txt config/
RUN python -m venv .venv && .venv/bin/pip install --no-cache-dir \
    -c config/airflow-constraints-3.12.txt -r config/requirements-coleta.txt
RUN python -m venv .venv-dbt && .venv-dbt/bin/pip install --no-cache-dir -r config/requirements-dbt.txt
RUN python -m venv .venv-modelos && .venv-modelos/bin/pip install --no-cache-dir -r config/requirements-modelos.txt
COPY src/ src/
COPY --chown=dupla:dupla modelos/ modelos/
COPY resultados/ resultados-base/
RUN mkdir -p resultados && chown dupla:dupla resultados

COPY config/ config/
COPY dbt/ dbt/
COPY bin/ bin/
COPY dags/ dags/
COPY tests/ tests/
RUN mkdir -p .airflow dados/brutos dados/processados modelos/diario modelos/mlflow/artefatos mlruns \
    && chown -R dupla:dupla .airflow dados modelos mlruns \
    && chmod 700 .airflow \
    && chmod 755 bin/airflow-local
USER dupla
CMD ["/app/bin/airflow-local", "iniciar"]

FROM base AS servico
COPY config/requirements-servico.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements-servico.txt
COPY src/ src/
COPY --chown=dupla:dupla modelos/ modelos/
COPY resultados/ resultados-base/
RUN mkdir -p resultados && chown dupla:dupla resultados

COPY config/nomes-exibicao.csv config/nomes-exibicao.csv
COPY --from=interface /web/dist frontend/dist
USER dupla
CMD ["uvicorn", "src.servico.app:app", "--host", "0.0.0.0", "--port", "8765"]
