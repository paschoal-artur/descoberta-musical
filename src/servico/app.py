"""API do recomendador e distribuição da interface React no mesmo endereço."""
from collections import Counter
import csv
from heapq import nsmallest
from itertools import islice
import hashlib
import json
import logging
import os
import threading
import unicodedata
from contextlib import asynccontextmanager
from pathlib import Path

import joblib
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from src.modelos.recomendador import busca_normalizada, explicar, preparar_modelo, vagas_publicadas

RAIZ = Path(__file__).resolve().parents[2]
logger = logging.getLogger(__name__)


def normalizar_id(valor: str) -> str:
    return unicodedata.normalize("NFC", valor.strip()).lower()


class Escolhas(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"artistas": ["radiohead", "linkin park", "björk"]}]},
    )
    artistas: list[str] = Field(
        min_length=3,
        max_length=3,
        description="Três artistas distintos do catálogo.",
    )


class SaudeResposta(BaseModel):
    estado: str
    metodo: str
    artistas: int
    versao: str
    origem: str
    corte_utc: str
    dia_teste: str | None = None
    vagas_trio: int
    identidade_artista: str
    criterio_catalogo: str
    calculo_afinidade: str


class ArtistaItem(BaseModel):
    id: str
    nome: str
    ouvintes_homonimo: int | None = None


class ConexaoArtista(BaseModel):
    artista: str
    afinidade: float = Field(ge=0, description="Afinidade entre o artista e a sugestão.")
    contribuicao: float = Field(ge=0, le=1, description="Participação desta escolha na soma das três afinidades.")
    ouvintes_em_comum: int = Field(ge=0, description="Ouvintes que escutaram a sugestão e este artista no treino.")


class SugestaoItem(BaseModel):
    id: str
    nome: str
    origem: str
    criterio: str
    ouvintes: int
    artista_em_comum: str | None = None
    ouvintes_em_comum: int | None = None
    conexoes: list[ConexaoArtista] = Field(description="Público em comum com cada escolha, na ordem do pedido. Vazio nas sugestões por popularidade.")


class RecomendacoesResposta(BaseModel):
    metodo: str
    versao: str
    vagas_trio: int
    sugestoes: list[SugestaoItem]


def aplicar_nomes_exibicao(modelo, caminho):
    """Aplica o dicionário somente aos rótulos ausentes, antes de montar a busca."""
    if modelo.get("identidade_artista") != "mbid" or not caminho.is_file():
        return
    with caminho.open(encoding="utf-8", newline="") as arq:
        rotulos = {r["mbid"]: r["nome"].strip() for r in csv.DictReader(arq) if r["nome"].strip()}
    modelo["nomes"] = [rotulos.get(i, nome) if nome == i else nome
                       for i, nome in zip(modelo["ids"], modelo["nomes"], strict=True)]


def _carregar_estado(pasta: Path, selecao: dict, *, origem_padrao: str):
    arquivo = selecao["arquivo"]
    if not isinstance(arquivo, str) or not arquivo or Path(arquivo).name != arquivo:
        raise ValueError("Nome de arquivo inválido na seleção do modelo")
    pasta_resolvida = pasta.resolve()
    arq = (pasta_resolvida / arquivo).resolve()
    if arq.parent != pasta_resolvida or not arq.is_file():
        raise FileNotFoundError(f"Arquivo de modelo ausente em {pasta_resolvida}")
    with arq.open("rb") as fd:
        if hashlib.file_digest(fd, "sha256").hexdigest() != selecao["sha256"]:
            raise RuntimeError("Falha ao conferir o modelo publicado")
    modelo = preparar_modelo(joblib.load(arq))
    aplicar_nomes_exibicao(modelo, RAIZ / "config" / "nomes-exibicao.csv")
    origem = str(selecao.get("origem") or origem_padrao)
    corte_utc = selecao.get("corte_utc") or ("2026-12-03" if origem == "oficial" else "")
    dia_teste = selecao["dia_teste"] if "dia_teste" in selecao else ("2026-12-04" if origem == "oficial" else None)
    dados_selecao = {
        **selecao,
        "origem": origem,
        "corte_utc": str(corte_utc),
        "dia_teste": str(dia_teste) if dia_teste is not None else None,
    }
    por_id = {v: i for i, v in enumerate(modelo["ids"])}
    if modelo.get("identidade_artista") == "mbid":
        # Compatibilidade com clientes que enviam nomes. Homônimos exigem o MBID da busca.
        por_nome = {}
        for i, nome in enumerate(modelo["nomes"]):
            chave = normalizar_id(nome)
            por_nome[chave] = i if chave not in por_nome else None
        por_id.update({n: i for n, i in por_nome.items() if i is not None and n not in por_id})
    busca = [busca_normalizada(n) for n in modelo["nomes"]]
    if modelo.get("identidade_artista") == "mbid":
        # Um UUID sem rótulo continua acessível pela consulta ao identificador completo.
        busca = ["" if nome == mbid else chave
                 for chave, nome, mbid in zip(busca, modelo["nomes"], modelo["ids"], strict=True)]
    homonimos = {nome for nome, n in Counter(busca).items() if nome and n > 1}
    return {
        "modelo": modelo,
        "selecao": dados_selecao,
        "por_id": por_id,
        "busca": busca,
        "homonimos": homonimos,
    }


