"""O mesmo ranking serve a avaliação offline e as requisições da API."""
import unicodedata

import numpy as np


VAGAS_TRIO = 2


class CossenoPorTrio:
    """Índices binários internos. Cada linha de ouvinte é uma posição no índice."""
    def __init__(self, contagens):
        self.por_ouvinte = contagens.astype(np.int32)
        self.por_ouvinte.data.fill(1)
        self.por_artista = self.por_ouvinte.T.tocsr()
        self.normas = np.sqrt(np.diff(self.por_artista.indptr).astype(np.float32))

    def comuns(self, trio):
        # Só este bloco de três linhas é denso. O produto é o público em comum.
        return (self.por_artista[trio] @ self.por_ouvinte).toarray()

    def afinidades(self, trio, comuns=None):
        if comuns is None:
            comuns = self.comuns(trio)
        return comuns.astype(np.float32) / (self.normas[trio, None] * self.normas)

    def bytes_dos_indices(self):
        return self.normas.nbytes + sum(m.data.nbytes + m.indices.nbytes + m.indptr.nbytes
                                        for m in (self.por_ouvinte, self.por_artista))


def vagas_publicadas(modelo):
    return VAGAS_TRIO if modelo["metodo"] == "cosseno" else 0


def busca_normalizada(texto):
    return "".join(c for c in unicodedata.normalize("NFKD", texto.casefold())
                   if not unicodedata.combining(c)).strip()


def preparar_modelo(modelo):
    if modelo.get("metodo") == "cosseno" and "comum" in modelo and "similaridade" not in modelo:
        norma = np.sqrt(modelo["publico"].astype(np.float32))
        denominador = norma[:, None] * norma
        similaridade = np.zeros_like(denominador)
        np.divide(modelo["comum"].astype(np.float32), denominador, out=similaridade, where=denominador > 0)
        modelo["similaridade"] = similaridade
    return modelo


def compactar_modelo(modelo):
    if modelo.get("metodo") == "cosseno":
        return {chave: valor for chave, valor in modelo.items() if chave != "similaridade"}
    return dict(modelo)


def afinidades_do_trio(modelo, sementes, comuns=None):
    if "vetores" in modelo:
        pesos = modelo["vetores"][sementes] @ modelo["vetores"].T
        return np.maximum(pesos, 0, out=pesos)
    if "indice" in modelo:
        return modelo["indice"].afinidades(sementes, comuns)
    return preparar_modelo(modelo)["similaridade"][sementes]


def ranking(modelo, sementes, conhecidos=(), quantidade=5, *, vagas_trio=0):
    return _ranking(modelo, list(sementes), conhecidos, quantidade, vagas_trio)


def _ranking(modelo, sementes, conhecidos, quantidade, vagas_trio, afinidades=None):
    if not 0 <= vagas_trio <= quantidade:
        raise ValueError("O número de vagas do trio deve caber na lista solicitada.")
    disponiveis = np.ones(len(modelo["ids"]), dtype=bool)
    disponiveis[sementes] = False
    disponiveis[np.asarray(conhecidos, dtype=np.intp)] = False
    if modelo["metodo"] == "popularidade":
        melhores = np.flatnonzero(disponiveis)[:quantidade]
        return melhores, np.zeros(len(melhores), dtype=bool)
    if afinidades is None:
        afinidades = afinidades_do_trio(modelo, sementes)
    if "indice" in modelo:
        return selecionar_trio(afinidades, disponiveis, quantidade, vagas_trio)
    return ordenar_afinidades(afinidades, np.flatnonzero(disponiveis), quantidade, vagas_trio)


def selecionar_trio(afinidades, disponiveis, quantidade, vagas_trio):
    """Seleciona poucas vagas sem ordenar o catálogo inteiro. O primeiro índice desempata."""
    total = min(quantidade, np.count_nonzero(disponiveis))
    fixos = quantidade - vagas_trio if total == quantidade else total
    soma = afinidades.sum(axis=0)
    soma[~disponiveis] = -np.inf
    piso = None
    melhores = []
    extras = []
    for posicao in range(total):
        if posicao == fixos:
            piso = afinidades.min(axis=0)
            piso[~disponiveis] = 0
            piso[melhores] = 0
        if piso is not None and (maximo := piso.max()) > 0:
            empatados = np.flatnonzero(piso == maximo)
            indice = empatados[soma[empatados].argmax()]
            piso[indice] = 0
        else:
            indice = soma.argmax()
        melhores.append(indice)
        extras.append(soma[indice] <= 0)
        soma[indice] = -np.inf
    return np.asarray(melhores, dtype=np.intp), np.asarray(extras, dtype=bool)


def ordenar_afinidades(afinidades, indices, quantidade, vagas_trio):
    """Ordena os candidatos elegíveis, com os índices já em ordem de desempate."""
    soma = afinidades.sum(axis=0)
    ordem = indices[np.argsort(-soma[indices], kind="stable")]
    melhores = ordem[:quantidade]
    if vagas_trio and len(melhores) == quantidade:
        fixos = quantidade - vagas_trio
        restantes = ordem[fixos:]
        piso = afinidades[:, restantes].min(axis=0)
        candidatos = np.flatnonzero(piso > 0)
        # A ordem prévia já desempata pela soma e, depois, pelo catálogo.
        por_piso = candidatos[np.argsort(-piso[candidatos], kind="stable")[:vagas_trio]]
        escolhidos = restantes[por_piso]
        complemento = restantes[~np.isin(restantes, escolhidos)][:vagas_trio - len(escolhidos)]
        melhores = np.concatenate((ordem[:fixos], escolhidos, complemento))
    return melhores, soma[melhores] <= 0


def explicar(modelo, sementes):
    sementes = list(sementes)
    vagas = vagas_publicadas(modelo)
    comuns = afinidades = None
    if modelo["metodo"] != "popularidade":
        comuns = modelo["indice"].comuns(sementes) if "indice" in modelo else modelo["comum"][sementes]
        afinidades = afinidades_do_trio(modelo, sementes, comuns)
    indices, extras = _ranking(modelo, sementes, (), 5, vagas, afinidades)
    sugestoes = []
    for posicao, (indice, extra) in enumerate(zip(indices, extras)):
        afinidade = modelo["metodo"] != "popularidade" and not bool(extra)
        criterio = "popularidade"
        if afinidade:
            contagens = comuns[:, indice]
            pesos = afinidades[:, indice].astype(float)
            usa_minimo = len(indices) == 5 and posicao >= 5 - vagas and pesos.min() > 0
            criterio = "afinidade_minima" if usa_minimo else "soma"
            contribuicoes = pesos / pesos.sum()
            pos = int(np.argmax(pesos))
            origem = sementes[pos]
            n = int(contagens[pos])
        sugestoes.append({
            "id": modelo["ids"][indice], "nome": modelo["nomes"][indice],
            "criterio": criterio,
            "origem": "afinidade" if afinidade else "popularidade",
            "ouvintes": int(modelo["publico"][indice]),
            "artista_em_comum": modelo["nomes"][origem] if afinidade and n else None,
            "ouvintes_em_comum": n if afinidade and n else None,
            "conexoes": [
                {"artista": modelo["nomes"][semente], "ouvintes_em_comum": int(total),
                 "afinidade": float(peso), "contribuicao": float(parcela)}
                for semente, total, peso, parcela in zip(sementes, contagens, pesos, contribuicoes)
            ] if afinidade else [],
        })
    return sugestoes
