"""Compara modelos diariamente após a publicação dos dados pelo fluxo de coleta."""
import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pendulum
from airflow.sdk import PokeReturnValue, dag, get_current_context, task
from airflow.timetables.trigger import CronTriggerTimetable

INICIO_SERIE = date(2026, 11, 29)
PRIMEIRO_TESTE = date(2026, 12, 4)
JANELA_DIAS = 7


def executar(script, *args):
    raiz = Path(os.environ["AIRFLOW_HOME"]).parent
    subprocess.run([sys.executable, str(raiz / "src/dados" / script), *args], cwd=raiz, check=True)


def avisar_falha(contexto):
    ti = contexto.get("task_instance")
    executar("alertas.py", "falha", contexto["dag"].dag_id, contexto["run_id"],
             getattr(ti, "task_id", "consulte o painel"))


def reenviar_pendencias(contexto):
    executar("alertas.py", "reenviar")


def janela_pronta(raiz, teste):
    processados = raiz / "dados/processados"
    validacao = teste - timedelta(days=1)
    inicio = max(INICIO_SERIE, validacao - timedelta(days=JANELA_DIAS))
    if inicio < PRIMEIRO_TESTE:
        if not (processados / f"de-{INICIO_SERIE}-ate-{PRIMEIRO_TESTE}-exclusivo/manifesto.json").is_file():
            return False
        dia = min(validacao, PRIMEIRO_TESTE)
    else:
        dia = inicio
    while dia <= teste:
        if not (processados / "diario" / str(dia) / "manifesto.json").is_file():
            return False
        pasta_dbt = processados / "dbt" / str(dia)
        referencia = pasta_dbt / "atual.json"
        if not referencia.is_file():
            return False
        try:
            ref = json.loads(referencia.read_text())
        except (OSError, ValueError):
            return False
        banco = ref.get("banco")
        if ref.get("dia") != str(dia) or not isinstance(banco, str) or not banco:
            return False
        if not (pasta_dbt / banco).is_file():
            return False
        dia += timedelta(days=1)
    return True


@dag(dag_id="treino_diario", schedule=CronTriggerTimetable("0 9 * * *", timezone="UTC"),
     start_date=pendulum.datetime(2026, 12, 5, 9, tz="UTC"), catchup=True,
     is_paused_upon_creation=False, max_active_runs=1,
     on_failure_callback=avisar_falha, on_success_callback=reenviar_pendencias,
     tags=["musica", "modelagem", "mlflow"])
def treino_diario():
    @task.sensor(mode="reschedule", poke_interval=60, timeout=24 * 3600)
    def aguardar_dados():
        ctx = get_current_context()
        instante = ctx.get("data_interval_end") or ctx["dag_run"].run_after
        teste = instante.date() - timedelta(days=1)
        raiz = Path(os.environ["AIRFLOW_HOME"]).parent
        return PokeReturnValue(is_done=janela_pronta(raiz, teste), xcom_value=str(teste))

    @task(retries=2, retry_delay=timedelta(minutes=5))
    def treinar_comparar_e_testar(teste):
        raiz = Path(os.environ["AIRFLOW_HOME"]).parent
        ambiente = dict(os.environ, OPENBLAS_NUM_THREADS="2", OMP_NUM_THREADS="2",
                        MKL_NUM_THREADS="2", MLFLOW_DISABLE_TELEMETRY="true")
        subprocess.run([str(raiz / ".venv-modelos/bin/python"), "-m", "src.modelos.diario", teste,
                        "--rodada", get_current_context()["run_id"]], cwd=raiz, env=ambiente, check=True)

    treinar_comparar_e_testar(aguardar_dados())


treino_diario()
