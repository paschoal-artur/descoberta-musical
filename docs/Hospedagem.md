# Hospedagem local com Docker

Todos os serviços (Airflow, MLflow, API FastAPI e interface React) executam localmente via Docker Compose com persistência em volumes.

## Instalação e inicialização

Extraia o arquivo entregue (ou clone o repositório) e execute na pasta que contém `compose.yaml`:

```sh
docker compose version
docker compose up -d --build
docker compose ps
```

A primeira reprodução completa da coleta transfere cerca de `4,3 GB` de lotes públicos incrementais do ListenBrainz e grava os Parquets e bancos DuckDB nos volumes Docker (recomenda-se pelo menos `20 GB` livres em disco).

| Serviço | Endereço local | Papel na arquitetura |
|---|---|---|
| React e FastAPI (`servico`) | `http://127.0.0.1:8765` | Interface **Lado B** e API REST com documentação interativa em `/docs`. Inicia imediatamente com o binário e resultados versionados. |
| MLflow (`mlflow`) | `http://127.0.0.1:5055` | Servidor de rastreamento com `--serve-artifacts` sobre SQLite dedicado, evitando concorrência direta no arquivo de banco. |
| Airflow (`airflow`) | `http://127.0.0.1:8780` | Orquestrador da DAG `coleta_listenbrainz`, conectado ao servidor MLflow via `MLFLOW_TRACKING_URI=http://mlflow:5055`. Usuário: `dupla`. |

Para consultar a senha gerada na primeira inicialização do Airflow:

```sh
docker compose exec airflow bin/airflow-local senha
```

## Execução da DAG e reprodução

A DAG `coleta_listenbrainz` está configurada com `catchup=True` a partir de `2026-12-04T09:00:00Z`. Ao subir os contêineres pela primeira vez, ela processa automaticamente os dias encerrados da janela do estudo:
- `2026-12-04`: coleta até `03/12`, executa o `dbt build` e reproduz a validação de `03/12`.
- `2026-12-05`: coleta `04/12`, executa o `dbt build` e avalia o modelo congelado no teste final de `04/12`.

A coleta continua diariamente. A DAG `treino_diario` recupera as datas a partir de 05/12, publica um campeão por dia no experimento **Descoberta musical · Diário por MBID** e promove automaticamente os binários aprovados pelo volume compartilhado `modelos` para o serviço `servico` (com conferência de SHA-256 e fallback para o binário oficial congelado). Os serviços precisam estar em execução para o disparo às 06h de Fortaleza. Com os volumes preservados, o Airflow recupera as datas pendentes ao reiniciar.

Para conferir uma atualização do catálogo integral em uma instalação com as coletas disponíveis, execute na raiz do projeto, substituindo a data pelo dia de teste encerrado desejado.

```sh
docker compose build airflow servico
docker compose up -d --no-build --wait
docker compose exec -T airflow .venv-modelos/bin/python -u - 2026-12-07 < bin/ensaio-docker.py
```

O ensaio confere os testes do dbt, os quatro candidatos diários no MLflow, a assinatura do campeão e cinco recomendações da API. Uma rodada já concluída com os mesmos dados e protocolo permite recuperar o binário do MLflow para o volume local. Em `GET /saude`, a publicação diária informa `criterio_catalogo=todos_do_treino`, a contagem de artistas daquela janela e a versão do binário.

Para disparar manualmente uma execução para um dia específico dentro da janela:

```sh
docker compose exec airflow bin/airflow-local dags trigger coleta_listenbrainz \
  --logical-date 2026-12-04T12:00:00Z \
  --run-id validacao_manual \
  --conf '{"fim_exclusivo":"2026-12-04"}'
```

## Operação e acesso remoto

- Atualizar código após alterações locais: `docker compose up -d --build`
- Pausar preservando dados nos volumes: `docker compose stop` (retomar com `docker compose start`)
- Consultar logs: `docker compose logs --tail 80 mlflow airflow servico`
- Para acesso remoto seguro a uma máquina de apresentação via túnel SSH:

```sh
ssh -N -L 8781:127.0.0.1:8780 -L 8766:127.0.0.1:8765 -L 5056:127.0.0.1:5055 usuario@host-remoto
```

## Alertas por e-mail (opcional)

Em caso de falha definitiva na DAG, o alerta é enfileirado em `.airflow/alertas-email/`. Enquanto não houver servidor SMTP configurado, o estado permanece registrado localmente sem interromper execuções futuras bem-sucedidas. Caso deseje ativar envio real por e-mail:

```sh
docker compose exec airflow bin/airflow-local alertas configurar
docker compose exec airflow bin/airflow-local alertas status
docker compose exec airflow bin/airflow-local alertas testar
```