def buscar_artistas(estado, q, limite, exata=False):
    termos = busca_normalizada(q).split()
    busca = estado["busca"]
    modelo = estado["modelo"]
    consulta = " ".join(termos)
    exato = estado["por_id"].get(consulta)
    if exato is not None and modelo["ids"][exato] == consulta and modelo.get("identidade_artista") == "mbid":
        indices = [exato]
    elif exata:
        indices = islice((i for i, nome in enumerate(busca) if consulta and nome == consulta), limite)
    elif len(consulta) == 1:
        # O índice do catálogo segue o público em ordem decrescente.
        indices = islice((i for i, nome in enumerate(busca) if nome.startswith(consulta)), limite)
    elif termos:
        candidatos = (i for i, nome in enumerate(busca) if termos[0] in nome and all(t in nome for t in termos[1:]))
        indices = nsmallest(limite, candidatos, key=lambda i: (busca[i] != consulta, not busca[i].startswith(consulta),
                                                               consulta not in busca[i], i))
    else:
        indices = islice((i for i, nome in enumerate(busca) if nome), limite)
    itens = []
    for i in indices:
        item = {"id": modelo["ids"][i], "nome": modelo["nomes"][i]}
        if busca[i] in estado["homonimos"]:
            item["ouvintes_homonimo"] = int(modelo["publico"][i])
        itens.append(item)
    return itens


