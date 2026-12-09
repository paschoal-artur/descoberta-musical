"""Avalia a seleção automática de três favoritos sobre o mesmo catálogo integral e o mesmo cosseno."""
import argparse
import json
import os
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import mlflow
import numpy as np

from src.dados.banco_treino import construir_banco
from src.modelos import diario, pipeline as p
from src.modelos.recomendador import ranking, VAGAS_TRIO

REGRAS = ("frequencia", "um_favorito_duas_ancoras", "prioridade_top_2000", "frequencia_com_publico")
PRIOR_PUBLICO = 20
EXPERIMENTO = "Descoberta musical · Escolha do trio"


def escolher(artistas, escutas, ordem_id, publico, limite):
    # Mesmo desempate por MBID do treino diário. 'artistas' contém só o histórico da pessoa.
    favoritos = artistas[np.lexsort((ordem_id[artistas], -escutas))]
    ancoras = favoritos[favoritos < limite]
    demais = favoritos[favoritos >= limite]
    misto = np.concatenate((favoritos[:1], ancoras[ancoras != favoritos[0]], demais[demais != favoritos[0]]))
    peso = escutas * (publico[artistas] / (publico[artistas] + PRIOR_PUBLICO))
    ponderados = artistas[np.lexsort((ordem_id[artistas], -escutas, -peso))]
    trios = dict(zip(REGRAS, (favoritos[:3], misto[:3], np.concatenate((ancoras, demais))[:3], ponderados[:3])))
    return trios, len(ancoras)


def resumo(contagem):
    return {**contagem, "hit_rate_5": contagem["acertos"] / contagem["ouvintes"] if contagem["ouvintes"] else None}


def comparar(db, teste, trabalhadores=3):
    validacao = teste - diario.DIA
    base, usuarios, contagens, presenca = p.ler_treino(db, validacao, usar_mbids=True, catalogo_completo=True)
    modelo = p.ajustar(base, presenca, "cosseno")
    # O catálogo legado também exigia cinco ouvintes. Isso só restringe quem pode ser âncora.
    publico = base["publico"]
    limite = min(p.CATALOGO, int((publico >= 5).sum()))
    ordem_id = np.argsort(np.argsort(base["ids"]))
    linhas = {int(ouvinte): i for i, ouvinte in enumerate(usuarios)}
    cache = {}

    def medir(dia, regras):
        perfis = p.montar_avaliacao(db, dia, base, usuarios, contagens, hora_previsao=diario.HORA, por_ouvinte=True)

        def prever(item):
            ouvinte, (trio_atual, conhecidos, novos) = item
            linha = linhas[ouvinte]
            inicio, fim = contagens.indptr[linha:linha + 2]
            trios, n_ancoras = escolher(conhecidos, contagens.data[inicio:fim], ordem_id, publico, limite)
            if not np.array_equal(trios["frequencia"], trio_atual):
                raise ValueError("O trio de referência diverge do protocolo diário.")
            antigo = trios["prioridade_top_2000"]
            substitutos = np.setdiff1d(trio_atual, antigo)
            substituidos = np.setdiff1d(antigo, trio_atual)
            elegivel_antigo = n_ancoras >= 3 and limite - n_ancoras >= 5
            grupo = ("novos_elegiveis" if not elegivel_antigo else
                     "trio_alterado" if len(substitutos) else "trio_igual")
            hits = {}
            for nome in regras:
                trio = trios[nome]
                chave = (ouvinte, tuple(int(i) for i in trio))
                if not novos:
                    hits[nome] = False
                    continue
                lista = cache.get(chave)
                if lista is None:
                    indices, _ = ranking(modelo, trio, conhecidos, vagas_trio=VAGAS_TRIO)
                    lista = tuple(int(i) for i in indices)
                    cache[chave] = lista
                hits[nome] = not novos.isdisjoint(lista)
            return grupo, hits, publico[substitutos], publico[substituidos], len(substitutos)

        def contadores():
            return {r: dict(ouvintes=0, acertos=0, ganhos_sobre_frequencia=0, perdas_para_frequencia=0) for r in regras}

        total = contadores()
        grupos = defaultdict(contadores)
        entradas, saidas, trocas = [], [], Counter()
        with ThreadPoolExecutor(max_workers=trabalhadores) as pool:
            for i, (grupo, hits, entram, saem, n) in enumerate(pool.map(prever, perfis.items()), 1):
                for nome, hit in hits.items():
                    for contagem in (total[nome], grupos[grupo][nome]):
                        contagem["ouvintes"] += 1
                        contagem["acertos"] += hit
                        contagem["ganhos_sobre_frequencia"] += hit and not hits["frequencia"]
                        contagem["perdas_para_frequencia"] += hits["frequencia"] and not hit
                if grupo == "trio_alterado":
                    entradas.extend(entram.tolist())
                    saidas.extend(saem.tolist())
                    trocas[n] += 1
                if i % 5000 == 0:
                    print(f"{dia} · {i}/{len(perfis)} ouvintes", flush=True)
        return {
            "data": str(dia), "regras": {r: resumo(c) for r, c in total.items()},
            "grupos": {g: {r: resumo(c) for r, c in regra.items()} for g, regra in grupos.items()},
            "n_artistas_trocados_por_ouvinte_alterado": dict(sorted(trocas.items())),
            "mediana_publico_artistas_que_entraram_no_trio_por_frequencia": float(np.median(entradas)) if entradas else None,
            "mediana_publico_artistas_que_sairam_do_trio_por_frequencia": float(np.median(saidas)) if saidas else None,
        }

    val = medir(validacao, REGRAS)
    vencedora = max(REGRAS, key=lambda r: val["regras"][r]["acertos"])
    print("Regra selecionada na validação:", vencedora, val["regras"], flush=True)
    # A terceira regra reconstitui os trios antigos para decompor a queda entre grupos.
    regras_teste = tuple(dict.fromkeys(("frequencia", vencedora, "prioridade_top_2000")))
    return {
        "catalogo": len(publico), "inicio_treino": str(diario.inicio_treino(validacao)),
        "metodo": "cosseno", "sementes": 3, "sugestoes": 5, "vagas_trio": VAGAS_TRIO,
        "limite_para_ancoras": limite, "publico_minimo_das_ancoras": int(publico[limite - 1]) if limite else None,
        "prior_publico": PRIOR_PUBLICO, "selecao": "maior número de acertos na validação; empate pela ordem das regras",
        "vencedora_validacao": vencedora, "validacao": val, "teste": medir(teste, regras_teste),
    }


