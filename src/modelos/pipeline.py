"""Experimento temporal, seleção congelada e teste posterior sobre um banco aprovado pelo dbt."""
import argparse
import hashlib
import json
import os
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import duckdb
import joblib
import mlflow
import numpy as np
from scipy.sparse import csr_matrix
from sklearn.decomposition import TruncatedSVD
from sklearn.preprocessing import normalize

from src.dados.lotes import salvar_json, trava
from src.modelos.recomendador import compactar_modelo, preparar_modelo, ranking

RAIZ = Path(__file__).resolve().parents[2]
DADOS = RAIZ / "dados/processados"
MODELOS = RAIZ / "modelos"
RESULTADOS = RAIZ / "resultados"
INICIO = date(2026, 11, 29)
VALIDACAO = date(2026, 12, 3)
TESTE = date(2026, 12, 4)
METODOS = ("popularidade", "cosseno", "svd")
CATALOGO = 2000
DIMENSOES = 32


def sha256(arquivo):
    with arquivo.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def banco_aprovado(dia):
    if datetime.now(timezone.utc).date() <= dia:
        raise ValueError(f"O dia UTC {dia} ainda está em curso.")
    pasta = DADOS / "dbt" / str(dia)
    ref = json.loads((pasta / "atual.json").read_text())
    if ref["dia"] != str(dia):
        raise ValueError("Data incompatível com a publicação aprovada")
    return pasta / ref["banco"]


def arquivos_da_particao(pasta, fim):
    m = json.loads((pasta / "manifesto.json").read_text())
    if m["fim_exclusivo"] != str(fim) or not m["lotes"]:
        raise ValueError("Manifesto inválido para o período solicitado")
    return [str(pasta / f"{x['lote']}.parquet") for x in m["lotes"]]


def ler_treino(db):
    db.execute("""create temp table catalogo as
        select (row_number() over(order by publico desc, artista) - 1)::integer as indice, *
        from (select artista, count(*) as publico from perfil_ouvinte_artista
              group by artista having count(*) >= 5 order by publico desc, artista limit ?)""", [CATALOGO])
    catalogo = db.execute("select artista, publico from catalogo order by indice").fetchall()
    if len(catalogo) < 8:
        raise ValueError("O catálogo precisa comportar três escolhas e cinco recomendações.")
    ids = [nome for nome, _ in catalogo]
    # Recupera a grafia predominante diretamente da tabela validada pelo dbt.
    nomes = dict(db.execute("""with grafias as (
          select c.artista as chave, e.artista_exibicao as grafia, count(*) as n
          from escutas_treino e join catalogo c on e.artista = c.artista
          group by c.artista, e.artista_exibicao)
          select chave, grafia from grafias qualify row_number() over
          (partition by chave order by n desc, grafia)=1""").fetchall())
    dados = db.execute("""select p.ouvinte, c.indice, p.total_escutas from perfil_ouvinte_artista p
                          join catalogo c using (artista) order by ouvinte, indice""").fetchnumpy()
    usuarios, linhas = np.unique(dados["ouvinte"], return_inverse=True)
    contagens = csr_matrix((dados["total_escutas"], (linhas, dados["indice"])),
                           shape=(len(usuarios), len(ids)))
    presenca = contagens.astype(np.int32)
    presenca.data[:] = 1
    comum = (presenca.T @ presenca).toarray()
    base = dict(ids=ids, nomes=[nomes.get(n, n) for n in ids], publico=np.diag(comum).copy(),
                comum=comum, corte_utc=str(VALIDACAO))
    return base, usuarios, contagens, presenca


def ajustar(base, presenca, metodo):
    model = dict(base, metodo=metodo)
    if metodo == "cosseno":
        preparar_modelo(model)
    elif metodo == "svd":
        dimensoes = min(DIMENSOES, min(presenca.shape) - 1)
        svd = TruncatedSVD(n_components=dimensoes, n_iter=7, random_state=42)
        svd.fit(presenca.astype(np.float32))
        vetores = normalize(svd.components_.T * svd.singular_values_)
        model["similaridade"] = np.maximum(vetores @ vetores.T, 0)
    return model


