"""Prepara o histórico do experimento e as partições diárias a partir dos lotes públicos."""
import argparse
import json
import shutil
import tarfile
import tempfile
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import duckdb

from lotes import BRUTOS, RAIZ, baixar, baixar_periodo, salvar_json, trava

INICIO = date(2026, 11, 29)
TESTE = date(2026, 12, 4)
PROCESSADOS = RAIZ / "dados/processados"
FIXOS = RAIZ / "config/lotes-validacao.json"
VERSAO = 3


def meia_noite(dia):
    return datetime.combine(dia, time.min, tzinfo=timezone.utc)


def pasta_janela(fim):
    return PROCESSADOS / f"de-{INICIO}-ate-{fim}-exclusivo"


def conectar():
    return duckdb.connect(config={"threads": "2", "memory_limit": "640MB",
                                 "preserve_insertion_order": "false"})


def ler_fichas(fim, inicio=INICIO):
    fichas = []
    conhecidos = {x["lote"]: x for x in json.loads(FIXOS.read_text())}
    for arquivo in sorted(BRUTOS.glob("*/origem.json")):
        dados = json.loads(arquivo.read_text())
        fixo = conhecidos.get(dados["lote"])
        if fixo:
            if fixo["sha256"] != dados["sha256"]:
                raise ValueError(f"O lote {dados['lote']} diverge do histórico congelado")
            dados["publicado_utc"] = fixo["publicado_utc"]
        elif fim == TESTE:
            continue
        dia = datetime.strptime(dados["arquivo"].split("-")[4], "%Y%m%d").date()
        if inicio <= dia <= fim:
            fichas.append(dados)
    return fichas


def intervalo_envios(tar):
    campos = {}
    for membro in tar:
        nome = Path(membro.name).name
        if membro.isfile() and nome in ("START_TIMESTAMP", "END_TIMESTAMP"):
            texto = tar.extractfile(membro).read(128).decode().strip()
            campos[nome] = datetime.fromisoformat(texto).isoformat()
        if len(campos) == 2:
            return {"inicio_envios": campos["START_TIMESTAMP"], "fim_envios": campos["END_TIMESTAMP"]}
    raise ValueError(f"Intervalo de submissões ausente em {tar.name}")


def preparar_lote(db, ficha, pasta, fim, inicio=INICIO):
    codigo = ficha["lote"]
    arquivos = pasta / f"v{VERSAO}"
    arquivos.mkdir(exist_ok=True)
    metadados = arquivos / f"{codigo}.json"
    destino = arquivos / f"{codigo}.parquet"
    if destino.is_file() and metadados.is_file():
        existente = json.loads(metadados.read_text())
        if (existente["sha256_origem"] == ficha["sha256"] and existente.get("versao") == VERSAO
                and existente.get("publicado_utc") == ficha["publicado_utc"]
                and destino.stat().st_size == existente["bytes_parquet"]):
            return existente
    arquivo = BRUTOS / str(codigo) / ficha["arquivo"]
    with tempfile.TemporaryDirectory(dir=pasta, prefix=f".{codigo}-") as area, tarfile.open(arquivo) as tar:
        intervalo = intervalo_envios(tar)
        entradas = []
        for membro in tar.getmembers():
            nome = Path(membro.name).name
            if not membro.isfile():
                continue
            if nome.endswith(".parquet"):
                local = Path(area) / f"{len(entradas)}.parquet"
                with tar.extractfile(membro) as origem, local.open("wb") as saida:
                    shutil.copyfileobj(origem, saida, 1024 * 1024)
                entradas.append(str(local))
        creditos = "[]::VARCHAR[]"
        if entradas:
            fonte = "read_parquet(?, union_by_name=true)"
            if "artist_credit_mbids" in db.read_parquet(entradas, union_by_name=True).columns:
                creditos = """list_sort(list_distinct(list_transform(
                    list_filter(artist_credit_mbids, lambda x: try_cast(trim(x) as uuid) is not null
                        and try_cast(trim(x) as uuid) <> '00000000-0000-0000-0000-000000000000'::uuid),
                    lambda x: cast(cast(trim(x) as uuid) as varchar))))"""
            parametros_fonte = [entradas]
        else:
            fonte = """(SELECT
                NULL::TIMESTAMP listened_at, NULL::TIMESTAMP created, NULL::BIGINT user_id,
                NULL::VARCHAR artist_name, NULL::BIGINT artist_credit_id, NULL::VARCHAR recording_msid
                WHERE false)"""
            parametros_fonte = []
        # Guardar só eventos dos dias solicitados. O arquivo oficial permanece intacto.
        temporario = Path(area) / "escutas.parquet"
        dados = db.sql(f"""SELECT user_id AS ouvinte, listened_at AS ouvido_utc, created AS recebido_utc,
                          nullif(trim(artist_name), '') AS artista, artist_credit_id, recording_msid,
                          coalesce({creditos}, []::VARCHAR[]) as artist_credit_mbids,
                          ?::INTEGER AS lote, ?::TIMESTAMP AS publicado_utc
                          FROM {fonte} WHERE listened_at >= ? AND listened_at < ? AND user_id IS NOT NULL""",
                       params=[codigo, datetime.fromisoformat(ficha["publicado_utc"]).astimezone(timezone.utc).replace(tzinfo=None), *parametros_fonte, inicio, fim])
        dados.write_parquet(str(temporario), compression="zstd")
        n = db.sql("SELECT count(*) FROM read_parquet(?)", params=[str(temporario)]).fetchall()[0][0]
        resumo = dict(lote=codigo, sha256_origem=ficha["sha256"], versao=VERSAO, arquivo=str(destino.relative_to(pasta)), escutas=n,
                      **intervalo,
                      publicado_utc=ficha["publicado_utc"], bytes_parquet=temporario.stat().st_size)
        temporario.replace(destino)
        salvar_json(metadados, resumo)
        print(f"Lote {codigo} | {n:,} escutas na janela", flush=True)
        return resumo


