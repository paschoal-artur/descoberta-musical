"""Testa o contrato HTTP sobre o binário distribuído no repositório."""
import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import uvicorn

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
        cls.url, cls.server, thread, soquete = subir_app(criar_app())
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
