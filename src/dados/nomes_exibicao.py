"""Enriquece, por MBID, os nomes que mais aparecem como código nas recomendações."""
import argparse
import csv
import json
import os
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID

import duckdb

from src.dados.banco_treino import arquivos_da_particao
from datetime import date, timedelta

RAIZ = Path(__file__).resolve().parents[2]
TABELA = RAIZ/"config"/"nomes-exibicao.csv"


def ler_tabela(caminho):
    if not caminho.exists():
        return {}
    with caminho.open(encoding="utf-8", newline="") as arq:
        return {r["mbid"]: r for r in csv.DictReader(arq)}


def grafias_solo(ids, dados):
    """Usa o nome diretamente creditado a um único MBID, com grafia unívoca nas partições."""
    if not ids:
        return {}
    arquivos = []
    for pasta in sorted(dados.glob("????-??-??")):
        if (pasta/"manifesto.json").is_file():
            dia = date.fromisoformat(pasta.name)
            arquivos.extend(arquivos_da_particao(pasta, dia+timedelta(days=1)))
    if not arquivos:
        return {}
    with duckdb.connect(config={"threads":2, "memory_limit":"512MB"}) as db:
        db.execute("create temporary table buscados(id varchar)")
        db.executemany("insert into buscados values (?)", [(i,) for i in ids])
        return dict(db.execute("""select b.id, min(trim(p.artista))
            from read_parquet(?, union_by_name=true) p join buscados b on p.artist_credit_mbids[1] = b.id
            where len(p.artist_credit_mbids) = 1 and nullif(trim(p.artista), '') is not null
            and lower(trim(p.artista)) <> b.id
            group by b.id having count(distinct lower(nfc_normalize(trim(p.artista)))) = 1""", [arquivos]).fetchall())


def consultar_mbid(mbid):
    identificador = str(UUID(mbid))
    url = f"https://musicbrainz.org/ws/2/artist/{identificador}?fmt=json"
    req = Request(url, headers={"User-Agent":"DescobertaMusical-ESI/1.0 (https://github.com/paschoal-artur/descoberta-musical)",
                                "Accept":"application/json"})
    for tentativa in range(2):
        time.sleep(1.1)
        try:
            with urlopen(req, timeout=12) as resposta:
                dados = json.load(resposta)
            nome = (dados.get("name") or "").strip()
            if dados.get("id") == identificador and nome and nome.lower() != mbid:
                return nome, "musicbrainz"
            return None, "sem_correspondencia_exata"
        except HTTPError as erro:
            if erro.code not in (429, 500, 502, 503, 504):
                return None, f"http_{erro.code}"
            if tentativa == 0:
                intervalo = erro.headers.get("Retry-After", "")
                if intervalo.isdigit() and int(intervalo) > 30:
                    return None, "adiado_pelo_servidor"
                time.sleep(max(2,int(intervalo) if intervalo.isdigit() else 2))
        except (URLError, TimeoutError, ValueError):
            pass
    return None, "indisponivel"


def salvar_tabela(caminho, linhas):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=caminho.parent, delete=False) as arq:
        temporario = Path(arq.name)
        try:
            escritor = csv.DictWriter(arq, fieldnames=("mbid","nome","fonte"), lineterminator="\n")
            escritor.writeheader()
            escritor.writerows(linhas[i] for i in sorted(linhas))
            arq.flush()
            os.fchmod(arq.fileno(), 0o644)
            temporario.replace(caminho)
        finally:
            temporario.unlink(missing_ok=True)


def enriquecer(prioridades, limite, caminho=TABELA):
    itens = prioridades["prioridades"][:limite]
    tabela = ler_tabela(caminho)
    faltam = [item["mbid"] for item in itens if item["mbid"] not in tabela]
    solo = grafias_solo(faltam, RAIZ/"dados"/"processados"/"diario")
    pendentes = {}
    for mbid in faltam:
        if mbid in solo:
            nome, fonte = solo[mbid], "listenbrainz_credito_individual"
        else:
            nome, fonte = consultar_mbid(mbid)
        if nome:
            tabela[mbid] = dict(mbid=mbid,nome=nome,fonte=fonte)
        else:
            pendentes[mbid] = fonte
    salvar_tabela(caminho,tabela)
    return dict(limite=limite, pendentes=pendentes, resolvidos=[dict(item, **{k:tabela[item["mbid"]][k]
                for k in ("nome","fonte")}) for item in itens if item["mbid"] in tabela])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prioridades", type=Path)
    parser.add_argument("--limite", type=int, default=40)
    parser.add_argument("--relatorio", type=Path, required=True)
    args = parser.parse_args()
    if args.limite < 1:
        parser.error("O limite deve ser positivo.")
    resultado = enriquecer(json.loads(args.prioridades.read_text()), args.limite)
    args.relatorio.write_text(json.dumps(resultado, ensure_ascii=False, indent=2)+"\n")
    print(f"Nomes verificados: {len(resultado['resolvidos'])}; pendentes: {len(resultado['pendentes'])}")
