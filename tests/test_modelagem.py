"""Reproduz a separação entre seleção e teste com escutas inventadas em um diretório temporário."""
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import ExitStack
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import duckdb
import joblib
import numpy as np
from scipy.sparse import csr_matrix

from src.dados.lotes import salvar_json
from src.modelos import pipeline
from src.modelos.catalogo_amplo import recomendar
from src.modelos.recomendador import (CossenoPorTrio, afinidades_do_trio, compactar_modelo, explicar,
                                      preparar_modelo, ranking, vagas_publicadas)


class TesteModelagem(unittest.TestCase):
    def test_fallback_completa_lista_sem_repetir_artistas_conhecidos(self):
        modelo = dict(metodo="cosseno", ids=list(range(10)), similaridade=np.zeros((10, 10)))
        modelo["similaridade"][0, 7] = 1
        lista, fallback = ranking(modelo, [0, 1, 2], conhecidos=[3])
        self.assertEqual(lista.tolist(), [7, 4, 5, 6, 8])
        self.assertEqual(fallback.tolist(), [False, True, True, True, True])

    def test_duas_vagas_respeitam_top_tres_exclusoes_desempate_e_fallback(self):
        pesos = np.zeros((12, 12))
        pesos[:3, 3:6] = [[1], [1], [1]]
        pesos[:3, 6] = [1, 1, 0]
        pesos[:3, 7] = [0.9, 0.9, 0.1]
        pesos[:3, 8] = [0.4, 0.4, 0.4]
        pesos[:3, 9] = pesos[:3, 10] = [0.7, 0.4, 0.4]
        pesos[:3, 11] = 1
        modelo = dict(metodo="cosseno", ids=list(range(12)), similaridade=pesos)
        def lista(vagas):
            return ranking(modelo, [0, 1, 2], conhecidos=[11], vagas_trio=vagas)[0].tolist()
        self.assertEqual(lista(0), [3, 4, 5, 6, 7])
        self.assertEqual(lista(1), [3, 4, 5, 6, 9])
        self.assertEqual(lista(2), [3, 4, 5, 9, 10])
        # Só um dos artistas restantes se conecta aos três. Completa pela soma.
        pesos[2, 7:10] = 0
        self.assertEqual(lista(2), [3, 4, 5, 10, 6])
        pesos[2, 10] = 0
        self.assertEqual(lista(2), lista(0))

    def test_cosseno_sob_demanda_preserva_afinidades_desempates_e_preenchimento(self):
        escutas = np.eye(12, dtype=np.int32)
        escutas[0, [3, 4, 5, 7]] = 10
        escutas[1, [3, 4, 8]] = 3
        escutas[2, [3, 4, 9]] = 7
        presenca = (escutas > 0).astype(np.int32)
        comum = presenca.T @ presenca
        denso = preparar_modelo(dict(ids=list(range(12)), metodo="cosseno", comum=comum, publico=np.diag(comum)))
        esparso = CossenoPorTrio(csr_matrix(escutas))
        for trio in (np.array([0, 1, 2]), np.array([6, 10, 11])):
            conhecidos = np.union1d(trio, [5])
            livres = np.ones(12, dtype=bool)
            livres[conhecidos] = False
            afinidades = esparso.afinidades(trio)
            np.testing.assert_array_equal(afinidades, denso["similaridade"][trio])
            esperado, _ = ranking(denso, trio, conhecidos, vagas_trio=2)
            np.testing.assert_array_equal(recomendar(afinidades, livres, 12), esperado)

    def test_cosseno_assimetrico_inverte_a_ordem_dos_candidatos(self):
        escutas = np.zeros((42, 5), dtype=np.int32)
        escutas[:10, 0] = 1
        escutas[[0, 1, 2, 10], 1] = 1  # Três ouvintes em comum de um público de quatro.
        escutas[:6, 2] = 1
        escutas[10:40, 2] = 1          # Seis ouvintes em comum de um público de 36.
        escutas[40, 3] = escutas[41, 4] = 1
        presenca = csr_matrix(escutas)
        comum = escutas.T @ escutas
        denso = dict(ids=list(range(5)), comum=comum, publico=np.diag(comum))
        esparso = dict(ids=denso["ids"], indice=CossenoPorTrio(presenca))
        trio = [0, 3, 4]
        for metodo, esperada in (("cosseno", [1, 2]), ("cosseno_assimetrico", [2, 1])):
            with self.subTest(metodo=metodo):
                a = pipeline.ajustar(denso, presenca, metodo)
                b = pipeline.ajustar(esparso, presenca, metodo)
                np.testing.assert_allclose(b["indice"].afinidades(trio), a["similaridade"][trio], rtol=1e-6)
                for modelo in (a, b):
                    ordem, _ = ranking(modelo, trio, quantidade=2)
                    np.testing.assert_array_equal(ordem, esperada)
        self.assertEqual(vagas_publicadas(dict(metodo="cosseno_assimetrico")), 2)

    def test_artefato_denso_preserva_o_beta_do_treino_e_le_o_formato_anterior(self):
        comum = np.array([[10, 3], [3, 4]], dtype=np.int32)
        base = dict(ids=[0, 1], comum=comum, publico=np.diag(comum))
        with patch.object(pipeline, "BETA_ASSIMETRICO", 0.7):
            modelo = pipeline.ajustar(base, None, "cosseno_assimetrico")
        with tempfile.TemporaryDirectory() as tmp:
            arquivo = Path(tmp) / "modelo.joblib"
            joblib.dump(compactar_modelo(modelo), arquivo)
            salvo = joblib.load(arquivo)
        self.assertNotIn("similaridade", salvo)
        self.assertEqual(salvo["beta"], 0.7)
        reconstruido = preparar_modelo(dict(salvo))
        np.testing.assert_array_equal(reconstruido["similaridade"], modelo["similaridade"])
        self.assertAlmostEqual(reconstruido["similaridade"][0, 1], 3 / (10 ** 0.3 * 4 ** 0.7), places=6)
        del salvo["beta"]
        antigo = preparar_modelo(salvo)
        self.assertAlmostEqual(antigo["similaridade"][0, 1], 3 / (10 ** 0.8 * 4 ** 0.2), places=6)

    def test_catalogo_diario_inclui_artista_de_um_ouvinte_e_pontua_so_o_trio(self):
        with duckdb.connect() as db:
            db.execute("""create table perfil_ouvinte_mbid as
                select u as ouvinte, 'id-' || a as artista, 1 + u as total_escutas
                from range(11) artistas(a), range(7) ouvintes(u) where u < 1 + (a % 7)""")
            db.execute("create table nomes_mbid as select distinct artista as mbid, artista as nome from perfil_ouvinte_mbid")
            base, _, _, presenca = pipeline.ler_treino(db, usar_mbids=True, catalogo_completo=True)
        self.assertEqual(len(base["ids"]), 11)
        self.assertEqual(base["publico"][-1], 1)
        sementes = [0, 5, 10]
        for metodo in pipeline.METODOS + ("cosseno_assimetrico",):
            with self.subTest(metodo=metodo):
                modelo = preparar_modelo(compactar_modelo(pipeline.ajustar(base, presenca, metodo)))
                self.assertNotIn("similaridade", modelo)
                self.assertNotIn("comum", modelo)
                recomendados = explicar(modelo, sementes)
                self.assertEqual(len({r["id"] for r in recomendados}), 5)
                comum = (presenca.T @ presenca).toarray()
                denso = dict(base, metodo=metodo, comum=comum)
                del denso["indice"]
                if metodo == "svd":
                    vetores = modelo["vetores"]
                    denso["similaridade"] = np.maximum(vetores @ vetores.T, 0)
                    # BLAS pode arredondar empates de modo diferente dependendo do tamanho do bloco.
                    np.testing.assert_allclose(afinidades_do_trio(modelo, sementes), denso["similaridade"][sementes], atol=1e-6)
                else:
                    self.assertEqual(recomendados, explicar(denso, sementes))

    def test_compactar_e_preparar_modelo_cosseno(self):
        comum = np.array([[100, 10, 0], [10, 20, 5], [0, 5, 25]], dtype=np.int32)
        modelo = preparar_modelo(dict(
            metodo="cosseno",
            ids=["a", "b", "c"],
            nomes=["A", "B", "C"],
            publico=np.diag(comum).copy(),
            comum=comum,
        ))
        compacto = compactar_modelo(modelo)
        self.assertNotIn("similaridade", compacto)
        reconstruido = preparar_modelo(compacto)
        np.testing.assert_allclose(reconstruido["similaridade"], modelo["similaridade"], rtol=1e-6, atol=1e-6)

    def test_explicar_prioriza_maior_similaridade(self):
        # Semente 0 (mainstream): 100 ouvintes, 5 em comum com o candidato 3 (similaridade menor).
        # Semente 1 (nicho): 10 ouvintes, 4 em comum com o candidato 3 (similaridade maior).
        comum = np.zeros((8, 8), dtype=np.int32)
        np.fill_diagonal(comum, [100, 10, 20, 10, 8, 7, 6, 5])
        comum[0, 3] = comum[3, 0] = 5
        comum[1, 3] = comum[3, 1] = 4
        modelo = preparar_modelo(dict(
            metodo="cosseno",
            ids=[f"art-{i}" for i in range(8)],
            nomes=[f"Art {i}" for i in range(8)],
            publico=np.diag(comum).copy(),
            comum=comum,
        ))
        sugestoes = explicar(modelo, [0, 1, 2])
        self.assertEqual(sugestoes[0]["id"], "art-3")
        self.assertEqual(sugestoes[0]["artista_em_comum"], "Art 1")
        self.assertEqual(sugestoes[0]["ouvintes_em_comum"], 4)
        conexoes = sugestoes[0]["conexoes"]
        self.assertEqual([(c["artista"], c["ouvintes_em_comum"]) for c in conexoes],
                         [("Art 0", 5), ("Art 1", 4), ("Art 2", 0)])
        pesos = modelo["similaridade"][:3, 3]
        np.testing.assert_allclose([c["contribuicao"] for c in conexoes], pesos / pesos.sum())
        for sugestao in sugestoes[1:]:
            self.assertEqual(sugestao["origem"], "popularidade")
            self.assertEqual(sugestao["conexoes"], [])

    def test_relatorio_compativel_tolera_svd_mas_exige_exatidao_nos_demais(self):
        base = {
            "dia": "2026-12-03",
            "fim_treino_exclusivo": "2026-12-03",
            "catalogo": 2000,
            "campeao": "cosseno",
            "metodos": {
                "popularidade": {"ouvintes": 100, "acertos": 10, "hit_rate_5": 0.1},
                "cosseno": {"ouvintes": 100, "acertos": 20, "hit_rate_5": 0.2},
                "svd": {"ouvintes": 100, "acertos": 15, "hit_rate_5": 0.15},
            },
        }
        svd_proximo = json.loads(json.dumps(base))
        svd_proximo["metodos"]["svd"]["acertos"] = 14
        svd_proximo["metodos"]["svd"]["hit_rate_5"] = 0.1495
        self.assertTrue(pipeline.relatorio_compativel(base, svd_proximo))

        cosseno_diferente = json.loads(json.dumps(base))
        cosseno_diferente["metodos"]["cosseno"]["acertos"] = 21
        self.assertFalse(pipeline.relatorio_compativel(base, cosseno_diferente))

        campeao_diferente = json.loads(json.dumps(base))
        campeao_diferente["campeao"] = "svd"
        self.assertFalse(pipeline.relatorio_compativel(base, campeao_diferente))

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
            alteracoes.enter_context(patch.dict(os.environ, {"MLFLOW_TRACKING_URI": ""}))
            alteracoes.enter_context(patch.multiple(pipeline, INICIO=inicio, VALIDACAO=validacao,
                                     TESTE=teste, DADOS=dados, MODELOS=raiz / "modelos", RESULTADOS=raiz / "resultados"))
            # Doze ouvintes, cada um conhece seis artistas em um catálogo de doze.
            with duckdb.connect() as db:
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
                        aprovado.execute("""create table escutas_treino as select u as ouvinte,
                            'art' || ((u+j)%12) as artista, 'Art ' || ((u+j)%12) as artista_exibicao,
                            ?::timestamp as ouvido_utc, ?::timestamp as recebido_utc, ?::timestamp as publicado_utc
                            from range(12) a(u) cross join range(6) b(j)""", [inicio, inicio, inicio])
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
