"""Prepara lotes completos e mede a recorrência da validação, sem abrir o teste."""
import argparse
import json
import shutil
import tarfile
import tempfile
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import duckdb

from lotes import BRUTOS, RAIZ, baixar_periodo, salvar_json, trava

INICIO = date(2026, 11, 29)
VALIDACAO = date(2026, 12, 3)
TESTE = date(2026, 12, 4)
FIM_AGENDA = date(2026, 12, 10)
PROCESSADOS = RAIZ / "dados/processados"
RESULTADOS = RAIZ / "resultados"
VERSAO = 2


def meia_noite(dia):
    return datetime.combine(dia, time.min, tzinfo=timezone.utc)


def pasta_janela(fim):
    return PROCESSADOS / f"de-{INICIO}-ate-{fim}-exclusivo"


def conectar():
    return duckdb.connect(config={"threads": "2", "memory_limit": "640MB",
                                 "preserve_insertion_order": "false"})


def ler_fichas(fim, inicio=INICIO):
    fichas = []
    for arquivo in sorted(BRUTOS.glob("*/origem.json")):
        dados = json.loads(arquivo.read_text())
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
    metadados = pasta / f"{codigo}.json"
    destino = pasta / f"{codigo}.parquet"
    if destino.is_file() and metadados.is_file():
        existente = json.loads(metadados.read_text())
        if (existente["sha256_origem"] == ficha["sha256"] and existente.get("versao") == VERSAO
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
        if entradas:
            fonte = "read_parquet(?)"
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
                          ?::INTEGER AS lote, ?::TIMESTAMP AS publicado_utc
                          FROM {fonte} WHERE listened_at >= ? AND listened_at < ? AND user_id IS NOT NULL""",
                       params=[codigo, datetime.fromisoformat(ficha["publicado_utc"]).astimezone(timezone.utc).replace(tzinfo=None), *parametros_fonte, inicio, fim])
        dados.write_parquet(str(temporario), compression="zstd")
        n = db.sql("SELECT count(*) FROM read_parquet(?)", params=[str(temporario)]).fetchall()[0][0]
        resumo = dict(lote=codigo, sha256_origem=ficha["sha256"], versao=VERSAO, escutas=n,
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
    baixar_periodo(INICIO, fim)
    lotes = []
    for ficha in ler_fichas(fim):
        with tarfile.open(BRUTOS / str(ficha["lote"]) / ficha["arquivo"]) as tar:
            lotes.append(intervalo_envios(tar))
    # Um lote atrasado faz a próxima tentativa consultar o índice outra vez.
    conferir_cobertura(lotes, fim)


def organizar(fim, inicio=INICIO, pasta=None):
    pasta = pasta or pasta_janela(fim)
    with trava(pasta), conectar() as db:
        fichas = ler_fichas(fim, inicio)
        lotes = [preparar_lote(db, ficha, pasta, fim, inicio) for ficha in fichas]
        conferir_cobertura(lotes, fim, inicio)
        salvar_json(pasta / "manifesto.json", dict(inicio=str(inicio), fim_exclusivo=str(fim), lotes=lotes))


def organizar_dia(fim):
    dia = fim - timedelta(days=1)
    organizar(TESTE)  # Histórico imutável do experimento de validação.
    organizar(fim, dia, PROCESSADOS / "diario" / dia.isoformat())


def medir():
    # A apuração sempre aponta para o snapshot fechado em 04/12 e nunca consulta a pasta do teste.
    pasta = pasta_janela(TESTE)
    manifesto = json.loads((pasta / "manifesto.json").read_text())
    lotes = manifesto["lotes"]
    conferir_cobertura(lotes, TESTE)
    arquivos = [str(pasta / f"{l['lote']}.parquet") for l in lotes]
    with conectar() as db:
        db.read_parquet(arquivos).create_view("escutas")
        por_dia = db.sql("""SELECT ouvido_utc::DATE AS dia, count(*) AS escutas, count(DISTINCT ouvinte) AS ouvintes
                            FROM escutas GROUP BY dia ORDER BY dia""").fetchall()
        if not por_dia or any(not INICIO <= dia < TESTE for dia, _, _ in por_dia):
            raise ValueError("Datas inesperadas no snapshot")
        db.sql("CREATE TEMP TABLE validacao AS SELECT DISTINCT ouvinte FROM escutas WHERE ouvido_utc >= ?",
               params=[VALIDACAO])
        cenarios = {}
        for nome, corte in [("retrospectivo", False), ("disponivel_antes_da_validacao", True)]:
            perfis = db.sql("""SELECT ouvinte, count(DISTINCT lower(nfc_normalize(artista))) AS artistas
                               FROM escutas WHERE ouvido_utc < ? AND (NOT ? OR publicado_utc < ?)
                               GROUP BY ouvinte""", params=[VALIDACAO, corte, meia_noite(VALIDACAO).replace(tzinfo=None)])
            perfis.create_view("treino", replace=True)
            linha = db.sql("""SELECT count(*) AS ouvintes_treino, count(v.ouvinte) AS retornaram,
                                count(*) FILTER (WHERE t.artistas >= 3) AS treino_com_tres_artistas,
                                count(v.ouvinte) FILTER (WHERE t.artistas >= 3) AS retornaram_com_tres_artistas
                              FROM treino t LEFT JOIN validacao v USING (ouvinte)""")
            r = dict(zip(linha.columns, linha.fetchall()[0]))
            r["percentual_do_treino_que_retornou"] = round(100 * r["retornaram"] / r["ouvintes_treino"], 4) if r["ouvintes_treino"] else None
            cenarios[nome] = r
        resultado = dict(inicio_treino_utc=str(INICIO), dia_validacao_utc=str(VALIDACAO), fim_exclusivo_utc=str(TESTE),
                         chave_ouvinte="ListenBrainz user_id", chave_contagem_artistas="nome do crédito, sem distinção de caixa e em Unicode NFC",
                         ouvintes_validacao=db.sql("SELECT count(*) FROM validacao").fetchall()[0][0],
                         dias=[dict(dia=str(d), escutas=n, ouvintes=u) for d, n, u in por_dia],
                         cenarios=cenarios, lotes=[l["lote"] for l in lotes],
                         escutas=sum(n for _, n, _ in por_dia))
        assert resultado["escutas"] == sum(l["escutas"] for l in lotes)
        saida = RESULTADOS / f"recorrencia-{VALIDACAO}.json"
        with trava(RESULTADOS):
            salvar_json(saida, resultado)
        print(json.dumps(resultado, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("etapa", choices=["baixar", "organizar", "organizar-dia", "medir"])
    parser.add_argument("--fim-exclusivo", type=date.fromisoformat, default=TESTE)
    args = parser.parse_args()
    if not INICIO < args.fim_exclusivo <= min(datetime.now(timezone.utc).date(), FIM_AGENDA):
        parser.error("O fim deve respeitar o encerramento do dia em UTC e a janela do estudo")
    if args.etapa == "baixar":
        baixar_e_conferir(args.fim_exclusivo)
    elif args.etapa == "organizar-dia":
        if args.fim_exclusivo < TESTE:
            parser.error("A primeira coleta diária fecha a validação de 03/12")
        organizar_dia(args.fim_exclusivo)
    elif args.etapa == "organizar":
        organizar(args.fim_exclusivo)
    else:
        medir()
