"""Reproduz a separação entre seleção e teste com escutas inventadas em um diretório temporário."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import ExitStack
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import duckdb
import numpy as np

from src.dados.lotes import salvar_json
from src.modelos import pipeline
from src.modelos.recomendador import ranking


class TesteModelagem(unittest.TestCase):
    def test_fallback_completa_lista_sem_repetir_artistas_conhecidos(self):
        modelo = dict(metodo="cosseno", ids=list(range(10)), similaridade=np.zeros((10, 10)))
        modelo["similaridade"][0, 7] = 1
        lista, fallback = ranking(modelo, [0, 1, 2], conhecidos=[3])
        self.assertEqual(lista.tolist(), [7, 4, 5, 6, 8])
        self.assertEqual(fallback.tolist(), [False, True, True, True, True])

    def test_dia_aberto_bloqueia_leitura_do_banco(self):
        with self.assertRaisesRegex(ValueError, "em curso"):
            pipeline.banco_aprovado(date(2100, 1, 1))

    def test_mesmo_binario_e_uma_unica_selecao_ate_o_teste(self):
        inicio = date(2020, 1, 1)
        validacao = inicio + timedelta(days=4)
        teste = validacao + timedelta(days=1)
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as alteracoes:
            raiz = Path(tmp)
            dados = raiz / "dados"
            alteracoes.enter_context(patch.multiple(pipeline, INICIO=inicio, VALIDACAO=validacao,
                                     TESTE=teste, DADOS=dados, MODELOS=raiz / "modelos", RESULTADOS=raiz / "resultados"))
            historico = dados / f"de-{inicio}-ate-{teste}-exclusivo"
            historico.mkdir(parents=True)
            # Doze ouvintes, cada um conhece seis artistas em um catálogo de doze.
            with duckdb.connect() as db:
                db.sql("""create table treino as select u as ouvinte, 'art' || ((u+j)%12) as artista,
                          (6-j) as total_escutas from range(12) a(u) cross join range(6) b(j)""")
                db.sql("select ouvinte, artista, ?::date as ouvido_utc, ?::date as publicado_utc from treino",
                       params=[inicio, inicio]).write_parquet(str(historico / "1.parquet"))
                salvar_json(historico / "manifesto.json", dict(fim_exclusivo=str(teste), lotes=[{"lote": 1}]))
                for dia in (validacao, teste):
                    diario = dados / "diario" / str(dia)
                    diario.mkdir(parents=True)
                    db.sql("""select u as ouvinte, 'art' || ((u+6)%12) as artista, ?::date as ouvido_utc
                              from range(12) a(u)""", params=[dia]).write_parquet(str(diario / "2.parquet"))
                    salvar_json(diario / "manifesto.json", dict(fim_exclusivo=str(dia+timedelta(days=1)), lotes=[{"lote": 2}]))
                    pasta = dados / "dbt" / str(dia)
                    pasta.mkdir(parents=True)
                    with duckdb.connect(str(pasta / "musica.duckdb")) as aprovado:
                        aprovado.execute("""create table perfil_ouvinte_artista as select u as ouvinte,
                            'art' || ((u+j)%12) as artista, 6-j as total_escutas
                            from range(12) a(u) cross join range(6) b(j)""")
                    salvar_json(pasta / "atual.json", dict(dia=str(dia), banco="musica.duckdb"))
            pipeline.executar("validar")
            escolha = json.loads((pipeline.MODELOS / "selecao.json").read_text())
            with patch.object(pipeline, "ajustar", side_effect=AssertionError("O teste tentou retreinar")):
                pipeline.executar("testar")
                pipeline.executar("testar")
            final = json.loads((pipeline.RESULTADOS / "teste.json").read_text())
            self.assertEqual(final["dia"], str(teste))
            self.assertEqual(final["sha256"], escolha["sha256"])
            self.assertEqual(final["metricas"]["ouvintes"], 12)
            self.assertEqual(final["metodo"], escolha["metodo"])
            self.assertEqual(pipeline.sha256(pipeline.MODELOS / escolha["arquivo"]), escolha["sha256"])
            with sqlite3.connect(pipeline.MODELOS / "mlflow/experimentos.db") as db:
                self.assertEqual(db.execute("select count(*) from runs where status='FINISHED'").fetchone()[0], 5)
