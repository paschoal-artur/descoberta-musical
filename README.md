# Lado B · Descoberta musical

Escolha três artistas e receba cinco sugestões. O Lado B usa os hábitos de escuta do ListenBrainz para identificar artistas com público em comum. A aba **Experimento** mostra como a dupla avaliou essas recomendações.

## Abrir na máquina da dupla

Com o Docker em execução, abra um terminal na pasta que contém `compose.yaml` e execute:

```sh
docker compose up -d --build
```

| Onde abrir | O que fazer |
|---|---|
| [Lado B](http://127.0.0.1:8765) | Buscar três artistas, pedir as indicações e consultar os resultados. O projeto inclui o modelo treinado. |
| [API interativa](http://127.0.0.1:8765/docs) | Enviar os mesmos três IDs recebidos na busca e inspecionar a resposta. |
| [Airflow](http://127.0.0.1:8780) | Acompanhar as tarefas da DAG `coleta_listenbrainz`. O usuário é `dupla`. A senha dessa instalação aparece com `docker compose exec airflow bin/airflow-local senha`. |
| [MLflow](http://127.0.0.1:5055) | Abrir o experimento **Descoberta musical** depois da primeira validação no host. Comparar as métricas e localizar o binário do campeão. |

O serviço de recomendações abre assim que a imagem fica pronta. A coleta e a reprodução do experimento rodam em segundo plano. Para verificar a instalação, siga o [roteiro do colega](docs/Roteiro-de-validacao.md). Para instalar, reiniciar ou acessar a máquina por SSH, use o [guia de hospedagem](docs/Hospedagem.md).

## Como funciona

```mermaid
flowchart TD
    A["Airflow · a cada manhã"] --> B["Python baixa os lotes públicos e verifica o SHA-256"]
    B --> C["Python seleciona as escutas e grava Parquet"]
    C --> D["Airflow executa dbt build no DuckDB"]
    D -->|9 testes aprovados| E["Publica as tabelas da data"]
    D -->|Falha| F["DAG falha e bloqueia a publicação"]
    E --> V["03/12 · compara três métodos e seleciona o campeão"]
    E --> T["04/12 · avalia o campeão já congelado"]
    V --> M["MLflow registra métricas e binário joblib"]
    M --> S["FastAPI carrega o binário"]
    S --> R["React apresenta cinco sugestões"]
    T --> H["Resultado exibido na aba Experimento"]
```

## Resultado observado

O treino abrange **29/11 a 02/12/2026**. Na validação de **03/12**, os três métodos fizeram cinco sugestões para os mesmos **16.377 ouvintes**. Um acerto significa que ao menos uma sugestão apareceu nas escutas do dia e era nova no histórico observado daquela pessoa.

| Método | Ouvintes com acerto | Hit Rate@5 | Artistas diferentes indicados |
|---|---:|---:|---:|
| Popularidade | 1.346 | 8,22% | 21 |
| Similaridade de cosseno | 2.761 | **16,86%** | 1.608 |
| SVD | 1.824 | 11,14% | 1.973 |

O cosseno acertou para 1.415 ouvintes a mais que a popularidade. O teste de **04/12** usa exatamente o binário selecionado. A execução de **05/12 às 06h de Fortaleza** calcula o resultado quando os lotes públicos cobrem o dia inteiro. A interface lê o resultado publicado pelo Airflow. [Validação completa](resultados/validacao.json) · [Critérios, suposições e cronograma](docs/Plano-de-execucao.md)

## Onde está cada parte

| Diretório | Conteúdo |
|---|---|
| `dags/`, `bin/`, `config/` | Rotina do Airflow, comandos de inicialização, versões das dependências e lista dos lotes fixos. |
| `src/dados/`, `dbt/` | Ingestão em Python, transformações SQL, esquema YAML e testes de dados. Os lotes grandes e bancos são gerados no host. |
| `src/modelos/`, `modelos/` | Treinamento, avaliação, regra de recomendação, binário e identificação do campeão. |
| `src/servico/`, `frontend/` | API FastAPI, aplicação React e recursos visuais locais. |
| `resultados/`, `tests/`, `docs/` | Resultados verificáveis, testes automatizados e material para reprodução e arguição. |

[Coleta e arquivos do dbt](docs/Coleta-local.md) · [Demonstração de falha](docs/Demonstrar-falha.md) · [Enunciado da disciplina](docs/TrabalhoFinal.pdf)
