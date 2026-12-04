"""Resume a amostra de escutas que acompanha o projeto."""

import json
from collections import Counter, defaultdict
from pathlib import Path


def main():
    projeto = Path(__file__).resolve().parents[2]
    amostra = projeto / "dados/amostras/amostra-2826.jsonl"
    contagens = Counter()
    artistas_por_ouvinte = defaultdict(set)
    ouvintes_por_artista = defaultdict(set)

    with amostra.open(encoding="utf-8") as arquivo:
        for linha in arquivo:
            escuta = json.loads(linha)
            ouvinte = escuta["ouvinte"]
            artista = escuta["artista"]
            contagens[ouvinte] += 1
            artistas_por_ouvinte[ouvinte].add(artista)
            ouvintes_por_artista[artista].add(ouvinte)

    print("Escutas:", sum(contagens.values()))
    print("Ouvintes distintos:", len(contagens))
    print("Nomes de artista distintos:", len(ouvintes_por_artista))
    print("Pares ouvinte–artista:", sum(map(len, artistas_por_ouvinte.values())))
    print("Ouvintes com pelo menos três artistas:", sum(
        len(artistas) >= 3 for artistas in artistas_por_ouvinte.values()
    ))
    print("Escutas das duas contas mais ativas:", sum(
        total for _, total in contagens.most_common(2)
    ))
    print("Ouvintes que ouviram BTS e Agust D:", len(
        ouvintes_por_artista["BTS"] & ouvintes_por_artista["Agust D"]
    ))


if __name__ == "__main__":
    main()
