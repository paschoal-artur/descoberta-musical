"""Um TAR vazio entre dois TARs com escutas não pode apagar a origem do próximo lote."""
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
                                  params=[str(destino / "1.parquet")]).fetchall()
                    self.assertEqual(dias, [(inicio,)])


if __name__ == "__main__":
    unittest.main()
