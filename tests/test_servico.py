"""Testa o contrato HTTP sobre o binário distribuído no repositório."""
import hashlib
import json
import os
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import joblib
import numpy as np
import uvicorn

from src.dados.lotes import salvar_json
from src.modelos.recomendador import compactar_modelo
from src.servico.app import RAIZ, criar_app


def subir_app(app):
    soquete = socket.socket()
    soquete.bind(("127.0.0.1", 0))
    url = "http://127.0.0.1:" + str(soquete.getsockname()[1])
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [soquete]}, daemon=True)
    thread.start()
    prazo = monotonic() + 8
    while not server.started:
        if not thread.is_alive() or monotonic() > prazo:
            soquete.close()
            raise RuntimeError("A API de teste não iniciou")
        sleep(.02)
    return url, server, thread, soquete


class TesteServico(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.url, cls.server, thread, soquete = subir_app(criar_app(pasta_diario=Path(cls.enterClassContext(tempfile.TemporaryDirectory()))))
        cls.addClassCleanup(soquete.close)
        cls.addClassCleanup(thread.join, 5)
        cls.addClassCleanup(setattr, cls.server, "should_exit", True)

    def consulta(self, rota, artistas=None):
        req = Request(self.url + rota, data=json.dumps({"artistas": artistas}).encode() if artistas is not None else None,
                      headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=4) as resp:
            return json.load(resp)

    def test_api_carrega_campeao_e_indica_cinco_nomes_diferentes(self):
        trio = ["radiohead", "linkin park", self.consulta("/artistas?q=bjork")[0]["id"]]
        dados = self.consulta("/recomendacoes", trio)
        nomes = {x["id"] for x in dados["sugestoes"]}
        self.assertEqual(len(nomes), 5)
        self.assertTrue(nomes.isdisjoint(trio))
        self.assertEqual(dados["versao"], self.consulta("/saude")["versao"])
        self.assertEqual(dados["metodo"], self.consulta("/experimento")["validacao"]["campeao"])
        for sugestao in dados["sugestoes"]:
            with self.subTest(artista=sugestao["nome"]):
                self.assertEqual([c["artista"].lower() for c in sugestao["conexoes"]], trio)
                principal = next(c for c in sugestao["conexoes"] if c["artista"] == sugestao["artista_em_comum"])
                self.assertEqual(principal["ouvintes_em_comum"], sugestao["ouvintes_em_comum"])

    def test_api_informa_criterio_das_duas_ultimas_vagas(self):
        trio = ["linkin park", "avenged sevenfold", "katy perry"]
        res = self.consulta("/recomendacoes", trio)
        self.assertEqual(res["vagas_trio"], self.consulta("/saude")["vagas_trio"])
        self.assertEqual(res["vagas_trio"], 2)
        self.assertEqual([s["criterio"] for s in res["sugestoes"]],
                         ["soma"] * 3 + ["afinidade_minima"] * 2)
        if res["versao"] == "3db7148c98d4":
            self.assertEqual([s["nome"] for s in res["sugestoes"][3:]], ["Paramore", "Green Day"])
        pisos = [min(c["afinidade"] for c in s["conexoes"]) for s in res["sugestoes"][3:]]
        self.assertGreaterEqual(pisos[0], pisos[1])
        self.assertGreater(pisos[1], 0)

    def test_lil_uzi_vert_expoe_quase_empate_no_modelo_publicado(self):
        selecao = self.consulta("/saude")
        if selecao["versao"] != "3db7148c98d4":
            self.skipTest("Exemplo observado na versão oficial de dezembro de 2026")
        dados = self.consulta("/recomendacoes", ["travis scott", "don toliver", "lil tecca"])
        uzi = next(s for s in dados["sugestoes"] if s["id"] == "lil uzi vert")
        conexoes = uzi["conexoes"]
        self.assertEqual([c["ouvintes_em_comum"] for c in conexoes], [189, 164, 90])
        self.assertEqual(max(conexoes, key=lambda c: c["contribuicao"])["artista"], "Lil Tecca")
        self.assertAlmostEqual(sum(c["contribuicao"] for c in conexoes), 1)
        self.assertTrue(all(0.33 < c["contribuicao"] < 0.34 for c in conexoes))

    def test_recusa_duplicatas_desconhecidos_e_quantidade_errada(self):
        for trio in (["radiohead"] * 3, ["radiohead", "linkin park", "artista-inexistente-teste"], ["radiohead"]):
            with self.subTest(trio=trio), self.assertRaises(HTTPError) as erro:
                self.consulta("/recomendacoes", trio)
            self.assertEqual(erro.exception.code, 422)

    def test_aceita_maiusculas_e_espacos_e_rejeita_duplicata_por_caixa(self):
        dados = self.consulta("/recomendacoes", [" Radiohead ", "LINKIN PARK", "Björk"])
        nomes = {x["id"] for x in dados["sugestoes"]}
        self.assertEqual(len(nomes), 5)
        self.assertTrue(nomes.isdisjoint({"radiohead", "linkin park", "björk"}))
        with self.assertRaises(HTTPError) as erro:
            self.consulta("/recomendacoes", ["Radiohead", "radiohead", "Björk"])
        self.assertEqual(erro.exception.code, 422)

    def test_busca_por_multiplos_termos_encontra_artista_com_nome_intermediario(self):
        for consulta in ("johann bach", "bach johann"):
            with self.subTest(q=consulta):
                achados = self.consulta("/artistas?" + urlencode({"q": consulta}))
                self.assertIn("johann sebastian bach", [item["id"] for item in achados])
        linkin = self.consulta("/artistas?" + urlencode({"q": "linkin   park"}))
        self.assertEqual(linkin[0]["id"], "linkin park")
        self.assertEqual(self.consulta("/artistas?" + urlencode({"q": "johann inexistente"})), [])

    def test_experimento_usa_fallback_de_teste_em_resultados_base(self):
        selecao = json.loads((RAIZ / "modelos/selecao.json").read_text())
        validacao = (RAIZ / "resultados/validacao.json").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "base"
            res = Path(tmp) / "res"
            base.mkdir()
            res.mkdir()
            (base / "validacao.json").write_text(validacao)
            (base / "teste.json").write_text(json.dumps({
                "dia": "2026-12-04",
                "sha256": selecao["sha256"],
                "metodo": selecao["metodo"],
                "metricas": {"ouvintes": 10, "acertos": 2, "hit_rate_5": 0.2,
                             "artistas_recomendados": 5, "cobertura_catalogo": 0.0025,
                             "vagas_completadas_por_popularidade": 0},
            }))
            url, server, thread, soquete = subir_app(criar_app(resultados=res, resultados_base=base))
            try:
                with urlopen(url + "/experimento", timeout=4) as resp:
                    dados = json.load(resp)
                self.assertEqual(dados["teste"]["sha256"], selecao["sha256"])
                (base / "teste.json").write_text(json.dumps({"dia": "2026-12-04", "sha256": "0" * 64}))
                with urlopen(url + "/experimento", timeout=4) as resp:
                    dados = json.load(resp)
                self.assertIsNone(dados["teste"])
            finally:
                server.should_exit = True
                thread.join(5)
                soquete.close()

    def test_recarrega_modelo_diario_e_faz_fallback_para_oficial(self):
        oficial = json.loads((RAIZ / "modelos/selecao.json").read_text())
        nomes = ["Alfa", "Beta", "Gama", "Delta", "Épsilon", "Zeta", "Eta", "Teta"]
        ids = ["alfa", "beta", "gama", "delta", "épsilon", "zeta", "eta", "teta"]
        comum = np.zeros((8, 8), dtype=np.int32)
        np.fill_diagonal(comum, [30, 25, 20, 18, 16, 14, 12, 10])
        comum[0, 3] = comum[3, 0] = 8
        comum[1, 4] = comum[4, 1] = 6
        modelo_diario = compactar_modelo({
            "metodo": "cosseno",
            "ids": ids,
            "nomes": nomes,
            "publico": np.diag(comum).copy(),
            "comum": comum,
            "corte_utc": "2026-12-04",
        })

        with tempfile.TemporaryDirectory() as tmp:
            pasta_diario = Path(tmp) / "diario"
            pasta_diario.mkdir()
            url, server, thread, soquete = subir_app(criar_app(pasta_diario=pasta_diario))
            try:
                with urlopen(url + "/saude", timeout=4) as resp:
                    saude_inicial = json.load(resp)
                self.assertEqual(saude_inicial["origem"], "oficial")
                self.assertEqual(saude_inicial["versao"], oficial["sha256"][:12])
                self.assertEqual(saude_inicial["artistas"], 2000)
                with urlopen(url + "/experimento/atual", timeout=4) as resp:
                    self.assertEqual(json.load(resp)["origem"], "oficial")

                tmp_joblib = pasta_diario / "modelo.tmp"
                joblib.dump(modelo_diario, tmp_joblib, compress=3)
                with tmp_joblib.open("rb") as fd:
                    digest = hashlib.file_digest(fd, "sha256").hexdigest()
                nome_bin = f"campeao-2026-12-05-{digest[:12]}.joblib"
                os.replace(tmp_joblib, pasta_diario / nome_bin)
                salvar_json(pasta_diario / "atual.json", {
                    "arquivo": nome_bin,
                    "sha256": digest,
                    "metodo": "cosseno",
                    "catalogo": 8,
                    "corte_utc": "2026-12-04",
                    "dia_teste": "2026-12-05",
                    "origem": "diario",
                })

                with urlopen(url + "/saude", timeout=4) as resp:
                    saude_diario = json.load(resp)
                self.assertEqual(saude_diario["origem"], "diario")
                self.assertEqual(saude_diario["versao"], digest[:12])
                self.assertEqual(saude_diario["corte_utc"], "2026-12-04")
                self.assertEqual(saude_diario["dia_teste"], "2026-12-05")
                self.assertEqual(saude_diario["artistas"], 8)

                with self.assertRaises(HTTPError) as indisponivel:
                    urlopen(url + "/experimento/atual", timeout=4)
                self.assertEqual(indisponivel.exception.code, 404)

                ref = json.loads((pasta_diario / "atual.json").read_text())
                metrica = {"ouvintes": 10, "acertos": 2, "hit_rate_5": 0.2, "artistas_recomendados": 5,
                           "cobertura_catalogo": 0.625, "vagas_completadas_por_popularidade": 0}
                ref["avaliacao"] = {"validacao": {"cosseno": metrica}, "teste": metrica}
                salvar_json(pasta_diario / "atual.json", ref)
                with urlopen(url + "/experimento/atual", timeout=4) as resp:
                    relatorio = json.load(resp)
                self.assertEqual(relatorio["versao"], digest[:12])
                self.assertEqual(relatorio["validacao"]["catalogo"], 8)
                self.assertEqual(relatorio["validacao"]["metodos"], {"cosseno": metrica})
                self.assertEqual(relatorio["teste"]["metricas"], metrica)

                with urlopen(url + "/artistas?q=alfa", timeout=4) as resp:
                    busca = json.load(resp)
                self.assertEqual(busca[0]["id"], "alfa")

                req = Request(
                    url + "/recomendacoes",
                    data=json.dumps({"artistas": ["alfa", "beta", "gama"]}).encode(),
                    headers={"Content-Type": "application/json"},
                )
                with urlopen(req, timeout=4) as resp:
                    recs = json.load(resp)
                self.assertEqual(recs["versao"], digest[:12])
                self.assertEqual(len({s["id"] for s in recs["sugestoes"]}), 5)

                with urlopen(url + "/experimento", timeout=4) as resp:
                    exp = json.load(resp)
                self.assertEqual(exp["teste"]["sha256"], oficial["sha256"])

                # SHA-256 inválido mantém o último modelo válido carregado.
                salvar_json(pasta_diario / "atual.json", {
                    "arquivo": nome_bin,
                    "sha256": "0" * 64,
                    "metodo": "cosseno",
                    "catalogo": 8,
                    "corte_utc": "2026-12-04",
                    "dia_teste": "2026-12-05",
                    "origem": "diario",
                })
                with urlopen(url + "/saude", timeout=4) as resp:
                    saude_pos_erro = json.load(resp)
                self.assertEqual(saude_pos_erro["origem"], "diario")
                self.assertEqual(saude_pos_erro["versao"], digest[:12])

                # Remoção de atual.json volta imediatamente ao modelo oficial congelado.
                (pasta_diario / "atual.json").unlink()
                with urlopen(url + "/saude", timeout=4) as resp:
                    saude_fallback = json.load(resp)
                self.assertEqual(saude_fallback["origem"], "oficial")
                self.assertEqual(saude_fallback["versao"], oficial["sha256"][:12])
                self.assertEqual(saude_fallback["artistas"], 2000)
            finally:
                server.should_exit = True
                thread.join(5)
                soquete.close()
