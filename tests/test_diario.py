import json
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

    def test_publicacao_diaria_promove_valida_e_poda_binarios_antigos(self):
        resultados = {
            "popularidade": {"acertos": 10, "hit_rate_5": 0.10},
            "cosseno": {"acertos": 20, "hit_rate_5": 0.20},
        }
        teste_ok = {"ouvintes": 100, "acertos": 15, "hit_rate_5": 0.15}
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            destino = raiz / "diario"
            for offset in range(4):
                teste = date(2026, 12, 4) + timedelta(days=offset)
                validacao = teste - diario.DIA
                binario = raiz / f"modelo-{offset}.joblib"
                binario.write_bytes(f"conteudo-{offset}".encode())
                res = diario.publicar_campeao(
                    binario, "cosseno", validacao, teste, 2000, resultados, teste_ok, pasta_publicacao=destino
                )
                self.assertTrue(res["promovido"])
                self.assertEqual(res["motivo"], "promovido")

            atual = json.loads((destino / "atual.json").read_text())
            self.assertEqual(atual["dia_teste"], "2026-12-07")
            self.assertEqual(atual["corte_utc"], "2026-12-06")
            self.assertEqual(atual["inicio_treino_utc"], "2026-11-29")
            self.assertEqual(atual["janela_dias"], 7)
            self.assertEqual(atual["origem"], "diario")
            self.assertEqual(atual["avaliacao"], {"validacao": resultados, "teste": teste_ok})
            self.assertEqual(pipeline.sha256(destino / atual["arquivo"]), atual["sha256"])

            mantidos = sorted(p.name for p in destino.glob("campeao-*.joblib"))
            self.assertEqual(len(mantidos), 3)
            self.assertIn(atual["arquivo"], mantidos)
            self.assertFalse(any("2026-12-04" in nome for nome in mantidos))

            # Não retrocede para uma data de teste mais antiga.
            antigo = raiz / "antigo.joblib"
            antigo.write_bytes(b"antigo")
            recusado_data = diario.publicar_campeao(
                antigo, "cosseno", date(2026, 12, 5), date(2026, 12, 6), 2000, resultados, teste_ok, pasta_publicacao=destino
            )
            self.assertFalse(recusado_data["promovido"])
            self.assertEqual(recusado_data["motivo"], "dia_mais_recente_ja_publicado")
            self.assertEqual(json.loads((destino / "atual.json").read_text())["dia_teste"], "2026-12-07")

            # Bloqueia candidato que não supera popularidade ou não acerta no teste.
            novo = raiz / "novo.joblib"
            novo.write_bytes(b"novo")
            recusado_pop = diario.publicar_campeao(
                novo,
                "popularidade",
                date(2026, 12, 7),
                date(2026, 12, 8),
                2000,
                resultados,
                teste_ok,
                pasta_publicacao=destino,
            )
            self.assertFalse(recusado_pop["promovido"])
            self.assertEqual(recusado_pop["motivo"], "criterio_qualidade_nao_atingido")

            recusado_teste = diario.publicar_campeao(
                novo,
                "cosseno",
                date(2026, 12, 7),
                date(2026, 12, 8),
                2000,
                resultados,
                {"ouvintes": 100, "acertos": 0, "hit_rate_5": 0.0},
                pasta_publicacao=destino,
            )
            self.assertFalse(recusado_teste["promovido"])
            self.assertEqual(recusado_teste["motivo"], "criterio_qualidade_nao_atingido")

    def test_janela_deslizante_limita_treino_a_sete_dias_e_descarta_historico_antigo(self):
        inicio, primeiro = date(2020, 11, 29), date(2020, 12, 4)
        teste = date(2020, 12, 13)
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(pipeline, INICIO=inicio, TESTE=primeiro, DADOS=Path(tmp)):
            self.assertEqual(diario.inicio_treino(date(2020, 12, 3)), date(2020, 11, 29))
            self.assertEqual(diario.inicio_treino(date(2020, 12, 7)), date(2020, 11, 30))
            self.assertEqual(diario.inicio_treino(date(2020, 12, 12)), date(2020, 12, 5))

            dados = pipeline.DADOS
            # Não cria `historico` nem `2020-12-04` para garantir que são descartados após 7 dias.
            for dia_num in range(5, 14):
                dia = date(2020, 12, dia_num)
                pasta = dados / "diario" / str(dia)
                pasta.mkdir(parents=True)
                salvar_json(pasta / "manifesto.json", {"fim_exclusivo": str(dia + diario.DIA), "lotes": [{"lote": dia_num}]})
                banco = dados / "dbt" / str(dia)
                banco.mkdir(parents=True)
                (banco / "dia.duckdb").touch()
                salvar_json(banco / "atual.json", {"dia": str(dia), "banco": "dia.duckdb"})

            arquivos, recibos = diario.fontes(teste)
            esperados_treino = [dados / f"diario/2020-12-{d:02d}" for d in range(5, 12)]
            self.assertEqual([Path(a).parent for a in arquivos], esperados_treino)
            self.assertEqual(len(arquivos), 7)
            self.assertNotIn("diario/2020-12-04", recibos)
            self.assertEqual(set(recibos), {f"diario/2020-12-{d:02d}" for d in range(5, 14)})
