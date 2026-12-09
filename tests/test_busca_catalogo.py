"""A busca de artistas distingue identidades mesmo quando os rótulos coincidem."""
import hashlib
from pathlib import Path
import tempfile
import unittest

import joblib

from src.servico.app import _carregar_estado, buscar_artistas


class TesteBuscaCatalogo(unittest.TestCase):
    def setUp(self):
        self.ids = [f"abc0000{i}-0000-4000-8000-00000000000{i}" for i in range(7)]
        nomes = ["Weezer", self.ids[1], "Wham!", "W", "W", "Björk", "Slowdive"]
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "artistas.joblib"
            joblib.dump({"metodo": "popularidade", "identidade_artista": "mbid", "ids": self.ids,
                         "nomes": nomes, "publico": [20, 19, 12, 2, 1, 1, 1]}, arquivo)
            ref = {"arquivo": arquivo.name, "sha256": hashlib.sha256(arquivo.read_bytes()).hexdigest()}
            self.estado = _carregar_estado(arquivo.parent, ref, origem_padrao="oficial")

    def test_inicial_lista_os_prefixos_por_publico(self):
        res = buscar_artistas(self.estado, " w ", 3)
        self.assertEqual([i["nome"] for i in res], ["Weezer", "Wham!", "W"])
        self.assertNotIn("ouvintes_homonimo", res[0])

    def test_busca_exata_preserva_cada_homonimo(self):
        res = buscar_artistas(self.estado, "W", 8, exata=True)
        self.assertEqual([i["id"] for i in res], self.ids[3:5])
        self.assertEqual([i["ouvintes_homonimo"] for i in res], [2, 1])
        self.assertNotIn("w", self.estado["por_id"])

    def test_id_sem_nome_so_aparece_na_consulta_ao_codigo_completo(self):
        for q in ("a", "abc0", ""):
            self.assertNotIn(self.ids[1], [i["id"] for i in buscar_artistas(self.estado, q, 8)])
        self.assertEqual(buscar_artistas(self.estado, self.ids[1].upper(), 8)[0]["id"], self.ids[1])

    def test_nomes_longos_admitem_acentos_e_busca_parcial(self):
        self.assertEqual(buscar_artistas(self.estado, "bjork", 1)[0]["nome"], "Björk")
        self.assertEqual(buscar_artistas(self.estado, "owdi", 1)[0]["nome"], "Slowdive")
