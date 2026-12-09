import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix

from src.modelos.grade_beta import BETAS, ordenacoes, priorizar_nomes
from src.modelos.recomendador import CossenoPorTrio, explicar, ranking, vagas_publicadas
from src.servico.app import aplicar_nomes_exibicao


class GradeBetaENomes(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(12)
        x = rng.random((60, 35)) < .12
        x[0, :] = True
        self.indice = CossenoPorTrio(csr_matrix(x))
        self.ids = [f"id-{i}" for i in range(x.shape[1])]
        self.publico = x.sum(axis=0).astype(np.float32)
        self.modelo = dict(metodo="cosseno_assimetrico", indice=self.indice.com_beta(.2), publico=self.publico,
                           identidade_artista="mbid", ids=self.ids, nomes=self.ids.copy())

    def test_grade_equivale_ao_ranking_servido_para_todos_os_betas(self):
        raiz = self.indice.normas
        fatores = {b:(raiz,raiz) if b == .5 else (self.publico**(1-b), self.publico**b) for b in BETAS}
        for trio in (np.array([1,4,11]), np.array([12,32,7])):
            vistos = np.array([*trio,0,2,3,6])
            listas = ordenacoes(self.indice,fatores,trio,vistos)
            for b in BETAS:
                modelo = dict(self.modelo, indice=self.indice.com_beta(b))
                esperado, _ = ranking(modelo,trio,vistos,vagas_trio=vagas_publicadas(modelo))
                np.testing.assert_array_equal(listas[b], esperado)

    def test_nomes_e_exposicao_preservam_as_cinco_posicoes(self):
        trio = np.array([2,9,13])
        vistos = np.array([2,9,13,1,7,8])
        perfis = [(trio,vistos,set())]*2
        antes = explicar(self.modelo,trio)
        exp = priorizar_nomes(self.modelo,perfis,"mesmo-sha")
        self.assertEqual(exp["vagas_com_codigo"],10)
        self.assertEqual({r["mbid"] for r in exp["prioridades"]},{r["id"] for r in antes})
        self.assertTrue(all(r["vagas"]==2 for r in exp["prioridades"]))
        alvo = antes[0]["id"]
        with tempfile.TemporaryDirectory() as local:
            arq = Path(local)/"nomes.csv"
            with arq.open("w", newline="") as fp:
                escritor = csv.writer(fp)
                escritor.writerows([["mbid","nome","fonte"],[alvo,"Nome verificado","teste"]])
            aplicar_nomes_exibicao(self.modelo,arq)
        depois = explicar(self.modelo,trio)
        self.assertEqual(depois[0]["nome"],"Nome verificado")
        antes[0]["nome"] = "Nome verificado"
        self.assertEqual(antes, depois)
