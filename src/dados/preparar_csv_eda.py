"""Exporta os eventos do recorte original para seis CSVs, uma vez, antes da EDA."""
import gzip
import json
import tarfile
import tempfile
from contextlib import ExitStack
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as csv
import pyarrow.parquet as pq

from src.dados.lotes import BRUTOS, RAIZ, baixar, trava

INICIO = date(2026, 11, 29)
TESTE = date(2026, 12, 4)
DESTINO = RAIZ / "dados/processados/eda-csv"
# O último lote de teste é posterior ao manifesto congelado de treino e validação.
LOTE_TESTE = {
    "lote": 2830,
    "url": "https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/"
           "listenbrainz-dump-2830-20261205-000003-incremental/"
           "listenbrainz-spark-dump-2830-20261205-000003-incremental.tar",
    "sha256": "1f9adaaaa32ae25c30599970e5225c0a5a5e7138511bb23b5596c539b27bd664",
    "publicado_utc": "2026-12-05T03:15:09+00:00",
}
COLUNAS = {
    "user_id": "ouvinte", "listened_at": "ouvido_utc", "created": "recebido_utc",
    "artist_name": "artista", "artist_credit_id": "artist_credit_id", "recording_msid": "recording_msid",
}
ESQUEMA = pa.schema([
    ("ouvinte", pa.int64()), ("ouvido_utc", pa.timestamp("ns")), ("recebido_utc", pa.timestamp("ns")),
    ("artista", pa.string()), ("artist_credit_id", pa.int64()), ("recording_msid", pa.string()),
    ("lote", pa.int32()),
])


def exportar_lote(ficha, escritores):
    codigo = ficha["lote"]
    origem = baixar((codigo, ficha["url"]))
    if origem["sha256"] != ficha["sha256"]:
        raise ValueError(f"O lote {codigo} diverge do recorte congelado.")
    arquivo = BRUTOS / str(codigo) / origem["arquivo"]
    # Treino e validação usam o manifesto congelado. O teste usa os lotes 2828–2830.
    inicio = TESTE if codigo == LOTE_TESTE["lote"] else INICIO
    fim = TESTE + timedelta(days=1) if codigo >= 2828 else TESTE
    inicio_utc = datetime.combine(inicio, time.min)
    fim_utc = datetime.combine(fim, time.min)
    with tarfile.open(arquivo) as tar:
        for membro in tar:
            if not membro.isfile() or not membro.name.endswith(".parquet"):
                continue
            with tar.extractfile(membro) as entrada:
                for bloco in pq.ParquetFile(entrada).iter_batches(columns=list(COLUNAS), batch_size=131072):
                    ouvido = bloco.column("listened_at")
                    manter = pc.and_(pc.greater_equal(ouvido, inicio_utc), pc.less(ouvido, fim_utc))
                    dados = bloco.filter(pc.and_(manter, pc.is_valid(bloco.column("user_id"))))
                    if dados.num_rows == 0:
                        continue
                    tabela = pa.Table.from_batches([dados]).rename_columns(list(COLUNAS.values()))
                    tabela = tabela.append_column("lote", pa.repeat(pa.scalar(codigo, pa.int32()), len(tabela)))
                    dias = pc.cast(tabela["ouvido_utc"], pa.date32())
                    for dia in pc.unique(dias).to_pylist():
                        escritores[dia].write_table(tabela.filter(pc.equal(dias, dia)).cast(ESQUEMA))


def preparar():
    fontes = json.loads((RAIZ / "config/lotes-validacao.json").read_text()) + [LOTE_TESTE]
    with trava(DESTINO.parent / ".preparar-eda"):
        dias = [INICIO + timedelta(days=n) for n in range((TESTE - INICIO).days + 1)]
        if DESTINO.is_dir():
            esperados = [DESTINO / "fontes.json", *(DESTINO / f"{dia}.csv.gz" for dia in dias)]
            faltantes = [p.name for p in esperados if not p.is_file()]
            if faltantes:
                raise FileNotFoundError(f"Cópia incompleta em {DESTINO}. Faltam: {', '.join(faltantes)}")
            print(f"CSV disponíveis em {DESTINO}")
            return
        with tempfile.TemporaryDirectory(dir=DESTINO.parent) as temp:
            pasta = Path(temp) / "csv"
            pasta.mkdir()
            with ExitStack() as pilha:
                escritores = {}
                for dia in dias:
                    arquivo = pilha.enter_context(gzip.open(pasta / f"{dia}.csv.gz", "wb", compresslevel=1))
                    escritores[dia] = pilha.enter_context(csv.CSVWriter(arquivo, ESQUEMA))
                for ficha in fontes:
                    print(f"Exportando lote {ficha['lote']}", flush=True)
                    exportar_lote(ficha, escritores)
            (pasta / "fontes.json").write_text(json.dumps(fontes, indent=2) + "\n")
            pasta.rename(DESTINO)
    print(f"CSV disponíveis em {DESTINO}")


if __name__ == "__main__":
    preparar()