def conferir_cobertura(lotes, fim, inicio=INICIO):
    limite = meia_noite(inicio)
    for lote in sorted(lotes, key=lambda x: x["inicio_envios"]):
        comeco = datetime.fromisoformat(lote["inicio_envios"])
        if comeco > limite:
            raise RuntimeError(f"Faltam lotes entre {limite} e {comeco}")
        limite = max(limite, datetime.fromisoformat(lote["fim_envios"]))
    if limite < meia_noite(fim):
        raise RuntimeError(f"Último lote só cobre envios até {limite}. Nova tentativa necessária.")


def baixar_e_conferir(fim):
    for fixo in json.loads(FIXOS.read_text()):
        ficha = baixar((fixo["lote"], fixo["url"]))
        if ficha["sha256"] != fixo["sha256"]:
            raise ValueError(f"O servidor entregou outra versão do lote {fixo['lote']}")
    if fim != TESTE:
        baixar_periodo(fim - timedelta(days=1), fim)
    lotes = []
    inicio = INICIO if fim == TESTE else fim - timedelta(days=1)
    for ficha in ler_fichas(fim, inicio):
        with tarfile.open(BRUTOS / str(ficha["lote"]) / ficha["arquivo"]) as tar:
            lotes.append(intervalo_envios(tar))
    # Um lote atrasado faz a próxima tentativa consultar o índice outra vez.
    conferir_cobertura(lotes, fim, inicio)


def organizar(fim, inicio=INICIO, pasta=None):
    pasta = pasta or pasta_janela(fim)
    with trava(pasta), conectar() as db:
        fichas = ler_fichas(fim, inicio)
        arquivo = pasta / "manifesto.json"
        if arquivo.is_file():
            anterior = json.loads(arquivo.read_text())
            congelados = {x["lote"]: x["sha256_origem"] for x in anterior["lotes"]}
            fichas = [f for f in fichas if f["lote"] in congelados]
            if {f["lote"]: f["sha256"] for f in fichas} != congelados:
                raise ValueError(f"Os lotes locais divergem do manifesto de {pasta.name}")
        lotes = [preparar_lote(db, ficha, pasta, fim, inicio) for ficha in fichas]
        conferir_cobertura(lotes, fim, inicio)
        lotes_manifesto = [{k: v for k, v in lote.items() if k != "bytes_parquet"} for lote in lotes]
        salvar_json(pasta / "manifesto.json", dict(inicio=str(inicio), fim_exclusivo=str(fim), lotes=lotes_manifesto))


def migrar_creditos(fim):
    historico = pasta_janela(TESTE)
    pastas = [historico, *sorted((PROCESSADOS / "diario").glob("????-??-??"))]
    for pasta in pastas:
        arquivo = pasta / "manifesto.json"
        if not arquivo.exists():
            continue
        manifesto = json.loads(arquivo.read_text())
        limite = date.fromisoformat(manifesto["fim_exclusivo"])
        if limite <= fim and any(l.get("versao", 0) < VERSAO for l in manifesto["lotes"]):
            organizar(limite, date.fromisoformat(manifesto["inicio"]), pasta)


def organizar_dia(fim):
    dia = fim - timedelta(days=1)
    migrar_creditos(fim)
    organizar(TESTE)  # Histórico imutável do experimento de validação.
    organizar(fim, dia, PROCESSADOS / "diario" / dia.isoformat())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("etapa", choices=["baixar", "organizar", "organizar-dia", "migrar-creditos"])
    parser.add_argument("--fim-exclusivo", type=date.fromisoformat, default=TESTE)
    args = parser.parse_args()
    if not INICIO < args.fim_exclusivo <= datetime.now(timezone.utc).date():
        parser.error("O fim deve respeitar o início da série e o encerramento do dia em UTC")
    if args.etapa == "baixar":
        baixar_e_conferir(args.fim_exclusivo)
    elif args.etapa == "migrar-creditos":
        migrar_creditos(args.fim_exclusivo)
    elif args.etapa == "organizar-dia":
        if args.fim_exclusivo < TESTE:
            parser.error("A primeira coleta diária fecha a validação de 03/12")
        organizar_dia(args.fim_exclusivo)
    else:
        organizar(args.fim_exclusivo)