def montar_avaliacao(db, dia, base, usuarios, contagens):
    pasta = DADOS / "diario" / str(dia)
    arquivos = arquivos_da_particao(pasta, dia + timedelta(days=1))
    eventos = db.execute("""select distinct e.ouvinte, coalesce(c.indice,-1) as artista
                       from read_parquet(?) e left join catalogo c on lower(nfc_normalize(trim(e.artista)))=c.artista
                       where e.ouvido_utc>=? and e.ouvido_utc<?""", [arquivos, dia, dia + timedelta(days=1)]).fetchnumpy()
    futuro = {}
    for ouvinte, artista in zip(eventos["ouvinte"], eventos["artista"]):
        vistos = futuro.setdefault(int(ouvinte), set())
        if artista >= 0:
            vistos.add(int(artista))
    ordem_nome = np.argsort(np.argsort(base["ids"]))
    perfis = []
    for i, ouvinte in enumerate(usuarios):
        if int(ouvinte) not in futuro:
            continue
        inicio, fim = contagens.indptr[i:i + 2]
        conhecidos = contagens.indices[inicio:fim]
        if len(conhecidos) < 3 or len(base["ids"]) - len(conhecidos) < 5:
            continue
        n = contagens.data[inicio:fim]
        top = conhecidos[np.lexsort((ordem_nome[conhecidos], -n))[:3]]
        novidades = futuro[int(ouvinte)].difference(conhecidos)
        perfis.append((top, conhecidos, novidades))
    if not perfis:
        raise ValueError("Não há perfis avaliáveis na partição.")
    return perfis


def avaliar(modelo, perfis):
    acertos = preenchidos = 0
    unicos = set()
    for top, conhecidos, novos in perfis:
        recomendados, extras = ranking(modelo, top, conhecidos)
        acertos += not novos.isdisjoint(recomendados)
        preenchidos += int(extras.sum())
        unicos.update(recomendados)
    return dict(ouvintes=len(perfis), acertos=int(acertos), hit_rate_5=acertos / len(perfis),
                artistas_recomendados=len(unicos), cobertura_catalogo=len(unicos) / len(modelo["ids"]),
                vagas_completadas_por_popularidade=preenchidos)


def execucao_registrada(experimento, nome, parametros, metricas):
    client = mlflow.MlflowClient()
    for anterior in client.search_runs([experimento], f"attributes.run_name = '{nome}'"):
        if (anterior.info.status == "FINISHED"
                and all(anterior.data.params.get(k) == str(v) for k, v in parametros.items())
                and all(anterior.data.metrics.get(k) == v for k, v in metricas.items())):
            return True
    return False


def registrar(experimento, metodo, fase, metricas, tamanho):
    nome = f"{fase}-{metodo}"
    parametros = dict(metodo=metodo, fase=fase, catalogo=tamanho, sementes=3, sugestoes=5,
                      fim_treino_exclusivo=str(VALIDACAO), dimensoes_svd=DIMENSOES if metodo == "svd" else 0)
    if not execucao_registrada(experimento, nome, parametros, metricas):
        with mlflow.start_run(run_name=nome):
            mlflow.log_params(parametros)
            mlflow.log_metrics(metricas)


def registrar_campeao(experimento, escolha):
    parametros = {"metodo": escolha["metodo"], "sha256": escolha["sha256"]}
    if not execucao_registrada(experimento, "publicacao-do-campeao", parametros, {}):
        with mlflow.start_run(run_name="publicacao-do-campeao"):
            mlflow.log_params(parametros)
            mlflow.log_artifact(str(MODELOS / escolha["arquivo"]), artifact_path="modelo")


def relatorio_compativel(referencia, atual, tolerancia_svd=1e-3):
    for campo in ("dia", "fim_treino_exclusivo", "catalogo", "campeao"):
        if referencia.get(campo) != atual.get(campo):
            return False
    ref_metodos = referencia.get("metodos", {})
    cur_metodos = atual.get("metodos", {})
    if set(ref_metodos) != set(cur_metodos):
        return False
    for metodo, ref in ref_metodos.items():
        cur = cur_metodos[metodo]
        if metodo != "svd":
            if ref != cur:
                return False
        else:
            if ref.get("ouvintes") != cur.get("ouvintes"):
                return False
            if abs(ref.get("hit_rate_5", 0.0) - cur.get("hit_rate_5", 0.0)) > tolerancia_svd:
                return False
            if ref != cur:
                print(
                    f"Aviso: variação numérica no SVD dentro da tolerância ({ref.get('hit_rate_5')} vs {cur.get('hit_rate_5')}).",
                    flush=True,
                )
    return True


