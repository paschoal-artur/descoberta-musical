"""O mesmo ranking serve a avaliação offline e as requisições da API."""
import unicodedata

import numpy as np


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


def ranking(modelo, sementes, conhecidos=(), quantidade=5):
    tamanho = len(modelo["ids"])
    disponiveis = np.ones(tamanho, dtype=bool)
    disponiveis[list(sementes)] = False
    disponiveis[list(conhecidos)] = False
    indices = np.flatnonzero(disponiveis)  # catálogo em ordem de popularidade, desempate pelo nome
    if modelo["metodo"] == "popularidade":
        melhores = indices[:quantidade]
        return melhores, np.zeros(len(melhores), dtype=bool)
    preparar_modelo(modelo)
    pesos = modelo["similaridade"][list(sementes)].sum(axis=0)
    positivos = indices[pesos[indices] > 0]
    melhores = positivos[np.argsort(-pesos[positivos], kind="stable")[:quantidade]]
    faltam = quantidade - len(melhores)
    extras = indices[pesos[indices] <= 0][:faltam]
    return np.concatenate((melhores, extras)), np.array([False] * len(melhores) + [True] * len(extras), dtype=bool)


def explicar(modelo, sementes):
    preparar_modelo(modelo)
    indices, extras = ranking(modelo, sementes)
    sugestoes = []
    for indice, extra in zip(indices, extras):
        afinidade = modelo["metodo"] != "popularidade" and not bool(extra)
        contagens = modelo["comum"][list(sementes), indice]
        if afinidade:
            pos = int(np.argmax(modelo["similaridade"][list(sementes), indice]))
        else:
            pos = int(np.argmax(contagens))
        origem = sementes[pos]
        n = int(contagens[pos])
        sugestoes.append({
            "id": modelo["ids"][indice], "nome": modelo["nomes"][indice],
            "origem": "afinidade" if afinidade else "popularidade",
            "ouvintes": int(modelo["publico"][indice]),
            "artista_em_comum": modelo["nomes"][origem] if afinidade and n else None,
            "ouvintes_em_comum": n if afinidade and n else None,
            "conexoes": [
                {"artista": modelo["nomes"][semente], "ouvintes_em_comum": int(total)}
                for semente, total in zip(sementes, contagens)
            ] if afinidade else [],
        })
    return sugestoes
