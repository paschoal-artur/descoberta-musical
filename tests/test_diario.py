import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import duckdb
import numpy as np
from scipy.sparse import csr_matrix

from src.dados.lotes import salvar_json
from src.modelos import diario, pipeline


class TesteDiario(unittest.TestCase):
    def test_treino_expande_sem_repetir_dia_do_historico_nem_incluir_validacao(self):
        inicio, primeiro = date(2020, 11, 29), date(2020, 12, 4)
        teste = primeiro + timedelta(days=3)
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(pipeline, INICIO=inicio, TESTE=primeiro, DADOS=Path(tmp)):
            dados = pipeline.DADOS
            historico = dados / f"de-{inicio}-ate-{primeiro}-exclusivo"
            historico.mkdir()
            salvar_json(historico / "manifesto.json", {"fim_exclusivo": str(primeiro), "lotes": [{"lote": 1}]})
            for atraso in range(-1, 4):
                dia = primeiro + timedelta(days=atraso)
                pasta = dados / "diario" / str(dia)
                pasta.mkdir(parents=True)
                salvar_json(pasta / "manifesto.json", {"fim_exclusivo": str(dia + diario.DIA), "lotes": [{"lote": 2}]})
                banco = dados / "dbt" / str(dia)
                banco.mkdir(parents=True)
                (banco / "dia.duckdb").touch()
                salvar_json(banco / "atual.json", {"dia": str(dia), "banco": "dia.duckdb"})
            arquivos, recibos = diario.fontes(teste)
            self.assertEqual([Path(a).parent for a in arquivos], [historico, dados / "diario/2020-12-04", dados / "diario/2020-12-05"])
            self.assertIn("diario/2020-12-07", recibos)
            self.assertEqual(len(diario.fontes(teste - diario.DIA)[0]), 2)

    def test_avaliacao_diaria_considera_somente_escutas_posteriores_e_publicadas_a_tempo(self):
        dia = date(2020, 12, 5)
        with tempfile.TemporaryDirectory() as tmp, patch.object(pipeline, "DADOS", Path(tmp)), duckdb.connect() as db:
            pasta = Path(tmp) / "diario" / str(dia)
            pasta.mkdir(parents=True)
            salvar_json(pasta / "manifesto.json", {"fim_exclusivo": "2020-12-06", "lotes": [{"lote": 1}]})
            ids = list("abcdefghij")
            db.execute("create table catalogo (artista varchar, indice integer)")
            db.executemany("insert into catalogo values (?, ?)", [(a, i) for i, a in enumerate(ids)])
            db.sql("""select 1 as ouvinte, artista, ouvido::timestamp as ouvido_utc,
                      publicado::timestamp as publicado_utc, recebido::timestamp as recebido_utc
                      from (values
                      ('d','2020-12-05 08:59:59','2020-12-06 08:00','2020-12-05 09:00'),
                      ('e','2020-12-05 09:00','2020-12-06 08:59:59','2020-12-05 09:01'),
                      ('f','2020-12-05 23:59:59','2020-12-06 09:00','2020-12-06 00:00'),
                      ('g','2020-12-05 12:00','2020-12-06 12:00','2020-12-06 10:00'),
                      ('h','2020-12-06 00:00','2020-12-06 08:00','2020-12-06 00:01'))
                      v(artista, ouvido, publicado, recebido)""").write_parquet(str(pasta / "1.parquet"))
            contagens = csr_matrix([[1, 1, 1, 0, 0, 0, 0, 0, 0, 0]])
            args = (db, dia, {"ids": ids}, np.array([1]), contagens)
            self.assertEqual(pipeline.montar_avaliacao(*args, hora_previsao=diario.HORA)[0][2], {4})
            self.assertEqual(pipeline.montar_avaliacao(*args)[0][2], {3, 4, 5, 6})
