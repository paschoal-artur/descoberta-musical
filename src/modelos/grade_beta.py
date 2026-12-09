"""Busca temporal de beta e auditoria opcional dos nomes. Nenhuma etapa promove modelos."""
import argparse
import hashlib
import json
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

import duckdb
import joblib
import mlflow
import numpy as np

from src.dados.banco_treino import construir_banco
from src.dados.lotes import trava
from src.modelos import diario, pipeline as p
from src.modelos.recomendador import BETA_ASSIMETRICO, VAGAS_TRIO, compactar_modelo, ranking, selecionar_trio, vagas_publicadas

EXPERIMENTO = "Descoberta musical · Grade temporal de beta"
BETAS = (0.1, 0.2, 0.3, 0.4, 0.5)


def ordenacoes(indice, fatores, trio, vistos):
    comuns = indice.comuns(trio)
    livres = np.ones(comuns.shape[1], dtype=bool)
    livres[vistos] = False
    livres[trio] = False
    ativos = livres & comuns.any(axis=0)
    # Reproduz o desempate por popularidade inclusive quando todas as afinidades são zero.
    ativos[np.flatnonzero(livres)[:5]] = True
    colunas = np.flatnonzero(ativos)
    pares = comuns[:, colunas].astype(np.float32)
    disponiveis = np.ones(len(colunas), dtype=bool)
    saidas = {}
    for beta, (semente, candidato) in fatores.items():
        notas = pares / (semente[trio, None] * candidato[colunas])
        pos, _ = selecionar_trio(notas, disponiveis, 5, VAGAS_TRIO)
        saidas[beta] = colunas[pos]
    return saidas


def validar(base, perfis):
    publico = base["publico"].astype(np.float32)
    raiz = base["indice"].normas
    fatores = {b: (raiz, raiz) if b == 0.5 else (publico ** (1-b), publico ** b) for b in BETAS}
    acertos = Counter()
    unicos = {b: set() for b in BETAS}

    def prever(perfil):
        trio, vistos, novos = perfil
        listas = ordenacoes(base["indice"], fatores, trio, vistos)
        return listas, novos

    with ThreadPoolExecutor(max_workers=2) as grupo:
        for listas, novos in grupo.map(prever, perfis):
            for b, top in listas.items():
                acertos[b] += not novos.isdisjoint(top)
                unicos[b].update(top)
    return {b: dict(ouvintes=len(perfis), acertos=acertos[b], hit_rate_5=acertos[b]/len(perfis),
                    artistas_recomendados=len(unicos[b]), cobertura_catalogo=len(unicos[b])/len(publico))
            for b in BETAS}


def priorizar_nomes(modelo, perfis, digest):
    # A interface conhece só o trio. O histórico inteiro é excluído apenas na métrica offline.
    trios = Counter(tuple(int(i) for i in perfil[0]) for perfil in perfis)
    faltam = np.equal(modelo["ids"], modelo["nomes"])
    total = Counter()
    exemplo = {}
    com_codigo = 0
    vagas = vagas_publicadas(modelo)

    def prever(trio):
        return ranking(modelo, trio, vagas_trio=vagas)[0]

    with ThreadPoolExecutor(max_workers=2) as grupo:
        for trio, top in zip(trios, grupo.map(prever, trios)):
            indices = top[faltam[top]]
            peso = trios[trio]
            if len(indices):
                com_codigo += peso
            for i in indices:
                total[i] += peso
                exemplo.setdefault(i, trio)
    ids = modelo["ids"]
    registros = [dict(mbid=ids[i], vagas=total[i], trio=[ids[j] for j in exemplo[i]])
                 for i in sorted(total, key=lambda i: (-total[i], ids[i]))]
    return dict(sha256=digest, metodo=modelo["metodo"], perfis=len(perfis), trios_distintos=len(trios),
                vagas=len(perfis)*5, vagas_com_codigo=sum(total.values()), perfis_com_codigo=com_codigo,
                criterio="top 5 da API antes do enriquecimento, ponderado por ocorrências do trio",
                prioridades=registros)


