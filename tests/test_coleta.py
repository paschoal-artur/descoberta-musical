"""Um TAR vazio entre dois TARs com escutas não pode apagar a origem do próximo lote."""
import hashlib
import io
import sys
import tarfile
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/dados"))
import coleta
import lotes


class RespostaFalsa(io.BytesIO):
    def __init__(self, conteudo=b"", status=200, headers=None):
        super().__init__(conteudo)
        self.status = status
        self.headers = headers or {}


def gravar_lote(pasta, codigo, parquet):
    diretorio = pasta / str(codigo)
    diretorio.mkdir()
    with tarfile.open(diretorio / "lote.tar", "w") as tar:
        for campo, valor in (("START_TIMESTAMP", b"2026-12-01T00:00:00+00:00"),
                             ("END_TIMESTAMP", b"2026-12-02T00:00:00+00:00")):
            membro = tarfile.TarInfo(campo)
            membro.size = len(valor)
            tar.addfile(membro, io.BytesIO(valor))
        if parquet:
            tar.add(parquet, arcname="0.parquet")
    return dict(lote=codigo, arquivo="lote.tar", sha256="local", publicado_utc="2026-12-02T01:00:00+00:00")


class TesteColeta(unittest.TestCase):
    def test_lote_vazio_entre_dois_lotes_com_escutas(self):
        with tempfile.TemporaryDirectory() as tmp, coleta.conectar() as db:
            pasta = Path(tmp)
            escuta = pasta / "exemplo.parquet"
            db.sql("""SELECT TIMESTAMP '2026-12-01 12:00:00' AS listened_at,
                      TIMESTAMP '2026-12-01 13:00:00' AS created, 11::BIGINT AS user_id,
                      'Artista' AS artist_name, 25::BIGINT AS artist_credit_id,
                      'gravacao' AS recording_msid""").write_parquet(str(escuta))
            with patch.object(coleta, "BRUTOS", pasta):
                totais = []
                for codigo, entrada in enumerate([escuta, None, escuta], start=1):
                    ficha = gravar_lote(pasta, codigo, entrada)
                    resumo = coleta.preparar_lote(db, ficha, pasta, coleta.TESTE)
                    totais.append(resumo["escutas"])
            self.assertEqual(totais, [1, 0, 1])


    def test_ingestao_preserva_dois_mbids_distintos_em_uma_escuta(self):
        a, b = "00000001-0000-4000-8000-000000000001", "00000002-0000-4000-8000-000000000002"
        with tempfile.TemporaryDirectory() as tmp, coleta.conectar() as db:
            pasta = Path(tmp)
            arq = pasta / "origem.parquet"
            db.sql("""select timestamp '2026-12-01' listened_at, timestamp '2026-12-02' created,
                     42 as user_id, 'A feat. B' artist_name, 1 artist_credit_id, 'r' recording_msid,
                     ?::varchar[] artist_credit_mbids""", params=[[b,a,b,"inválido",None]]).write_parquet(str(arq))
            ficha = gravar_lote(pasta, 1, arq)
            with patch.object(coleta, "BRUTOS", pasta):
                meta = coleta.preparar_lote(db, ficha, pasta, coleta.TESTE)
            self.assertEqual(meta["escutas"], 1)
            self.assertEqual(db.execute("select artist_credit_mbids from read_parquet(?)",
                                        [str(pasta/meta["arquivo"])]).fetchone()[0], [a,b])

    def test_particoes_diarias_separam_a_meia_noite_mesmo_apos_o_teste(self):
        with tempfile.TemporaryDirectory() as tmp, coleta.conectar() as db:
            pasta = Path(tmp)
            escuta = pasta / "exemplo.parquet"
            db.sql("""select horario as listened_at, horario as created, 42::bigint as user_id,
                      'Artista' as artist_name, 1::bigint as artist_credit_id, 'r' as recording_msid
                      from (values (timestamp '2026-12-05 23:59:59'),
                                   (timestamp '2026-12-06 00:00:00')) s(horario)""").write_parquet(str(escuta))
            ficha = gravar_lote(pasta, 1, escuta)
            with patch.object(coleta, "BRUTOS", pasta):
                for d in (5, 6):
                    inicio = date(2026, 12, d)
                    destino = pasta / str(inicio)
                    destino.mkdir()
                    resumo = coleta.preparar_lote(db, ficha, destino, date(2026, 12, d + 1), inicio)
                    self.assertEqual(resumo["escutas"], 1)
                    dias = db.sql("select ouvido_utc::date from read_parquet(?)",
                                  params=[str(destino / resumo["arquivo"])]).fetchall()
                    self.assertEqual(dias, [(inicio,)])

    def test_conferir_cobertura_detecta_lacuna_entre_lotes(self):
        intervalos = [
            {"inicio_envios": "2026-12-03T00:00:00+00:00", "fim_envios": "2026-12-03T10:00:00+00:00"},
            {"inicio_envios": "2026-12-03T11:00:00+00:00", "fim_envios": "2026-12-04T00:00:00+00:00"},
        ]
        with self.assertRaisesRegex(RuntimeError, "Faltam lotes"):
            coleta.conferir_cobertura(intervalos, date(2026, 12, 4), date(2026, 12, 3))

    def test_baixar_rejeita_sha256_divergente(self):
        conteudo = b"lote-corrompido"
        hash_esperado = "0" * 64
        assert hashlib.sha256(conteudo).hexdigest() != hash_esperado

        def resposta_falsa(req, timeout=60):
            url = req if isinstance(req, str) else req.full_url
            if url.endswith(".sha256"):
                return RespostaFalsa(f"{hash_esperado}  lote.tar\n".encode())
            if getattr(req, "method", None) == "HEAD":
                return RespostaFalsa(headers={
                    "Content-Length": str(len(conteudo)),
                    "Last-Modified": "Wed, 03 Dec 2026 01:00:00 GMT",
                })
            return RespostaFalsa(conteudo, status=206, headers={
                "Content-Range": f"bytes 0-{len(conteudo) - 1}/{len(conteudo)}"
            })

        with tempfile.TemporaryDirectory() as tmp, patch.object(lotes, "BRUTOS", Path(tmp)):
            with patch.object(lotes, "urlopen", side_effect=resposta_falsa):
                with self.assertRaisesRegex(ValueError, "SHA-256 divergente"):
                    lotes.baixar((9999, "https://example.invalid/lote.tar"))
            self.assertFalse((Path(tmp) / "9999/lote.tar").exists())
            self.assertFalse((Path(tmp) / "9999/origem.json").exists())


if __name__ == "__main__":
    unittest.main()
