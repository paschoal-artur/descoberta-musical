"""Descoberta, download retomável e integridade dos arquivos públicos do ListenBrainz."""
import concurrent.futures
import fcntl
import hashlib
import json
import os
import re
import shutil
import time
from contextlib import contextmanager
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

RAIZ = Path(__file__).resolve().parents[2]
BRUTOS = RAIZ / "dados/brutos/listenbrainz"
INDICE = "https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/"
BLOCO = 16 * 1024 * 1024
PADRAO = re.compile(r'href="(listenbrainz-dump-(\d+)-(\d{8})-(\d{6})-incremental/)"')


@contextmanager
def trava(pasta):
    pasta.mkdir(parents=True, exist_ok=True)
    with (pasta / ".lock").open("a") as arquivo:
        fcntl.flock(arquivo, fcntl.LOCK_EX)
        yield


def salvar_json(caminho, dados):
    temporario = caminho.with_suffix(".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n")
    temporario.replace(caminho)


def abrir(requisicao):
    for tentativa in range(5):
        try:
            return urlopen(requisicao, timeout=60)
        except HTTPError as erro:
            if erro.code not in (408, 429, 500, 502, 503, 504) or tentativa == 4:
                raise
        except OSError:
            if tentativa == 4:
                raise
        time.sleep(2 ** tentativa)


def descobrir(inicio, fim):
    # Incluir o lote da primeira meia-noite e o da manhã seguinte ao último dia.
    with abrir(INDICE) as resposta:
        links = PADRAO.findall(resposta.read().decode())
    lotes = []
    for pasta, codigo, dia, hora in sorted(set(links)):
        data_lote = datetime.strptime(dia, "%Y%m%d").date()
        if inicio <= data_lote <= fim:
            nome = f"listenbrainz-spark-dump-{codigo}-{dia}-{hora}-incremental.tar"
            lotes.append((int(codigo), INDICE + pasta + nome))
    return lotes


def parte(url, diretorio, total, i):
    inicio = i * BLOCO
    fim = min(inicio + BLOCO, total) - 1
    caminho = diretorio / str(i)
    if caminho.is_file() and caminho.stat().st_size == fim - inicio + 1:
        return
    requisicao = Request(url, headers={"Range": f"bytes={inicio}-{fim}"})
    for tentativa in range(5):
        try:
            with urlopen(requisicao, timeout=120) as resposta, caminho.with_suffix(".tmp").open("wb") as saida:
                if resposta.status != 206 or resposta.headers.get("Content-Range") != f"bytes {inicio}-{fim}/{total}":
                    raise ValueError("O servidor não confirmou o intervalo solicitado")
                shutil.copyfileobj(resposta, saida, length=512 * 1024)
                if saida.tell() != fim - inicio + 1:
                    raise OSError("Transferência interrompida")
            caminho.with_suffix(".tmp").replace(caminho)
            return
        except (OSError, ValueError):
            if tentativa == 4:
                raise
            time.sleep(2 ** tentativa)


def baixar(lote):
    codigo, url = lote
    pasta = BRUTOS / str(codigo)
    nome = url.rsplit("/", 1)[1]
    destino = pasta / nome
    ficha = pasta / "origem.json"
    with trava(pasta):
        if ficha.is_file() and destino.is_file():
            dados = json.loads(ficha.read_text())
            if destino.stat().st_size == dados["bytes"] and destino.stat().st_mtime_ns == dados["mtime_ns_verificado"]:
                return dados
        with abrir(url + ".sha256") as r:
            esperado = r.read(256).decode().strip().split()[0].lower()
        if not re.fullmatch(r"[0-9a-f]{64}", esperado):
            raise ValueError(f"SHA-256 inválido para {codigo}")
        with abrir(Request(url, method="HEAD")) as r:
            tamanho = int(r.headers["Content-Length"])
            publicado = parsedate_to_datetime(r.headers["Last-Modified"]).astimezone(timezone.utc).isoformat()
        print(f"Lote {codigo} | {tamanho:,} bytes", flush=True)
        blocos = pasta / ("partes-" + esperado)
        blocos.mkdir(exist_ok=True)
        indices = range((tamanho + BLOCO - 1) // BLOCO)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda i: parte(url, blocos, tamanho, i), indices))
        temporario = destino.with_suffix(".part")
        sha = hashlib.sha256()
        with temporario.open("wb") as saida:
            for i in indices:
                with (blocos / str(i)).open("rb") as entrada:
                    while trecho := entrada.read(1024 * 1024):
                        sha.update(trecho)
                        saida.write(trecho)
        if sha.hexdigest() != esperado:
            temporario.unlink()
            shutil.rmtree(blocos)
            raise ValueError(f"SHA-256 divergente para {codigo}")
        os.replace(temporario, destino)
        dados = dict(lote=codigo, arquivo=nome, url=url, bytes=tamanho, sha256=esperado,
                     publicado_utc=publicado, baixado_em_utc=datetime.now(timezone.utc).isoformat(),
                     mtime_ns_verificado=destino.stat().st_mtime_ns)
        salvar_json(ficha, dados)
        shutil.rmtree(blocos)
        print(f"Lote {codigo} conferido.", flush=True)
        return dados


def baixar_periodo(inicio, fim):
    lotes = descobrir(inicio, fim)
    if not lotes:
        raise RuntimeError("Nenhum lote publicado para o período")
    for lote in lotes:
        baixar(lote)
    return [codigo for codigo, _ in lotes]


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("inicio", type=date.fromisoformat)
    parser.add_argument("fim_exclusivo", type=date.fromisoformat)
    args = parser.parse_args()
    if not args.inicio < args.fim_exclusivo <= datetime.now(timezone.utc).date():
        parser.error("Informe um intervalo de dias UTC já encerrados")
    baixar_periodo(args.inicio, args.fim_exclusivo)