def criar_app(
    pasta_modelos=RAIZ / "modelos",
    resultados=RAIZ / "resultados",
    interface=RAIZ / "frontend/dist",
    resultados_base=RAIZ / "resultados-base",
    pasta_diario=None,
):
    pasta_modelos = Path(pasta_modelos)
    pasta_diario = Path(pasta_diario) if pasta_diario is not None else (pasta_modelos / "diario")
    trava_modelo = threading.Lock()

    def stat_diario():
        try:
            st = (pasta_diario / "atual.json").stat()
            return (st.st_ino, st.st_mtime_ns, st.st_size)
        except FileNotFoundError:
            return None

    def sincronizar_modelo(app):
        chave = stat_diario()
        if chave == app.state.diario_chave:
            return app.state.ativo
        with trava_modelo:
            chave = stat_diario()
            if chave == app.state.diario_chave:
                return app.state.ativo
            if chave is None:
                app.state.ativo = app.state.oficial
                app.state.diario_chave = None
                return app.state.ativo
            try:
                selecao_diaria = json.loads((pasta_diario / "atual.json").read_text())
                app.state.ativo = _carregar_estado(pasta_diario, selecao_diaria, origem_padrao="diario")
                app.state.diario_chave = chave
            except Exception as erro:
                logger.warning("Falha ao carregar modelo diário em %s; mantendo versão anterior: %s", pasta_diario, erro)
                app.state.diario_chave = chave
            return app.state.ativo

    @asynccontextmanager
    async def iniciar(app):
        selecao_oficial = json.loads((pasta_modelos / "selecao.json").read_text())
        app.state.oficial = _carregar_estado(pasta_modelos, selecao_oficial, origem_padrao="oficial")
        app.state.ativo = app.state.oficial
        app.state.diario_chave = None
        sincronizar_modelo(app)
        yield

    app = FastAPI(title="Lado B · Descoberta musical", version="1.0", lifespan=iniciar)

    @app.get("/saude", response_model=SaudeResposta, summary="Estado da API e versão do modelo")
    def saude():
        estado = sincronizar_modelo(app)
        selecao = estado["selecao"]
        return {
            "estado": "pronto",
            "criterio_catalogo": estado["modelo"].get("criterio_catalogo", "recorte_historico"),
            "calculo_afinidade": ("popularidade" if estado["modelo"]["metodo"] == "popularidade" else
                                 "sob_demanda" if "indice" in estado["modelo"] else "precalculado"),
            "identidade_artista": estado["modelo"].get("identidade_artista", "nome"),
            "vagas_trio": vagas_publicadas(estado["modelo"]),
            "metodo": estado["modelo"]["metodo"],
            "artistas": len(estado["modelo"]["ids"]),
            "versao": selecao["sha256"][:12],
            "origem": selecao["origem"],
            "corte_utc": selecao["corte_utc"],
            "dia_teste": selecao["dia_teste"],
        }

    @app.get("/artistas", response_model=list[ArtistaItem], response_model_exclude_none=True, summary="Busca artistas no catálogo")
    def artistas(q: str = Query("", max_length=200), limite: int = Query(8, ge=1, le=30), exata: bool = False):
        estado = sincronizar_modelo(app)
        return buscar_artistas(estado, q, limite, exata)

    @app.post(
        "/recomendacoes",
        response_model=RecomendacoesResposta,
        summary="Gera cinco recomendações a partir de três artistas",
    )
    def recomendar(escolhas: Escolhas):
        estado = sincronizar_modelo(app)
        normalizados = [normalizar_id(artista) for artista in escolhas.artistas]
        if len(set(normalizados)) != 3:
            raise HTTPException(422, "Escolha três artistas diferentes.")
        por_id = estado["por_id"]
        if any(artista not in por_id for artista in normalizados):
            raise HTTPException(422, "Escolha artistas que aparecem na busca do catálogo.")
        sementes = [por_id[nome] for nome in normalizados]
        if len(set(sementes)) != 3:
            raise HTTPException(422, "Escolha três artistas diferentes.")
        return {
            "metodo": estado["modelo"]["metodo"],
            "versao": estado["selecao"]["sha256"][:12],
            "vagas_trio": vagas_publicadas(estado["modelo"]),
            "sugestoes": explicar(estado["modelo"], sementes),
        }

    @app.get("/experimento", summary="Métricas de validação e teste do experimento temporal")
    def experimento():
        tabela = resultados / "validacao.json"
        referencia = tabela if tabela.is_file() else resultados_base / "validacao.json"
        validacao = json.loads(referencia.read_text())
        teste = None
        caminho = resultados / "teste.json"
        referencia_teste = caminho if caminho.is_file() else resultados_base / "teste.json"
        if referencia_teste.is_file():
            dados = json.loads(referencia_teste.read_text())
            if dados.get("sha256") == app.state.oficial["selecao"]["sha256"]:
                teste = dados
        return {"validacao": validacao, "teste": teste, "dia_teste": "2026-12-04", "vagas_trio": 0}

    @app.get("/experimento/atual", summary="Validação e teste da versão servida pela API")
    def experimento_atual():
        estado = sincronizar_modelo(app)
        ref = estado["selecao"]
        if ref["origem"] == "oficial":
            return {**experimento(), "origem": "oficial", "versao": ref["sha256"][:12]}

        medidas = ref.get("avaliacao")
        if medidas is None:
            # Publicações anteriores guardavam apenas as duas taxas no ponteiro.
            nome = f"treino-integral-{ref['dia_teste']}.json"
            for pasta in (resultados, resultados_base):
                caminho = pasta / nome
                if caminho.is_file():
                    relatorio = json.loads(caminho.read_text())
                    if (relatorio["sha256"] == ref["sha256"] and relatorio["dia_teste"] == ref["dia_teste"]
                            and relatorio["dia_validacao"] == ref["corte_utc"]):
                        medidas = relatorio
                        break
        if medidas is None:
            raise HTTPException(404, "As métricas detalhadas desta publicação ainda não estão disponíveis.")
        metodo = estado["modelo"]["metodo"]
        return {
            "origem": ref["origem"], "versao": ref["sha256"][:12],
            "validacao": {"dia": ref["corte_utc"], "campeao": metodo, "catalogo": len(estado["modelo"]["ids"]),
                          "metodos": medidas["validacao"]},
            "teste": {"dia": ref["dia_teste"], "sha256": ref["sha256"], "metodo": metodo,
                      "metricas": medidas["teste"]},
        }

    if interface.is_dir():
        app.mount("/", StaticFiles(directory=interface, html=True), name="react")
    return app


app = criar_app(
    pasta_modelos=Path(os.environ.get("LADO_B_MODELOS", RAIZ / "modelos")),
    resultados=Path(os.environ.get("LADO_B_RESULTADOS", RAIZ / "resultados")),
)
