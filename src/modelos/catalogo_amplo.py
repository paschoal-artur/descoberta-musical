"""Compara catálogos por ID com cosseno exato sob demanda na janela diária."""
import argparse
from datetime import date, datetime
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import duckdb
import mlflow
import numpy as np

from src.dados.banco_treino import construir_banco
from src.modelos import diario, pipeline as p
from src.modelos.recomendador import VAGAS_TRIO, ordenar_afinidades, ranking


def recomendar(afinidades, disponiveis, limite):
    bloco = afinidades[:, :limite]
    positivos = np.any(bloco > 0, axis=0) & disponiveis[:limite]
    indices = np.flatnonzero(positivos)
    if len(indices) < 5:
        # O ranking de referência completa os zeros em ordem de popularidade.
        indices = np.union1d(indices, np.flatnonzero(disponiveis[:limite])[:5])
    return ordenar_afinidades(bloco, indices, 5, VAGAS_TRIO)[0]


def volume_escutas(db):
    return db.execute("""select count(*), count_if(len(coalesce(nullif(e.artist_credit_mbids, []), c.ids)) > 0)
                         from escutas_treino e left join creditos_por_nome c
                         on (case when len(e.artist_credit_mbids) = 0 then e.artista end) = c.artista""").fetchone()


def comparar(db, dia, amostra=None):
    validacao = dia - diario.DIA
    base, usuarios, contagens, presenca = p.ler_treino(db, corte=validacao, usar_mbids=True)
    atual = p.ajustar(base, presenca, "cosseno")
    originais = p.montar_avaliacao(db, dia, base, usuarios, contagens, hora_previsao=diario.HORA, por_ouvinte=True)
    del presenca, contagens
    completo, usuarios, contagens, _ = p.ler_treino(db, corte=validacao, usar_mbids=True, catalogo_completo=True)
    publico = completo["publico"]
    if list(completo["ids"][:len(atual["ids"])]) != atual["ids"]:
        raise ValueError("Os índices dos dois catálogos divergem.")
    perfis = p.montar_avaliacao(db, dia, completo, usuarios, contagens, hora_previsao=diario.HORA, por_ouvinte=True)
    indice = completo["indice"]
    creditos = np.asarray(contagens.sum(axis=0)).ravel()
    limites = {"atual": len(atual["ids"]), "minimo_cinco": int((publico >= 5).sum()), "completo": len(publico)}
    pessoas = sorted(originais.keys() & perfis.keys())
    if amostra is not None and amostra < len(pessoas):
        pessoas = np.random.default_rng(42).choice(pessoas, size=amostra, replace=False)
    if not len(pessoas):
        raise ValueError("Nenhum ouvinte elegível para a comparação.")
    acertos = dict.fromkeys(limites, 0)
    so_amplo = dict.fromkeys(limites, 0)
    so_atual = dict.fromkeys(limites, 0)
    latencias = []
    for n, ouvinte in enumerate(pessoas, 1):
        trio, vistos_antes, novos_antes = originais[ouvinte]
        _, vistos, novos = perfis[ouvinte]
        inicio = perf_counter()
        afinidades = indice.afinidades(trio)
        disponiveis = np.ones(len(publico), dtype=bool)
        disponiveis[vistos] = False  # Inclui as três sementes.
        listas = {nome: recomendar(afinidades, disponiveis, limite) for nome, limite in limites.items()}
        latencias.append(perf_counter() - inicio)
        original, _ = ranking(atual, trio, vistos_antes, vagas_trio=VAGAS_TRIO)
        if not np.array_equal(listas["atual"], original) or novos_antes != {i for i in novos if i < limites["atual"]}:
            raise AssertionError("O cálculo sob demanda ou os alvos do teste divergem da referência.")
        hit_base = not novos.isdisjoint(original)
        for nome, lista in listas.items():
            hit = not novos.isdisjoint(lista)
            acertos[nome] += hit
            so_amplo[nome] += hit and not hit_base
            so_atual[nome] += hit_base and not hit
        if n % 2000 == 0:
            print(f"{n}/{len(pessoas)} ouvintes avaliados", flush=True)
    escutas, identificadas = volume_escutas(db)
    return {
        "teste": str(dia), "validacao_referencia": str(validacao), "inicio_treino": str(diario.inicio_treino(validacao)),
        "metodo": "cosseno", "vagas_trio": VAGAS_TRIO, "identidade": "mbid", "amostra_pedida": amostra,
        "ouvintes_treino_identificados": len(usuarios), "pares_ouvinte_artista": contagens.nnz,
        "creditos_treino": int(creditos.sum()), "escutas_treino": escutas, "escutas_com_identidade": identificadas,
        "elegiveis_atual": len(originais), "elegiveis_completo": len(perfis), "ouvintes_pareados": len(pessoas),
        "bytes_indices_completos_e_normas": indice.bytes_dos_indices(),
        "bytes_bloco_tres_afinidades": 3 * len(publico) * np.dtype(np.float32).itemsize,
        "ms_p50_calculo_tres_listas": float(np.median(latencias) * 1000),
        "catalogos": {nome: {"artistas": k, "creditos_cobertos": int(creditos[:k].sum()),
                             "acertos": acertos[nome], "hit_rate_5": acertos[nome]/len(pessoas),
                             "acerta_so_este": so_amplo[nome], "acerta_so_atual": so_atual[nome]} for nome, k in limites.items()},
    }


