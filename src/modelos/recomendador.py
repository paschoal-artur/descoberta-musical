"""O mesmo ranking serve a avaliação offline e as requisições da API."""
import unicodedata

import numpy as np


VAGAS_TRIO = 2


def vagas_publicadas(modelo):
    return VAGAS_TRIO if modelo["metodo"] == "cosseno" else 0


def busca_normalizada(texto):
    return "".join(c for c in unicodedata.normalize("NFKD", texto.casefold())
                   if not unicodedata.combining(c)).strip()


def preparar_modelo(modelo):
    if modelo.get("metodo") == "cosseno" and "similaridade" not in modelo:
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


def ranking(modelo, sementes, conhecidos=(), quantidade=5, *, vagas_trio=0):
    if not 0 <= vagas_trio <= quantidade:
        raise ValueError("O número de vagas do trio deve caber na lista solicitada.")
    disponiveis = np.ones(len(modelo["ids"]), dtype=bool)
    disponiveis[list(sementes)] = False
    disponiveis[list(conhecidos)] = False
    indices = np.flatnonzero(disponiveis)  # ordem do catálogo para desempates
    if modelo["metodo"] == "popularidade":
        melhores = indices[:quantidade]
        return melhores, np.zeros(len(melhores), dtype=bool)
    preparar_modelo(modelo)
    afinidades = modelo["similaridade"][list(sementes)]
    return ordenar_afinidades(afinidades, indices, quantidade, vagas_trio)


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
    preparar_modelo(modelo)
    vagas = vagas_publicadas(modelo)
    indices, extras = ranking(modelo, sementes, vagas_trio=vagas)
    sugestoes = []
    for posicao, (indice, extra) in enumerate(zip(indices, extras)):
        afinidade = modelo["metodo"] != "popularidade" and not bool(extra)
        contagens = modelo["comum"][list(sementes), indice]
        criterio = "popularidade"
        if afinidade:
            pesos = modelo["similaridade"][list(sementes), indice].astype(float)
            usa_minimo = len(indices) == 5 and posicao >= 5 - vagas and pesos.min() > 0
            criterio = "afinidade_minima" if usa_minimo else "soma"
            contribuicoes = pesos / pesos.sum()
            pos = int(np.argmax(pesos))
        else:
            pos = int(np.argmax(contagens))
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