def registrar(r, uri):
    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment(EXPERIMENTO)
    with mlflow.start_run(run_name=f"{r['teste']['data']} · seleção de favoritos") as run:
        mlflow.log_params({k: r[k] for k in ("catalogo", "inicio_treino", "metodo", "sementes", "sugestoes",
                                              "vagas_trio", "limite_para_ancoras", "prior_publico", "vencedora_validacao")})
        for fase in ("validacao", "teste"):
            for nome, resumo_regra in r[fase]["regras"].items():
                mlflow.log_metrics({f"{fase}_{nome}_{k}": v for k, v in resumo_regra.items()})
        mlflow.log_dict(r, "comparacao.json")
        mlflow.log_artifact(__file__, artifact_path="codigo")
        return run.info.experiment_id, run.info.run_id


def executar(teste, banco=None):
    validacao = teste - diario.DIA
    arquivos, manifestos = diario.fontes(teste)
    with TemporaryDirectory() as tmp:
        if banco is None:
            banco = construir_banco(Path(tmp), p.DADOS / "diario" / str(validacao), arquivos,
                                    inicio_treino_utc=str(diario.inicio_treino(validacao)),
                                    inicio_validacao_utc=str(validacao),
                                    limite_publicacao_treino_utc=str(datetime.combine(validacao, diario.HORA)))
        with duckdb.connect(str(banco), read_only=True, config={"threads": 2, "memory_limit": "512MB"}) as db:
            resultado = comparar(db, teste)
    resultado["manifestos"] = manifestos
    return resultado


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("teste", type=date.fromisoformat)
    parser.add_argument("--banco", type=Path, help="Banco da mesma janela de treino já construída pelo dbt.")
    parser.add_argument("--saida", type=Path, required=True)
    args = parser.parse_args()
    resultado = executar(args.teste, args.banco)
    args.saida.write_text(json.dumps(resultado, ensure_ascii=False, indent=2) + "\n")
    if uri := os.environ.get("MLFLOW_TRACKING_URI"):
        print("Experimento e execução no MLflow:", registrar(resultado, uri), flush=True)
