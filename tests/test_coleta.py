"""Um TAR vazio entre dois TARs com escutas não pode apagar a origem do próximo lote."""
import io
import sys
import tarfile
import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
