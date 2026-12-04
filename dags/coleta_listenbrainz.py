"""Fluxo local da dupla. O relatório de recorrência é sempre o de 03/12."""
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pendulum
from airflow.sdk import dag, get_current_context, task
from airflow.timetables.trigger import CronTriggerTimetable


def executar(etapa, fim):
    raiz = Path(os.environ["AIRFLOW_HOME"]).parent
    subprocess.run([sys.executable, str(raiz / "src/dados/coleta.py"), etapa, "--fim-exclusivo", fim],
                   cwd=raiz, check=True)


@dag(dag_id="coleta_listenbrainz", schedule=CronTriggerTimetable("0 9 * * *", timezone="UTC"),
     start_date=pendulum.datetime(2026, 12, 4, 10, tz="UTC"), catchup=False,
     end_date=pendulum.datetime(2026, 12, 10, 23, tz="UTC"),
     is_paused_upon_creation=False, max_active_runs=1,
     default_args={"retries": 3, "retry_delay": timedelta(minutes=15)},
     tags=["musica", "coleta"])
def coleta_listenbrainz():
    @task
    def baixar_lotes():
        contexto = get_current_context()
        # A data lógica fixa a janela inclusive numa nova tentativa após a meia-noite.
        dia = contexto.get("data_interval_end") or contexto["dag_run"].run_after
        limite = min(dia.date(), datetime.now(timezone.utc).date(), date(2026, 12, 5))
        fim = contexto["dag_run"].conf.get("fim_exclusivo", limite.isoformat())
        if not date(2026, 12, 4) <= date.fromisoformat(fim) <= limite:
            raise ValueError("Escolha o fim exclusivo de uma janela já encerrada do estudo")
        executar("baixar", fim)
        return fim

    @task
    def preparar_parquet(fim):
        # Preserva o retrato da validação mesmo se a primeira execução for em 05/12.
        executar("organizar", "2026-12-04")
        if fim != "2026-12-04":
            executar("organizar", fim)
        return fim

    @task
    def contar_recorrencia(fim):
        executar("medir", fim)

    contar_recorrencia(preparar_parquet(baixar_lotes()))


coleta_listenbrainz()
