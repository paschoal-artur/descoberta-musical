"""API do recomendador e distribuição da interface React no mesmo endereço."""
import hashlib
import json
import os
import unicodedata
from contextlib import asynccontextmanager
from pathlib import Path

import joblib
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from src.modelos.recomendador import busca_normalizada, explicar, preparar_modelo

RAIZ = Path(__file__).resolve().parents[2]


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


class ArtistaItem(BaseModel):
    id: str
    nome: str


class ConexaoArtista(BaseModel):
    artista: str
    ouvintes_em_comum: int = Field(ge=0, description="Ouvintes que escutaram a sugestão e este artista no treino.")


class SugestaoItem(BaseModel):
    id: str
    nome: str
    origem: str
    ouvintes: int
    artista_em_comum: str | None = None
    ouvintes_em_comum: int | None = None
    conexoes: list[ConexaoArtista] = Field(description="Público em comum com cada escolha, na ordem do pedido. Vazio nas sugestões por popularidade.")


class RecomendacoesResposta(BaseModel):
    metodo: str
    versao: str
    sugestoes: list[SugestaoItem]


def criar_app(
    pasta_modelos=RAIZ / "modelos",
    resultados=RAIZ / "resultados",
    interface=RAIZ / "frontend/dist",
    resultados_base=RAIZ / "resultados-base",
):
    @asynccontextmanager
    async def iniciar(app):
        selecao = json.loads((pasta_modelos / "selecao.json").read_text())
        arq = pasta_modelos / selecao["arquivo"]
        with arq.open("rb") as fd:
            if hashlib.file_digest(fd, "sha256").hexdigest() != selecao["sha256"]:
                raise RuntimeError("Falha ao conferir o modelo publicado")
        modelo = preparar_modelo(joblib.load(arq))
        app.state.modelo = modelo
        app.state.selecao = selecao
        app.state.por_id = {v: i for i, v in enumerate(modelo["ids"])}
        app.state.busca = [busca_normalizada(n) for n in modelo["nomes"]]
        yield

    app = FastAPI(title="Lado B · Descoberta musical", version="1.0", lifespan=iniciar)

    @app.get("/saude", response_model=SaudeResposta, summary="Estado da API e versão do modelo")
    def saude():
        return {"estado": "pronto", "metodo": app.state.modelo["metodo"],
                "artistas": len(app.state.modelo["ids"]), "versao": app.state.selecao["sha256"][:12]}

    @app.get("/artistas", response_model=list[ArtistaItem], summary="Busca artistas no catálogo")
    def artistas(q: str = Query("", max_length=200), limite: int = Query(8, ge=1, le=30)):
        chave = busca_normalizada(q)
        indices = [i for i, nome in enumerate(app.state.busca) if chave in nome]
        if chave:
            indices.sort(key=lambda i: (app.state.busca[i] != chave, not app.state.busca[i].startswith(chave), i))
        modelo = app.state.modelo
        return [{"id": modelo["ids"][i], "nome": modelo["nomes"][i]} for i in indices[:limite]]

    @app.post(
        "/recomendacoes",
        response_model=RecomendacoesResposta,
        summary="Gera cinco recomendações a partir de três artistas",
    )
    def recomendar(escolhas: Escolhas):
        normalizados = [normalizar_id(artista) for artista in escolhas.artistas]
        if len(set(normalizados)) != 3:
            raise HTTPException(422, "Escolha três artistas diferentes.")
        if any(artista not in app.state.por_id for artista in normalizados):
            raise HTTPException(422, "Escolha artistas que aparecem na busca do catálogo.")
        sementes = [app.state.por_id[nome] for nome in normalizados]
        return {"metodo": app.state.modelo["metodo"], "versao": app.state.selecao["sha256"][:12],
                "sugestoes": explicar(app.state.modelo, sementes)}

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
            if dados.get("sha256") == app.state.selecao["sha256"]:
                teste = dados
        return {"validacao": validacao, "teste": teste, "dia_teste": "2026-12-04"}

    if interface.is_dir():
        app.mount("/", StaticFiles(directory=interface, html=True), name="react")
    return app


app = criar_app(resultados=Path(os.environ.get("LADO_B_RESULTADOS", RAIZ / "resultados")))
