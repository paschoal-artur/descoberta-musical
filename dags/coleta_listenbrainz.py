"""Coleta diária do dia UTC encerrado, testes de dados e publicação para a dupla."""
import logging
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pendulum
from airflow.sdk.exceptions import AirflowSkipException
from airflow.sdk import dag, get_current_context, task
from airflow.timetables.trigger import CronTriggerTimetable


def executar(script, *args):
    raiz = Path(os.environ["AIRFLOW_HOME"]).parent
    subprocess.run([sys.executable, str(raiz / "src/dados" / script), *args], cwd=raiz, check=True)


def avisar_falha(contexto):
    ti = contexto.get("task_instance")
    executar("alertas.py", "falha", contexto["dag"].dag_id, contexto["run_id"],
             getattr(ti, "task_id", "consulte o painel"))


def reenviar_pendencias(contexto):
    executar("alertas.py", "reenviar")


@dag(dag_id="coleta_listenbrainz", schedule=CronTriggerTimetable("0 9 * * *", timezone="UTC"),
     start_date=pendulum.datetime(2026, 12, 4, 9, tz="UTC"),
     catchup=True, is_paused_upon_creation=False, max_active_runs=1,
     on_failure_callback=avisar_falha, on_success_callback=reenviar_pendencias,
     tags=["musica", "coleta", "dbt", "modelagem"])
def coleta_listenbrainz():
    @task(retries=3, retry_delay=timedelta(minutes=15))
    def baixar_lotes():
        contexto = get_current_context()
        instante = contexto.get("data_interval_end") or contexto["dag_run"].run_after
        limite = min(instante.date(), datetime.now(timezone.utc).date())
        fim = contexto["dag_run"].conf.get("fim_exclusivo", limite.isoformat())
        if not date(2026, 12, 4) <= date.fromisoformat(fim) <= limite:
            raise ValueError("Escolha o fim exclusivo de um dia UTC já encerrado da coleta")
        executar("coleta.py", "baixar", "--fim-exclusivo", fim)
        return fim

    @task
    def preparar_parquet(fim):
        executar("coleta.py", "organizar-dia", "--fim-exclusivo", fim)
        return fim

    @task(retries=0)
    def transformar_e_testar(fim):
        versao = uuid4().hex
        executar("transformar.py", "construir", fim, versao)
        return {"fim": fim, "versao": versao}

    @task
    def publicar_tabelas(candidato):
        executar("transformar.py", "publicar", candidato["fim"], candidato["versao"],
                 "--execucao", get_current_context()["run_id"])
        raiz = Path(os.environ["AIRFLOW_HOME"]).parent
        hist = subprocess.run([sys.executable, "-m", "src.dados.historico"], cwd=raiz,
                              check=False, capture_output=True, text=True)
        if hist.returncode != 0:
            logging.warning("Falha ao atualizar historico-coleta.md (código %s): %s",
                            hist.returncode, (hist.stderr or hist.stdout).strip())
        return candidato["fim"]

    @task
    def avaliar_modelo(fim):
        dia = date.fromisoformat(fim) - timedelta(days=1)
        fases = {date(2026, 12, 3): "validar", date(2026, 12, 4): "testar"}
        if dia not in fases:
            raise AirflowSkipException(f"Coleta diária publicada. {dia} está fora do experimento.")
        raiz = Path(os.environ["AIRFLOW_HOME"]).parent
        ambiente = dict(os.environ, OPENBLAS_NUM_THREADS="2", OMP_NUM_THREADS="2",
                        MKL_NUM_THREADS="2", MLFLOW_DISABLE_TELEMETRY="true")
        subprocess.run([str(raiz / ".venv-modelos/bin/python"), "-m", "src.modelos.pipeline", fases[dia]],
                       cwd=raiz, env=ambiente, check=True)

    avaliar_modelo(publicar_tabelas(transformar_e_testar(preparar_parquet(baixar_lotes()))))


coleta_listenbrainz()
