"""Testa o contrato HTTP sobre o binário distribuído no repositório."""
import json
import socket
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from time import monotonic, sleep

import uvicorn

from src.servico.app import criar_app


class TesteServico(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        soquete = socket.socket()
        soquete.bind(("127.0.0.1", 0))
        cls.url = "http://127.0.0.1:" + str(soquete.getsockname()[1])
        cls.server = uvicorn.Server(uvicorn.Config(criar_app(), log_level="error"))
        thread = threading.Thread(target=cls.server.run, kwargs={"sockets": [soquete]}, daemon=True)
        thread.start()
        cls.addClassCleanup(soquete.close)
        cls.addClassCleanup(thread.join, 5)
        cls.addClassCleanup(setattr, cls.server, "should_exit", True)
        prazo = monotonic() + 8
        while not cls.server.started:
            if not thread.is_alive() or monotonic() > prazo:
                raise RuntimeError("A API de teste não iniciou")
            sleep(.02)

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

    def test_recusa_duplicatas_desconhecidos_e_quantidade_errada(self):
        for trio in (["radiohead"] * 3, ["radiohead", "linkin park", "artista-inexistente-teste"], ["radiohead"]):
            with self.subTest(trio=trio), self.assertRaises(HTTPError) as erro:
                self.consulta("/recomendacoes", trio)
            self.assertEqual(erro.exception.code, 422)
