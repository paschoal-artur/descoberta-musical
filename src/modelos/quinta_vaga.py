"""Comparação pareada de zero, uma e duas vagas pela afinidade mínima com o trio.

MLFLOW_TRACKING_URI=http://127.0.0.1:5056 python -m src.modelos.quinta_vaga 2026-12-03 2026-12-07
"""
import argparse
import hashlib
import json
import os
from datetime import date, timedelta
from tempfile import TemporaryDirectory

import duckdb
import joblib
import mlflow
import numpy as np

from src.modelos import pipeline as p
from src.modelos.recomendador import preparar_modelo, ranking

EXPERIMENTO = "Descoberta musical · Distribuição do Top 5"
REGRAS = {"soma": 0, "quinta_vaga": 1, "quarta_e_quinta": 2}
PARES = np.triu_indices(5, k=1)


def avaliar_dia(modelo, perfis):
    medidas = {regra: {"acertos": 0, "listas_um_lider": 0, "similaridade_media_lista": 0.0} for regra in REGRAS}
    catalogos = {regra: set() for regra in REGRAS}
    comparacao = dict(ouvintes=len(perfis), so_quinta_acertou=0, so_quarta_e_quinta_acertou=0)
    for sementes, conhecidos, novidades in perfis:
        hits = {}
        for regra, vagas in REGRAS.items():
            itens, extras = ranking(modelo, sementes, conhecidos, vagas_trio=vagas)
            hits[regra] = not novidades.isdisjoint(itens)
            cont = medidas[regra]
            cont["acertos"] += hits[regra]
            pesos = modelo["similaridade"][np.ix_(sementes, itens)]
            lideres = pesos.argmax(axis=0)
            cont["listas_um_lider"] += int(not extras.any() and np.all(lideres == lideres[0]))
            # Dez pares de sugestões. Menor média indica públicos mais distintos entre si.
            cont["similaridade_media_lista"] += float(modelo["similaridade"][itens[PARES[0]], itens[PARES[1]]].mean())
            catalogos[regra].update(itens)
        comparacao["so_quinta_acertou"] += int(hits["quinta_vaga"] and not hits["quarta_e_quinta"])
        comparacao["so_quarta_e_quinta_acertou"] += int(hits["quarta_e_quinta"] and not hits["quinta_vaga"])
    for regra, cont in medidas.items():
        cont["similaridade_media_lista"] /= len(perfis)
        cont.update(ouvintes=len(perfis), hit_rate_5=cont["acertos"] / len(perfis),
                    taxa_listas_um_lider=cont["listas_um_lider"] / len(perfis),
                    artistas_recomendados=len(catalogos[regra]),
                    cobertura_catalogo=len(catalogos[regra]) / len(modelo["ids"]))
    return {**medidas, "pareado": comparacao}


def executar(inicio, fim):
    if inicio < p.VALIDACAO or fim < inicio:
        raise ValueError("O intervalo precisa começar após o treino e conter pelo menos um dia.")
    uri = os.environ.get("MLFLOW_TRACKING_URI")
    if not uri:
        raise ValueError("Informe o servidor de destino em MLFLOW_TRACKING_URI.")
    mlflow.set_tracking_uri(uri)
    dias = [inicio + timedelta(days=i) for i in range((fim - inicio).days + 1)]
    selecao = json.loads((p.MODELOS / "selecao.json").read_text())
    binario = p.MODELOS / selecao["arquivo"]
    if p.sha256(binario) != selecao["sha256"] or selecao["metodo"] != "cosseno":
        raise ValueError("O experimento exige o binário oficial de cosseno verificado.")
    modelo = preparar_modelo(joblib.load(binario))
    # O banco do teste oficial contém o histórico congelado usado para publicar o modelo.
    banco = p.banco_aprovado(p.TESTE)
    fontes = {"treino_sha256": p.sha256(banco), "modelo_sha256": selecao["sha256"], "manifestos": {}}
    for dia in dias:
        if not p.banco_aprovado(dia).is_file():
            raise FileNotFoundError(f"Falta a base aprovada de {dia}")
        fontes["manifestos"][str(dia)] = p.sha256(p.DADOS / "diario" / str(dia) / "manifesto.json")
    assinatura = hashlib.sha256(json.dumps(fontes, sort_keys=True).encode()).hexdigest()
    experimento = mlflow.set_experiment(EXPERIMENTO)
    filtro = f"tags.fontes = '{assinatura}' and tags.protocolo = '1' and attributes.status = 'FINISHED'"
    anteriores = mlflow.MlflowClient().search_runs([experimento.experiment_id], filtro, max_results=1)
    if anteriores:
        return anteriores[0].info.run_id

    with TemporaryDirectory() as tmp, duckdb.connect(str(banco), read_only=True,
            config={"threads": "2", "memory_limit": "768MB", "temp_directory": tmp}) as db:
        base, usuarios, contagens, presenca = p.ler_treino(db)
        del presenca
        if base["ids"] != modelo["ids"] or not np.array_equal(base["comum"], modelo["comum"]):
            raise ValueError("O banco de perfis difere do treino do modelo oficial.")
        with mlflow.start_run(run_name=f"{inicio} a {fim} · comparação pareada",
                              tags={"fontes": assinatura, "protocolo": "1"}) as rodada:
            mlflow.log_params(dict(modelo_sha256=selecao["sha256"], corte_treino=selecao["corte_utc"],
                                   inicio=str(inicio), fim=str(fim), catalogo=len(base["ids"]),
                                   perfil="três favoritos e conhecidos do treino oficial congelado",
                                   criterio_vagas="maior afinidade mínima positiva; desempate por soma e ordem do catálogo"))
            mlflow.log_dict(fontes, "fontes.json")
            relatorio = {}
            for dia in dias:
                perfis = p.montar_avaliacao(db, dia, base, usuarios, contagens)
                res = avaliar_dia(modelo, perfis)
                del perfis
                etapa = "referencia" if dia == p.VALIDACAO else "avaliacao_posterior"
                for regra in REGRAS:
                    with mlflow.start_run(run_name=f"{dia} · {regra}", nested=True,
                                          tags={"data": str(dia), "etapa": etapa, "ranking": regra}):
                        mlflow.log_params(dict(dia=str(dia), ranking=regra, vagas_trio=REGRAS[regra], modelo_sha256=selecao["sha256"]))
                        mlflow.log_metrics(res[regra])
                relatorio[str(dia)] = res
                print(dia, json.dumps(res), flush=True)
            mlflow.log_dict(relatorio, "comparacao_por_dia.json")
            posteriores = [relatorio[str(d)] for d in dias if d > p.VALIDACAO]
            if posteriores:
                total = sum(r["pareado"]["ouvintes"] for r in posteriores)
                mlflow.log_metric("ouvintes_dia_posteriores", total)
                for regra in REGRAS:
                    mlflow.log_metrics({
                        f"{regra}_hit_rate_5_posterior": sum(r[regra]["acertos"] for r in posteriores) / total,
                        f"{regra}_similaridade_media_lista": sum(r[regra]["similaridade_media_lista"] * r[regra]["ouvintes"] for r in posteriores) / total,
                        f"{regra}_taxa_um_lider_posterior": sum(r[regra]["listas_um_lider"] for r in posteriores) / total,
                    })
                mlflow.log_metrics({k: sum(r["pareado"][k] for r in posteriores)
                                    for k in ("so_quinta_acertou", "so_quarta_e_quinta_acertou")})
            return rodada.info.run_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inicio", type=date.fromisoformat)
    parser.add_argument("fim", type=date.fromisoformat)
    args = parser.parse_args()
    print(executar(args.inicio, args.fim))
