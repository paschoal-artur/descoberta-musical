"""Um TAR vazio entre dois TARs com escutas não pode apagar a origem do próximo lote."""
import hashlib
import io
import json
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
import transformar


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

    def test_organizar_omite_bytes_parquet_do_manifesto_mas_mantem_na_ficha_local(self):
        with tempfile.TemporaryDirectory() as tmp, coleta.conectar() as db:
            raiz = Path(tmp)
            brutos = raiz / "brutos"
            proc = raiz / "proc"
            fixos = raiz / "fixos.json"
            fixos.write_text("[]")
            escuta = raiz / "exemplo.parquet"
            db.sql("""SELECT TIMESTAMP '2026-12-05 12:00:00' AS listened_at,
                      TIMESTAMP '2026-12-05 12:05:00' AS created, 11::BIGINT AS user_id,
                      'Artista' AS artist_name, 25::BIGINT AS artist_credit_id,
                      'gravacao' AS recording_msid""").write_parquet(str(escuta))
            pasta_lote = brutos / "2831"
            pasta_lote.mkdir(parents=True)
            nome_tar = "listenbrainz-spark-dump-2831-20261206-000003-incremental.tar"
            with tarfile.open(pasta_lote / nome_tar, "w") as tar:
                for campo, valor in (("START_TIMESTAMP", b"2026-12-05T00:00:00+00:00"),
                                     ("END_TIMESTAMP", b"2026-12-06T00:00:00+00:00")):
                    membro = tarfile.TarInfo(campo)
                    membro.size = len(valor)
                    tar.addfile(membro, io.BytesIO(valor))
                tar.add(escuta, arcname="0.parquet")
            sha = hashlib.sha256((pasta_lote / nome_tar).read_bytes()).hexdigest()
            (pasta_lote / "origem.json").write_text(json.dumps({
                "lote": 2831, "arquivo": nome_tar, "sha256": sha,
                "publicado_utc": "2026-12-06T01:00:00+00:00",
            }))
            destino = proc / "diario/2026-12-05"
            with patch.multiple(coleta, BRUTOS=brutos, PROCESSADOS=proc, FIXOS=fixos):
                coleta.organizar(date(2026, 12, 6), date(2026, 12, 5), destino)
            manifesto = json.loads((destino / "manifesto.json").read_text())
            self.assertNotIn("bytes_parquet", manifesto["lotes"][0])
            ficha_local = json.loads((destino / f"v{coleta.VERSAO}/2831.json").read_text())
            self.assertGreater(ficha_local["bytes_parquet"], 0)

    def test_preparar_lote_recalcula_quando_publicado_utc_muda(self):
        with tempfile.TemporaryDirectory() as tmp, coleta.conectar() as db:
            pasta = Path(tmp)
            escuta = pasta / "exemplo.parquet"
            db.sql("""SELECT TIMESTAMP '2026-12-01 12:00:00' AS listened_at,
                      TIMESTAMP '2026-12-01 13:00:00' AS created, 11::BIGINT AS user_id,
                      'Artista' AS artist_name, 25::BIGINT AS artist_credit_id,
                      'gravacao' AS recording_msid""").write_parquet(str(escuta))
            ficha = gravar_lote(pasta, 1, escuta)
            with patch.object(coleta, "BRUTOS", pasta):
                meta1 = coleta.preparar_lote(db, ficha, pasta, coleta.TESTE)
                ficha_atualizada = dict(ficha, publicado_utc="2026-12-03T08:00:00+00:00")
                meta2 = coleta.preparar_lote(db, ficha_atualizada, pasta, coleta.TESTE)
                self.assertEqual(meta2["publicado_utc"], "2026-12-03T08:00:00+00:00")
                pub = db.execute("SELECT publicado_utc FROM read_parquet(?)",
                                 [str(pasta / meta2["arquivo"])]).fetchone()[0]
                self.assertEqual(pub.isoformat(), "2026-12-03T08:00:00")

    def test_transformar_publicar_valida_banco_e_testes_aprovados(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(transformar, "PROCESSADOS", Path(tmp)):
            fim = date(2026, 12, 5)
            versao = "a" * 32
            pasta = transformar.diretorio(fim, versao)
            (pasta / "target").mkdir(parents=True)
            aprovado = {
                "dia": "2026-12-04",
                "banco": f"versoes/{versao}/musica.duckdb",
                "testes": f"versoes/{versao}/target/run_results.json",
            }
            lotes.salvar_json(pasta / "aprovado.json", aprovado)
            lotes.salvar_json(pasta / "target/run_results.json",
                              {"results": [{"unique_id": "test.a", "status": "pass"}]})
            with self.assertRaises(FileNotFoundError):
                transformar.publicar(fim, versao, "run-1")

            (pasta / "musica.duckdb").write_bytes(b"duckdb-ok")
            lotes.salvar_json(pasta / "target/run_results.json",
                              {"results": [{"unique_id": "test.a", "status": "fail"}]})
            with self.assertRaisesRegex(ValueError, "não aprovou"):
                transformar.publicar(fim, versao, "run-2")

            lotes.salvar_json(pasta / "target/run_results.json",
                              {"results": [{"unique_id": "test.a", "status": "pass"}]})
            transformar.publicar(fim, versao, "run-3")
            atual = json.loads((pasta.parent.parent / "atual.json").read_text())
            self.assertEqual(atual["execucao_airflow"], "run-3")
            self.assertEqual(atual["banco"], aprovado["banco"])


if __name__ == "__main__":
    unittest.main()