def comparar(db, validacao, teste, auditar):
    base, usuarios, contagens, _ = p.ler_treino(db, validacao, usar_mbids=True, catalogo_completo=True)
    perfis = p.montar_avaliacao(db, validacao, base, usuarios, contagens, hora_previsao=diario.HORA)
    medidas = validar(base, perfis)
    melhor = max(BETAS, key=lambda b: (medidas[b]["acertos"], b == BETA_ASSIMETRICO, -b))
    mlflow.log_params(dict(beta_selecionado=melhor, catalogo=len(base["ids"]), vagas_trio=VAGAS_TRIO))
    for b, metricas in medidas.items():
        with mlflow.start_run(run_name=f"{validacao} · beta {b:.1f}", nested=True,
                              tags={"etapa":"validacao", "selecionado":str(b == melhor).lower()}):
            mlflow.log_params(dict(beta=b, validacao=str(validacao), catalogo=len(base["ids"]), vagas_trio=VAGAS_TRIO))
            mlflow.log_metrics(metricas)
    del perfis
    modelo = dict(base, metodo="cosseno" if melhor == 0.5 else "cosseno_assimetrico",
                  indice=base["indice"].com_beta(melhor))
    perfis = p.montar_avaliacao(db, teste, base, usuarios, contagens, hora_previsao=diario.HORA)
    metricas = p.avaliar(modelo, perfis, vagas_trio=VAGAS_TRIO)
    mlflow.log_metrics({"validacao_hit_rate_5":medidas[melhor]["hit_rate_5"],
                        **{f"teste_{k}":v for k,v in metricas.items()}})
    mlflow.log_dict(dict(validacao=medidas, beta_selecionado=melhor, teste=metricas), "comparacao.json")
    with tempfile.TemporaryDirectory() as local:
        binario = Path(local) / "candidato.joblib"
        joblib.dump(compactar_modelo(modelo), binario, compress=3)
        mlflow.log_param("sha256_candidato", p.sha256(binario))
        mlflow.log_artifact(str(binario), "modelo_experimental")
    if auditar:
        pasta = p.MODELOS / "diario"
        ref = json.loads((pasta/"atual.json").read_text())
        binario = pasta/ref["arquivo"]
        if ref["dia_teste"] != str(teste) or p.sha256(binario) != ref["sha256"]:
            raise ValueError("A auditoria de nomes exige o campeão publicado da mesma data e assinatura.")
        servido = joblib.load(binario)
        if servido["ids"] != base["ids"]:
            raise ValueError("Catálogos diferentes entre a grade e o modelo publicado.")
        auditoria = priorizar_nomes(servido, perfis, ref["sha256"])
        mlflow.log_param("sha256_api_auditada", ref["sha256"])
        mlflow.log_dict(auditoria, "prioridades-nomes.json")
    print(f"Beta escolhido {melhor}, teste {metricas}", flush=True)


def executar(teste, auditar=False, rodada=None):
    validacao = teste - diario.DIA
    arquivos, manifestos = diario.fontes(teste)
    assinatura = hashlib.sha256(json.dumps(manifestos, sort_keys=True).encode()).hexdigest()
    pasta = p.MODELOS / "mlflow" / "grade-beta" / str(teste)
    tags = dict(etapa="grade_beta", protocolo="1", teste=str(teste), dados_sha256=assinatura,
                nomes_sha256=p.sha256(p.NOMES_MBID), auditoria_nomes=str(auditar).lower())
    if auditar:
        tags["versao_auditada"] = json.loads((p.MODELOS/"diario"/"atual.json").read_text())["sha256"]
    if rodada:
        tags["execucao_airflow"] = rodada
    with trava(pasta):
        exp = p.abrir_experimento(EXPERIMENTO, "artefatos-grade-beta")
        filtro = " and ".join(f"tags.{k} = '{v}'" for k,v in tags.items())
        runs = mlflow.MlflowClient().search_runs([exp], filtro+" and attributes.status = 'FINISHED'")
        if runs:
            return runs[0].info.run_id
        with mlflow.start_run(run_name=f"{teste} · busca de beta", tags=tags) as run, tempfile.TemporaryDirectory() as tmp:
            area = Path(tmp)
            mlflow.log_params(dict(betas=", ".join(map(str,BETAS)), inicio_treino=str(diario.inicio_treino(validacao)),
                                   validacao=str(validacao), teste=str(teste), promocao_api="desabilitada",
                                   selecao="maior Hit Rate@5; empate pelo beta de referência e depois menor beta"))
            mlflow.log_dict(manifestos, "manifestos.json")
            banco = construir_banco(area, p.DADOS/"diario"/str(validacao), arquivos,
                                    inicio_treino_utc=str(diario.inicio_treino(validacao)), inicio_validacao_utc=str(validacao),
                                    limite_publicacao_treino_utc=str(datetime.combine(validacao, diario.HORA)))
            mlflow.log_artifact(str(area/"target"/"run_results.json"), "dbt")
            with duckdb.connect(str(banco), read_only=True, config={"threads":2, "memory_limit":"512MB"}) as db:
                comparar(db, validacao, teste, auditar)
            return run.info.run_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("teste", type=date.fromisoformat)
    parser.add_argument("--auditar-nomes", action="store_true")
    parser.add_argument("--rodada")
    args = parser.parse_args()
    print(executar(args.teste, args.auditar_nomes, args.rodada))
