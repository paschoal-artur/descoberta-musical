"""Compara as recomendações por nome e MBID com a mesma verdade de teste em MBIDs."""
import argparse
import json
import os
from datetime import date, timedelta

import duckdb
import joblib
import mlflow

from src.modelos import pipeline as p
from src.modelos.recomendador import preparar_modelo, ranking, vagas_publicadas


def comparar_dias(db, dias, variantes):
    # Uma sugestão por nome só ocupa uma vaga válida se identificar um único artista do catálogo novo.
    novo = variantes["mbid"][0]
    por_mbid = {v: i for i, v in enumerate(novo["ids"])}
    por_nome = {}
    for i, nome in enumerate(novo["nomes"]):
        chave = nome.lower()
        por_nome[chave] = i if chave not in por_nome else -1
    traducao = {nome: i for nome, i in por_nome.items() if i >= 0}
    # Também aceita uma grafia alternativa inequívoca de um único artista observada no treino.
    for nome, mbid in db.execute("select artista, ids[1] from creditos_por_nome where len(ids)=1").fetchall():
        if nome not in por_nome and mbid in por_mbid:
            traducao[nome] = por_mbid[mbid]
    indices_antigos = [traducao.get(nome, -1) for nome in variantes["nome"][0]["ids"]]
    totais = {"nome": 0, "mbid": 0, "avaliacoes": 0}
    relatorio = {}
    for dia in dias:
        grupos = {}
        for chave, (modelo, usuarios, contagens) in variantes.items():
            db.execute(f"create or replace temp view catalogo as select * from catalogo_{chave}")
            grupos[chave] = p.montar_avaliacao(db, dia, modelo, usuarios, contagens, por_ouvinte=True)
        comuns = grupos["nome"].keys() & grupos["mbid"].keys()
        if not comuns:
            raise ValueError(f"Nenhum ouvinte comparável em {dia}")
        metricas = {chave: dict(ouvintes_elegiveis=len(grupo), ouvintes_pareados=len(comuns), acertos=0)
                    for chave, grupo in grupos.items()}
        for ouvinte in comuns:
            novidades = grupos["mbid"][ouvinte][2]
            for chave, (modelo, _, _) in variantes.items():
                top, conhecidos, _ = grupos[chave][ouvinte]
                recs, _ = ranking(modelo, top, conhecidos, vagas_trio=vagas_publicadas(modelo))
                if chave == "nome":
                    recs = [indices_antigos[i] for i in recs]
                metricas[chave]["acertos"] += not novidades.isdisjoint(recs)
        for chave, medidas in metricas.items():
            medidas["hit_rate_5"] = medidas["acertos"] / len(comuns)
            with mlflow.start_run(run_name=f"{dia} · {chave}", nested=True):
                mlflow.log_params(dict(dia=str(dia), identidade_artista=chave, alvo="mbid"))
                mlflow.log_metrics(medidas)
            totais[chave] += medidas["acertos"]
        totais["avaliacoes"] += len(comuns)
        relatorio[str(dia)] = metricas
        print(dia, metricas, flush=True)
    return relatorio, totais


def executar(fim):
    if fim < p.TESTE:
        raise ValueError("O período deve incluir pelo menos o primeiro dia posterior à validação.")
    dias = [p.TESTE + timedelta(days=i) for i in range((fim - p.TESTE).days + 1)]
    for dia in dias:
        p.banco_aprovado(dia)
    selecao = json.loads((p.MODELOS / "selecao.json").read_text())
    arquivo = p.MODELOS / selecao["arquivo"]
    if p.sha256(arquivo) != selecao["sha256"]:
        raise ValueError("Hash do modelo oficial divergente")
    oficial = preparar_modelo(joblib.load(arquivo))
    variantes = {}
    banco = p.banco_aprovado(p.TESTE)
    mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
    mlflow.set_experiment("Descoberta musical · Créditos de artistas")
    with duckdb.connect(str(banco), read_only=True, config={"threads": "2", "memory_limit": "900MB"}) as db:
        for chave in ("nome", "mbid"):
            base, usuarios, contagens, presenca = p.ler_treino(db, usar_mbids=chave == "mbid")
            modelo = p.ajustar(base, presenca, "cosseno")
            if chave == "nome" and (modelo["ids"] != oficial["ids"] or (modelo["comum"] != oficial["comum"]).any()):
                raise ValueError("O treino por nome não reproduz o modelo de referência.")
            db.execute(f"alter table catalogo rename to catalogo_{chave}")
            variantes[chave] = (modelo, usuarios, contagens)
        with mlflow.start_run(run_name=f"{dias[0]} a {dias[-1]} · nome e MBID") as run:
            mlflow.log_params(dict(corte_treino=str(p.VALIDACAO), metodo="cosseno", vagas_trio=vagas_publicadas(oficial),
                                   referencia_sha256=selecao["sha256"], banco_sha256=p.sha256(banco), nomes_sha256=p.sha256(p.NOMES_MBID),
                                   protocolo="mesmos ouvintes e novidades do catálogo MBID; cada vaga aceita um artista"))
            mlflow.log_dict({str(d): p.sha256(p.DADOS / "diario" / str(d) / "manifesto.json") for d in dias},
                            "manifestos.json")
            relatorio, totais = comparar_dias(db, dias, variantes)
            mlflow.log_dict(relatorio, "comparacao_por_dia.json")
            mlflow.log_metrics(dict(avaliacoes=totais["avaliacoes"], acertos_nome=totais["nome"],
                                    acertos_mbid=totais["mbid"], hit_rate_5_nome=totais["nome"]/totais["avaliacoes"],
                                    hit_rate_5_mbid=totais["mbid"]/totais["avaliacoes"]))
            return run.info.run_id


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("fim", type=date.fromisoformat)
    print(executar(args.parse_args().fim))