def executar(fase):
    dia = VALIDACAO if fase == "validar" else TESTE
    banco = banco_aprovado(dia)
    RESULTADOS.mkdir(exist_ok=True)
    with trava(MODELOS), duckdb.connect(str(banco), read_only=True, config={"threads": "2", "memory_limit": "512MB"}) as db:
        tracking_uri = os.environ.get("MLFLOW_TRACKING_URI")
        rastreio = MODELOS / "mlflow"
        if tracking_uri:
            mlflow.set_tracking_uri(tracking_uri)
            if not mlflow.get_experiment_by_name("Descoberta musical"):
                mlflow.create_experiment("Descoberta musical")
        else:
            rastreio.mkdir(exist_ok=True)
            mlflow.set_tracking_uri("sqlite:///" + str(rastreio / "experimentos.db"))
            if not mlflow.get_experiment_by_name("Descoberta musical"):
                mlflow.create_experiment("Descoberta musical", artifact_location=(rastreio / "artefatos").as_uri())
        experimento = mlflow.set_experiment("Descoberta musical").experiment_id
        base, usuarios, contagens, presenca = ler_treino(db)
        perfis = montar_avaliacao(db, dia, base, usuarios, contagens)
        selecao = MODELOS / "selecao.json"
        if fase == "testar":
            escolha = json.loads(selecao.read_text())
            arquivo = MODELOS / escolha["arquivo"]
            if sha256(arquivo) != escolha["sha256"]:
                raise ValueError("O binário diverge da versão selecionada na validação")
            modelo = preparar_modelo(joblib.load(arquivo))
            if modelo["ids"] != base["ids"] or modelo["metodo"] != escolha["metodo"]:
                raise ValueError("O catálogo ou método diverge da seleção congelada")
            metricas = avaliar(modelo, perfis)
            registrar(experimento, modelo["metodo"], "teste", metricas, len(base["ids"]))
            salvar_json(RESULTADOS / "teste.json", dict(dia=str(dia), sha256=escolha["sha256"],
                                                       metodo=modelo["metodo"], metricas=metricas))
            print("Teste:", metricas, flush=True)
            return
        comparacao = {}
        for metodo in METODOS:
            modelo = ajustar(base, presenca, metodo)
            comparacao[metodo] = avaliar(modelo, perfis)
            registrar(experimento, metodo, "validacao", comparacao[metodo], len(base["ids"]))
            print(metodo, comparacao[metodo], flush=True)
            del modelo
        campeao = max(METODOS, key=lambda m: comparacao[m]["acertos"])
        relatorio = dict(dia=str(VALIDACAO), fim_treino_exclusivo=str(VALIDACAO), catalogo=len(base["ids"]),
                         campeao=campeao, metodos=comparacao)
        if selecao.exists():
            anterior = json.loads(selecao.read_text())
            publicado = RESULTADOS / "validacao.json"
            referencia = publicado if publicado.is_file() else RAIZ / "resultados-base/validacao.json"
            referencia_dados = json.loads(referencia.read_text())
            if (campeao != anterior["metodo"] or sha256(MODELOS / anterior["arquivo"]) != anterior["sha256"]
                    or not relatorio_compativel(referencia_dados, relatorio)):
                raise ValueError("A reprodução divergiu do experimento congelado. A seleção original foi preservada.")
            if not publicado.exists():
                salvar_json(publicado, referencia_dados)
            registrar_campeao(experimento, anterior)
            return
        modelo = compactar_modelo(ajustar(base, presenca, campeao))
        with tempfile.TemporaryDirectory(dir=MODELOS) as temp:
            binario = Path(temp) / "campeao.joblib"
            joblib.dump(modelo, binario, compress=3)
            digest = sha256(binario)
            arquivo = f"campeao-{digest[:12]}.joblib"
            os.replace(binario, MODELOS / arquivo)
            salvar_json(RESULTADOS / "validacao.json", relatorio)
            salvar_json(selecao, dict(arquivo=arquivo, sha256=digest, metodo=campeao, catalogo=len(base["ids"]),
                                     corte_utc=str(VALIDACAO)))
        registrar_campeao(experimento, json.loads(selecao.read_text()))
        print("Campeão publicado:", campeao, arquivo, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("fase", choices=["validar", "testar"])
    executar(parser.parse_args().fase)
