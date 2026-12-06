# Roteiro de validação e apresentação

Checklist de aceitação ponta a ponta do sistema e sequência recomendada para a demonstração oral da disciplina CK0444.

## Aceite ponta a ponta

| Verificação | Ação | Resultado esperado |
|---|---|---|
| Instalação limpa | Na raiz do projeto, executar `docker compose up -d --build` e `docker compose ps`. | Serviços `mlflow`, `airflow` e `servico` saudáveis. Interface e API disponíveis com o binário versionado. |
| Busca e seleção na UI | Abrir `http://127.0.0.1:8765`, buscar `bjork`, usar `↓` e `Enter` para selecionar **Björk** e adicionar **Radiohead** e **Linkin Park**. | Busca aceita acentos e navegação por teclado; botão **Descobrir artistas** habilita com 3 escolhas distintas. |
| Recomendações e responsividade | Clicar em **Descobrir artistas**, depois remover um artista e testar em largura móvel. | Retorna **Nirvana**, **Green Day**, **System of a Down**, **Deftones** e **Muse**, cada um com explicação por público em comum. Alterar o trio limpa a lista anterior. |
| Contrato da API (`/docs`) | Abrir `http://127.0.0.1:8765/docs`. Enviar `{"artistas": ["Radiohead", "Linkin Park", "Björk"]}` em `POST /recomendacoes`; repetir com duplicata (ex.: `["Radiohead", "radiohead", "Björk"]`); consultar `GET /saude`. | HTTP 200 com 5 IDs distintos na primeira chamada; HTTP 422 na segunda. Em `GET /saude`, `versao` = `3db7148c98d4`, `metodo` = `cosseno` e `artistas` = `2000`. |
| Coleta e dbt | Acompanhar as execuções da DAG `coleta_listenbrainz` no Airflow (`http://127.0.0.1:8780`). | Todas as tarefas (`baixar_lotes` → `avaliar_modelo`) concluem em `success` na validação e no teste; `dbt build` aprova **16 testes** (19 itens no total). |
| Reprodução e MLflow | Abrir `http://127.0.0.1:8765/#experimento` e `http://127.0.0.1:5055`. | Validação (`03/12`): cosseno acerta para `2.682` de `18.458` ouvintes (`14,53%`). Teste final (`04/12`): cosseno congelado acerta para `2.986` de `19.837` ouvintes (`15,05%`). MLflow exibe as 5 execuções (`validacao-*`, `publicacao-do-campeao`, `teste-cosseno`). |
| Análise exploratória | Abrir [notebooks/analise_exploratoria.ipynb](../notebooks/analise_exploratoria.ipynb). | Todas as células executadas sobre os dados reais explicam o corte temporal, `17.051` variações unificadas, cobertura de `46,49%` no Top-2.000 e o funil exato de ouvintes. |
| Falha controlada do dbt | Executar o ensaio descrito em [Demonstrar-falha.md](Demonstrar-falha.md) em cópia isolada. | `treino_respeita_corte` falha e bloqueia `publicar_tabelas` e `avaliar_modelo`, preservando a versão aprovada anterior. |
| Persistência | Executar `docker compose stop`, `docker compose start` e reabrir os três painéis. | Volumes preservam dados, execuções, senha do Airflow e artefatos do MLflow. |

Para executar a suíte automatizada completa dentro do contêiner `airflow`:

```sh
docker compose exec airflow /app/.venv-modelos/bin/python -m unittest discover -s tests -v
```

Resultado esperado: **15 testes executados com sucesso** (`OK`), cobrindo alertas SMTP, lotes vazios e verificação de SHA-256/cobertura, pipeline de modelagem com isolamento do MLflow e contrato HTTP da API.

## Roteiro para a apresentação oral

1. **Problema e EDA (Módulo 1):** propor a pergunta de descoberta musical e mostrar em [notebooks/analise_exploratoria.ipynb](../notebooks/analise_exploratoria.ipynb) o volume diário, a limpeza/deduplicação (`6.225.708` escutas finais), a ausência de `artist_credit_id` em `25,87%` das escutas e a cobertura de `46,49%` do Top-2.000.
2. **Orquestração e qualidade (Módulo 1):** abrir o Airflow, detalhar o corte triplo (`ouvido_utc`, `recebido_utc`, `publicado_utc`) que inclui `02/12` sem vazamento futuro e mostrar como os 16 testes do `dbt` bloqueiam publicações inválidas.
3. **Experimento e binário (Módulo 2):** comparar os três candidatos no MLflow (`6,98%` vs. `14,53%` vs. `9,77%`), explicar o funil de `18.458` ouvintes, mostrar o teste independente de `04/12` (`15,05%` em `19.837` ouvintes) e o SHA-256 `3db7148c98d4...` do binário compactado (`3,1 MB`).
4. **Serviço e demonstração ao vivo (Módulo 3):** pedir três artistas à turma na interface React, mostrar as cinco recomendações explicadas e repetir a mesma consulta no Swagger (`/docs`).
5. **Limitações:** discutir o conceito de "novo na janela de 4 dias", a diferença entre excluir todo o histórico offline vs. os 3 artistas escolhidos na API, e o trade-off entre SVD (`k=32`) e cosseno exato.