def executar(dia, amostra=None):
    if amostra is not None and amostra < 1:
        raise ValueError("Use uma amostra positiva.")
    val = dia - diario.DIA
    arquivos, manifestos = diario.fontes(dia)
    with TemporaryDirectory() as tmp:
        arquivo = construir_banco(Path(tmp), p.DADOS / "diario" / str(val), arquivos,
                                  inicio_treino_utc=str(diario.inicio_treino(val)), inicio_validacao_utc=str(val),
                                  limite_publicacao_treino_utc=str(datetime.combine(val, diario.HORA)))
        with duckdb.connect(str(arquivo), read_only=True, config={"threads": 2, "memory_limit": "512MB"}) as db:
            resultado = comparar(db, dia, amostra)
    resultado["manifestos"] = manifestos
    return resultado


def registrar_mlflow(resultado, uri):
    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment("Descoberta musical · Catálogo ampliado")
    with mlflow.start_run(run_name=f"{resultado['teste']} · comparação pareada",
                          tags={"etapa": "comparacao_catalogos", "data_teste": resultado["teste"]}) as run:
        mlflow.log_params({k: resultado[k] for k in ("teste", "inicio_treino", "metodo", "identidade", "vagas_trio")})
        mlflow.log_param("amostra", resultado["amostra_pedida"] or "todos os elegíveis comuns")
        mlflow.log_metrics({k: resultado[k] for k in ("ouvintes_pareados", "pares_ouvinte_artista",
                           "bytes_indices_completos_e_normas", "bytes_bloco_tres_afinidades")})
        for nome, medidas in resultado["catalogos"].items():
            with mlflow.start_run(run_name=nome, nested=True):
                mlflow.log_param("catalogo", nome)
                mlflow.log_metrics(medidas)
        mlflow.log_dict(resultado, "comparacao.json")
        return run.info.experiment_id, run.info.run_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dia_teste", type=date.fromisoformat)
    parser.add_argument("--amostra", type=int, help="Limita a avaliação pareada, com semente 42.")
    parser.add_argument("--saida", type=Path)
    argumentos = parser.parse_args()
    resultado = executar(argumentos.dia_teste, argumentos.amostra)
    texto = json.dumps(resultado, ensure_ascii=False, indent=2)
    if argumentos.saida:
        argumentos.saida.write_text(texto + "\n")
    print(texto)
    if uri := os.getenv("MLFLOW_TRACKING_URI"):
        print("Experimento e execução no MLflow:", registrar_mlflow(resultado, uri))
