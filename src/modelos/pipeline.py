"""Experimento temporal, seleção congelada e teste posterior sobre um banco aprovado pelo dbt."""
import argparse
import csv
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

from src.dados.banco_treino import arquivos_da_particao
from src.dados.lotes import salvar_json, trava
from src.modelos.recomendador import BETA_ASSIMETRICO, CossenoPorTrio, compactar_modelo, preparar_modelo, ranking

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
NOMES_MBID = RAIZ / "config/nomes-musicbrainz.csv"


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


def ler_treino(db, corte=None, *, usar_mbids=False, catalogo_completo=False):
    perfis = "perfil_ouvinte_mbid" if usar_mbids else "perfil_ouvinte_artista"
    recorte = "" if catalogo_completo else "having count(*) >= 5 order by publico desc, artista limit ?"
    db.execute(f"""create or replace temp table catalogo as
        select (row_number() over(order by publico desc, artista) - 1)::integer as indice, *
        from (select artista, count(*) as publico from {perfis}
              group by artista {recorte})""", [] if catalogo_completo else [CATALOGO])
    catalogo = db.execute("select artista, publico from catalogo order by indice").fetchall()
    if len(catalogo) < 8:
        raise ValueError("O catálogo precisa comportar três escolhas e cinco recomendações.")
    ids = [nome for nome, _ in catalogo]
    # Recupera a grafia predominante diretamente da tabela validada pelo dbt.
    if usar_mbids:
        nomes = dict(db.execute("select mbid, nome from nomes_mbid join catalogo on artista = mbid").fetchall())
        # Metadado de exibição congelado no repositório. A presença e os pesos vêm das escutas.
        with NOMES_MBID.open(encoding="utf-8", newline="") as f:
            nomes.update((r["mbid"], r["nome"]) for r in csv.DictReader(f))
    else:
        nomes = dict(db.execute("""with grafias as (
              select c.artista as chave, e.artista_exibicao as grafia, count(*) as n
              from escutas_treino e join catalogo c on e.artista = c.artista
              group by c.artista, e.artista_exibicao)
              select chave, grafia from grafias qualify row_number() over
              (partition by chave order by n desc, grafia)=1""").fetchall())
    dados = db.execute(f"""select p.ouvinte, c.indice, p.total_escutas from {perfis} p
                           join catalogo c using (artista) order by ouvinte, indice""").fetchnumpy()
    usuarios, linhas = np.unique(dados["ouvinte"], return_inverse=True)
    contagens = csr_matrix((dados["total_escutas"], (linhas, dados["indice"])),
                           shape=(len(usuarios), len(ids)))
    if catalogo_completo:
        indice = CossenoPorTrio(contagens)
        presenca = indice.por_ouvinte
        base = dict(ids=ids, nomes=[nomes.get(n, n) for n in ids],
                    publico=np.asarray([n for _, n in catalogo], dtype=np.int32),
                    indice=indice, corte_utc=str(corte or VALIDACAO), criterio_catalogo="todos_do_treino")
    else:
        presenca = contagens.astype(np.int32)
        presenca.data[:] = 1
        comum = (presenca.T @ presenca).toarray()
        base = dict(ids=ids, nomes=[nomes.get(n, n) for n in ids], publico=np.diag(comum).copy(),
                    comum=comum, corte_utc=str(corte or VALIDACAO))
    if usar_mbids:
        base["identidade_artista"] = "mbid"
        base["nomes_sha256"] = sha256(NOMES_MBID)
    return base, usuarios, contagens, presenca


def ajustar(base, presenca, metodo):
    model = dict(base, metodo=metodo)
    if metodo == "cosseno":
        preparar_modelo(model)
    elif metodo == "cosseno_assimetrico":
        if "indice" in base:
            model["indice"] = base["indice"].com_beta(BETA_ASSIMETRICO)
        else:
            model["beta"] = BETA_ASSIMETRICO
            preparar_modelo(model)
    elif metodo == "svd":
        dimensoes = min(DIMENSOES, min(presenca.shape) - 1)
        svd = TruncatedSVD(n_components=dimensoes, n_iter=7, random_state=42)
        svd.fit(presenca.astype(np.float32))
        vetores = normalize(svd.components_.T * svd.singular_values_)
        if "indice" in base:
            model["vetores"] = np.ascontiguousarray(vetores)
        else:
            model["similaridade"] = np.maximum(vetores @ vetores.T, 0)
    return model


def montar_avaliacao(db, dia, base, usuarios, contagens, *, hora_previsao=None, por_ouvinte=False):
    pasta = DADOS / "diario" / str(dia)
    arquivos = arquivos_da_particao(pasta, dia + timedelta(days=1))
    fim = dia + timedelta(days=1)
    inicio = dia
    filtro = ""
    prazos = []
    if hora_previsao is not None:
        inicio = datetime.combine(dia, hora_previsao)
        filtro = "and e.publicado_utc < ? and e.recebido_utc < ?"
        prazo = datetime.combine(fim, hora_previsao)
        prazos = [prazo, prazo]
    artista = "lower(nfc_normalize(trim(e.artista)))"
    participantes = ""
    if base.get("identidade_artista") == "mbid":
        participantes = f"""left join creditos_por_nome mapa on (case when len(e.artist_credit_mbids) = 0 then {artista} end) = mapa.artista
                            left join lateral unnest(coalesce(nullif(e.artist_credit_mbids, []), mapa.ids))
                              participante(mbid) on true"""
        artista = "participante.mbid"
    eventos = db.execute(f"""select distinct e.ouvinte, coalesce(c.indice,-1) as artista
                       from read_parquet(?) e {participantes} left join catalogo c on {artista}=c.artista
                       where e.ouvido_utc>=? and e.ouvido_utc<? {filtro}""", [arquivos, inicio, fim, *prazos]).fetchnumpy()
    futuro = {}
    for ouvinte, artista in zip(eventos["ouvinte"], eventos["artista"]):
        vistos = futuro.setdefault(int(ouvinte), set())
        if artista >= 0:
            vistos.add(int(artista))
    # A identidade estável desempata favoritos sem depender de edições do nome de exibição.
    ordem_nome = np.argsort(np.argsort(base["ids"]))
    perfis = {}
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
        perfis[int(ouvinte)] = (top, conhecidos, novidades)
    if not perfis:
        raise ValueError("Não há perfis avaliáveis na partição.")
    return perfis if por_ouvinte else list(perfis.values())


def avaliar(modelo, perfis, *, vagas_trio=0):
    acertos = preenchidos = 0
    unicos = set()
    for top, conhecidos, novos in perfis:
        recomendados, extras = ranking(modelo, top, conhecidos, vagas_trio=vagas_trio)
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


def abrir_experimento(nome, pasta_artefatos="artefatos"):
    rastreio = MODELOS / "mlflow"
    with trava(rastreio):
        uri = os.environ.get("MLFLOW_TRACKING_URI")
        mlflow.set_tracking_uri(uri or "sqlite:///" + str(rastreio / "experimentos.db"))
        if not mlflow.get_experiment_by_name(nome):
            local = None if uri else (rastreio / pasta_artefatos).as_uri()
            mlflow.create_experiment(nome, artifact_location=local)
        return mlflow.set_experiment(nome).experiment_id


def executar(fase):
    dia = VALIDACAO if fase == "validar" else TESTE
    banco = banco_aprovado(dia)
    RESULTADOS.mkdir(exist_ok=True)
    with trava(MODELOS), duckdb.connect(str(banco), read_only=True, config={"threads": "2", "memory_limit": "512MB"}) as db:
        experimento = abrir_experimento("Descoberta musical")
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
