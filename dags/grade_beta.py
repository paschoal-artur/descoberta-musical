"""Experimento manual paralelo ao campeonato diário; registra os resultados no MLflow."""
import os
import subprocess
from datetime import date
from pathlib import Path

import pendulum
from airflow.sdk import Param, dag, get_current_context, task


@dag(dag_id="grade_beta", schedule=None, start_date=pendulum.datetime(2026, 12, 5, tz="UTC"),
     catchup=False, max_active_runs=1, is_paused_upon_creation=False,
     params={"teste": Param(type="string", format="date"), "auditar_nomes": Param(False, type="boolean")},
     tags=["musica", "experimento", "mlflow"])
def grade_beta():
    @task
    def comparar():
        ctx = get_current_context()
        dia = date.fromisoformat(ctx["params"]["teste"])
        raiz = Path(os.environ["AIRFLOW_HOME"]).parent
        comando = [str(raiz/".venv-modelos/bin/python"), "-m", "src.modelos.grade_beta", str(dia),
                   "--rodada", ctx["run_id"]]
        if ctx["params"]["auditar_nomes"]:
            comando.append("--auditar-nomes")
        subprocess.run(comando, cwd=raiz, check=True, env=dict(os.environ, OPENBLAS_NUM_THREADS="1",
                       OMP_NUM_THREADS="1", MLFLOW_DISABLE_TELEMETRY="true"))

    comparar()


grade_beta()
