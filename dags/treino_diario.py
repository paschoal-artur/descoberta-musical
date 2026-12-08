"""Compara modelos diariamente após a publicação dos dados pelo fluxo de coleta."""
import os
import subprocess
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow.sdk import PokeReturnValue, dag, get_current_context, task
from airflow.timetables.trigger import CronTriggerTimetable


@dag(dag_id="treino_diario", schedule=CronTriggerTimetable("0 9 * * *", timezone="UTC"),
     start_date=pendulum.datetime(2026, 12, 5, 9, tz="UTC"), catchup=True,
     is_paused_upon_creation=False, max_active_runs=1, tags=["musica", "modelagem", "mlflow"])
def treino_diario():
    @task.sensor(mode="reschedule", poke_interval=60, timeout=24 * 3600)
    def aguardar_dados():
        ctx = get_current_context()
        instante = ctx.get("data_interval_end") or ctx["dag_run"].run_after
        teste = instante.date() - timedelta(days=1)
        dados = Path(os.environ["AIRFLOW_HOME"]).parent / "dados/processados/dbt"
        prontos = all((dados / str(teste - timedelta(days=n)) / "atual.json").is_file() for n in (0, 1))
        return PokeReturnValue(is_done=prontos, xcom_value=str(teste))

    @task(retries=2, retry_delay=timedelta(minutes=5))
    def treinar_comparar_e_testar(teste):
        raiz = Path(os.environ["AIRFLOW_HOME"]).parent
        ambiente = dict(os.environ, OPENBLAS_NUM_THREADS="2", OMP_NUM_THREADS="2",
                        MKL_NUM_THREADS="2", MLFLOW_DISABLE_TELEMETRY="true")
        subprocess.run([str(raiz / ".venv-modelos/bin/python"), "-m", "src.modelos.diario", teste,
                        "--rodada", get_current_context()["run_id"]], cwd=raiz, env=ambiente, check=True)

    treinar_comparar_e_testar(aguardar_dados())


treino_diario()
