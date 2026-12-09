"""Constrói e testa as mesmas tabelas dbt para os cortes oficial e diário."""
import json
import os
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path


def arquivos_da_particao(pasta, fim):
    manifesto = json.loads((pasta / "manifesto.json").read_text())
    if manifesto["fim_exclusivo"] != str(fim) or not manifesto["lotes"]:
        raise ValueError(f"Manifesto inválido para {pasta}")
    return [str(pasta / lote.get("arquivo", f"{lote['lote']}.parquet")) for lote in manifesto["lotes"]]


def construir_banco(pasta, particao, arquivos_treino, **cortes):
    manifesto = json.loads((particao / "manifesto.json").read_text())
    dia = date.fromisoformat(particao.name)
    if (manifesto["inicio"] != str(dia) or manifesto["fim_exclusivo"] != str(dia + timedelta(days=1))
            or not manifesto["lotes"]):
        raise ValueError(f"Manifesto incompatível com a partição {particao}")
    variaveis = dict(dia_coleta=str(dia), arquivos_treino=arquivos_treino,
                     arquivos_dia=arquivos_da_particao(particao, dia + timedelta(days=1)),
                     escutas_no_manifesto=sum(l["escutas"] for l in manifesto["lotes"]), **cortes)
    raiz = Path(__file__).resolve().parents[2]
    projeto = raiz / "dbt"
    banco = pasta / "musica.duckdb"
    ambiente = dict(os.environ, DBT_SEND_ANONYMOUS_USAGE_STATS="false",
                    DBT_LOG_PATH=str(pasta / "logs"), DBT_TARGET_PATH=str(pasta / "target"),
                    BANCO_DBT=str(banco))
    dbt = raiz / ".venv-dbt/bin/dbt"
    executavel = str(dbt) if dbt.is_file() else (shutil.which("dbt") or str(dbt))
    subprocess.run([executavel, "build", "--project-dir", str(projeto),
                    "--profiles-dir", str(projeto), "--vars", json.dumps(variaveis)],
                   cwd=pasta, env=ambiente, check=True)
    return banco
