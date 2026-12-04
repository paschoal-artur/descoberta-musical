FROM python:3.12-slim-bookworm

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends util-linux \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 dupla
COPY config/ /app/config/
RUN python -m venv /app/.venv \
    && /app/.venv/bin/pip install --no-cache-dir \
        -c config/airflow-constraints-3.12.txt -r config/requirements-coleta.txt
RUN python -m venv /app/.venv-dbt \
    && /app/.venv-dbt/bin/pip install --no-cache-dir -r config/requirements-dbt.txt
COPY dbt/ dbt/
COPY bin/ bin/
COPY dags/ dags/
COPY src/dados/ src/dados/
RUN mkdir -p .airflow dados/brutos dados/processados resultados \
    && chown dupla:dupla .airflow dados/brutos dados/processados resultados \
    && chmod 700 .airflow
USER dupla
CMD ["/app/bin/airflow-local", "iniciar"]
