"""Exercita as DAGs reais, o modelo do MLflow e a API a partir do contêiner airflow."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import UUID

from mlflow import MlflowClient
from src.modelos import diario, pipeline

AIRFLOW = "http://127.0.0.1:" + os.getenv("AIRFLOW_LOCAL_PORTA", "8780")
SERVICO = "http://servico:8765"


def consultar(url, dados=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    corpo = json.dumps(dados).encode() if dados is not None else None
    with urlopen(Request(url, data=corpo, headers=headers), timeout=30) as resposta:
        return json.load(resposta)


def executar_dag(dag, dia, token):
    agora = datetime.now(timezone.utc)
    corte = datetime.combine(dia + timedelta(days=1), diario.HORA, tzinfo=timezone.utc).isoformat()
    url = f"{AIRFLOW}/api/v2/dags/{dag}/dagRuns"
    run = consultar(url, {"dag_run_id": "ensaio__" + agora.strftime("%Y%m%dT%H%M%S%f"),
                          "logical_date": agora.isoformat(), "data_interval_start": corte,
                          "data_interval_end": corte}, token)
    id_run = run["dag_run_id"]
    print(f"{dag} · {id_run}", flush=True)
    rota = f"{url}/{id_run}"
    estados_anteriores = None
    while True:
        tarefas = consultar(f"{rota}/taskInstances", token=token)["task_instances"]
        estados = {t["task_id"]: t["state"] for t in tarefas}
        if estados != estados_anteriores:
            print(dag, estados, flush=True)
            estados_anteriores = estados
        if run["state"] not in ("queued", "running"):
            break
        time.sleep(10)
        run = consultar(rota, token=token)
    esperadas = ({"aguardar_dados", "treinar_comparar_e_testar"} if dag == "treino_diario" else
                 {"baixar_lotes", "preparar_parquet", "transformar_e_testar", "publicar_tabelas", "avaliar_modelo"})
    exigidos = dict.fromkeys(esperadas, "success")
    if dag == "coleta_listenbrainz" and dia not in (pipeline.VALIDACAO, pipeline.TESTE):
        exigidos["avaliar_modelo"] = "skipped"
    if run["state"] != "success" or estados != exigidos:
        raise RuntimeError(f"Confira as tarefas de {dag}, execução {id_run}")
    return id_run


def conferir_campeao(dia, treino):
    cliente = MlflowClient(tracking_uri=os.environ["MLFLOW_TRACKING_URI"])
    exp = cliente.get_experiment_by_name(diario.EXPERIMENTO)
    if exp is None:
        raise RuntimeError(f"Experimento diário ausente no MLflow: {diario.EXPERIMENTO}")
    _, manifestos = diario.fontes(dia)
    assinatura = hashlib.sha256(json.dumps(manifestos, sort_keys=True).encode()).hexdigest()
    filtro = (f"tags.data_teste = '{dia}' and tags.dados_sha256 = '{assinatura}' "
              f"and tags.protocolo = '{diario.PROTOCOLO}' and tags.nomes_sha256 = '{pipeline.sha256(pipeline.NOMES_MBID)}' "
              "and tags.etapa = 'campeonato' and attributes.status = 'FINISHED'")
    runs = cliente.search_runs([exp.experiment_id], filtro)
    if not runs:
        raise RuntimeError("O MLflow ainda não registrou um campeonato concluído para esses dados.")
    run = next((r for r in runs if r.data.tags.get("execucao_airflow") == treino), runs[0])
    rid = run.info.run_id
    filhos = cliente.search_runs([exp.experiment_id], f"tags.mlflow.parentRunId = '{rid}' and attributes.status = 'FINISHED'")
    taxas = {r.data.params["metodo"]: r.data.metrics["hit_rate_5"] for r in filhos}
    if set(taxas) != set(pipeline.METODOS):
        raise RuntimeError("A comparação de validação no MLflow está incompleta.")
    p = run.data.params
    print(f"MLflow experimento {exp.experiment_id}, run {rid}, origem {run.data.tags.get('execucao_airflow')}")
    print("Validação:", taxas, "· campeão:", p["campeao"], "· teste:", run.data.metrics["teste_hit_rate_5"])
    if p["promovido_api"] != "sim":
        raise RuntimeError("Campeão não promovido: " + p["motivo_promocao"])
    with tempfile.TemporaryDirectory() as tmp:
        binario = Path(cliente.download_artifacts(rid, "modelo/campeao.joblib", tmp))
        if pipeline.sha256(binario) != p["sha256"]:
            raise RuntimeError("O binário baixado do MLflow diverge do SHA registrado.")
    saude = consultar(SERVICO + "/saude")
    print("API:", saude, flush=True)
    if (saude["versao"] != p["sha256"][:12] or saude["dia_teste"] != str(dia) or
            saude["origem"] != "diario" or saude["identidade_artista"] != "mbid" or saude["metodo"] != p["campeao"]):
        raise RuntimeError("A API está servindo outra publicação.")
    if saude["artistas"] != int(p["catalogo"]) or saude["criterio_catalogo"] != "todos_do_treino" or saude["calculo_afinidade"] != "sob_demanda":
        raise RuntimeError("Catálogo ou cálculo servido diverge do campeonato com todos os artistas do treino.")
    return saude["versao"]


def ensaiar(dia):
    if dia < pipeline.TESTE or dia >= datetime.now(timezone.utc).date():
        raise ValueError("Use um dia de teste UTC encerrado a partir de 04/12/2026.")
    senha = subprocess.check_output(["bin/airflow-local", "senha"], text=True).strip()
    token = consultar(AIRFLOW + "/auth/token", {"username": "dupla", "password": senha})["access_token"]
    coleta = executar_dag("coleta_listenbrainz", dia, token)
    pasta = pipeline.DADOS / "dbt" / str(dia)
    ref = json.loads((pasta / "atual.json").read_text())
    testes = [r for r in json.loads((pasta / ref["testes"]).read_text())["results"] if r["unique_id"].startswith("test.")]
    if ref.get("execucao_airflow") != coleta or not testes or any(r["status"] != "pass" for r in testes):
        raise RuntimeError("O banco publicado não corresponde à coleta aprovada neste ensaio.")
    print(f"dbt · {len(testes)} testes aprovados · {ref['banco']}", flush=True)
    treino = executar_dag("treino_diario", dia, token)
    versao = conferir_campeao(dia, treino)
    trio = []
    for busca, nome in (("Taylor Swift", "Taylor Swift"), ("Slipknot", "Slipknot"), ("scott travis", "Travis Scott")):
        itens = consultar(SERVICO + "/artistas?" + urlencode({"q": busca}))
        trio.append(next(a["id"] for a in itens if a["nome"] == nome))
    resposta = consultar(SERVICO + "/recomendacoes", {"artistas": trio})
    ids = {str(UUID(a["id"])) for a in resposta["sugestoes"]}
    if len(ids) != 5 or len(resposta["sugestoes"]) != 5 or ids.intersection(trio) or resposta["versao"] != versao:
        raise RuntimeError("Resposta incompatível com o contrato de cinco recomendações do modelo servido.")
    print("Top 5:", [a["nome"] for a in resposta["sugestoes"]])
    try:
        consultar(SERVICO + "/recomendacoes", {"artistas": [trio[0], trio[0], trio[2]]})
    except HTTPError as erro:
        if erro.code != 422:
            raise
    else:
        raise RuntimeError("A API aceitou uma seleção duplicada.")
    print("Ensaio concluído · DAGs, dbt, MLflow, SHA-256 e API verificados.", flush=True)


if __name__ == "__main__":
    try:
        dia_teste = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else datetime.now(timezone.utc).date() - timedelta(days=1)
        ensaiar(dia_teste)
    except (HTTPError, RuntimeError, OSError, ValueError) as erro:
        print(f"Ensaio interrompido · {erro}", flush=True)
        sys.exit(1)
