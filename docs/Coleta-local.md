# Como o Airflow executa o dbt e o modelo

A DAG `coleta_listenbrainz` processa **um dia UTC encerrado por execução**. A rodada de 04/12 prepara 03/12 e reproduz a validação. A de 05/12 prepara 04/12 e avalia o campeão congelado. As rodadas seguintes, até 10/12, atualizam as tabelas diárias. O horário do agendamento é 09h UTC, equivalente a 06h de Fortaleza.

| Tarefa no painel | O que ela faz | Resultado |
|---|---|---|
| `baixar_lotes` | Python recupera os arquivos incrementais do ListenBrainz, verifica SHA-256 e confere os intervalos de envio. Reutiliza arquivos íntegros. | TARs e metadados em `dados/brutos/listenbrainz/`. |
| `preparar_parquet` | Separa os eventos por data de escuta. Grava a lista de lotes da partição. Uma nova tentativa usa a mesma lista já publicada. | Histórico de treino/validação e partição em `dados/processados/diario/AAAA-MM-DD/`. |
| `transformar_e_testar` | Chama `dbt build` em um DuckDB separado para a tentativa. | Três tabelas e relatório `target/run_results.json`. |
| `publicar_tabelas` | Confere a aprovação e troca a referência do dia para a nova versão. | `dados/processados/dbt/AAAA-MM-DD/atual.json`. |
| `avaliar_modelo` | Na validação, treina e compara os três candidatos. No teste, carrega o campeão identificado pelo hash. Nos outros dias a etapa fica em `skipped`. | Métricas em JSON, execuções no MLflow e binário do campeão. |

## O que cada arquivo do dbt faz

O Airflow decide **quando** executar as tarefas e se a próxima pode começar. O dbt recebe os Parquets do manifesto e decide **em que ordem** executar os modelos SQL e seus testes no DuckDB.

| Arquivo | Responsabilidade |
|---|---|
| `dags/coleta_listenbrainz.py` e `src/dados/transformar.py` | A tarefa do Airflow chama o executável do dbt com o banco, os arquivos e o dia daquela execução. Um retorno de erro do dbt faz a tarefa falhar. |
| `dbt/dbt_project.yml` e `dbt/profiles.yml` | Definem o projeto, as datas de treino, a materialização como tabelas e a conexão com o DuckDB da tentativa. |
| `dbt/models/escutas_treino.sql` | Seleciona as escutas ouvidas e publicadas antes do corte. |
| `dbt/models/perfil_ouvinte_artista.sql` | Usa `ref('escutas_treino')` para contar as escutas de cada ouvinte por artista. Essa dependência faz o dbt esperar pela tabela anterior. |
| `dbt/models/resumo_diario.sql` | Calcula o volume e os limites de horário do dia processado. |
| `dbt/models/schema.yml` | Declara os seis testes de campos obrigatórios. |
| `dbt/tests/` | Três consultas verificam se o treino respeita o corte, se cada par ouvinte/artista é único e se o total diário confere com o manifesto. Cada consulta deve devolver zero violações. |

Se um teste falha, a DAG falha. O banco anterior continua publicado, a etapa de modelagem fica bloqueada e a dupla pode abrir no painel o log da consulta reprovada. [Demonstração](Demonstrar-falha.md)

## Reproduzir na máquina da dupla

O caminho mais curto é o [Docker Compose](Hospedagem.md). Para uma instalação nativa, use Linux ou WSL2 com Python 3.12, Bash, `flock` e Node 22.12+ ou 24 com npm. Na raiz do projeto, execute:

```sh
python3.12 -m venv .venv
.venv/bin/pip install -c config/airflow-constraints-3.12.txt -r config/requirements-coleta.txt
python3.12 -m venv .venv-dbt
.venv-dbt/bin/pip install -r config/requirements-dbt.txt
python3.12 -m venv .venv-modelos
.venv-modelos/bin/pip install -r config/requirements-modelos.txt
(cd frontend && npm ci && npm run build)
bin/airflow-local iniciar
```

Deixe o Airflow em um terminal. Em outro, na mesma pasta, inicie a interface e a API:

```sh
.venv-modelos/bin/python -m uvicorn src.servico.app:app --host 127.0.0.1 --port 8765
```

Para abrir o painel de experimentos, execute em um terceiro terminal:

```sh
mkdir -p modelos/mlflow
.venv-modelos/bin/mlflow server --backend-store-uri "sqlite:///$PWD/modelos/mlflow/experimentos.db" --host 127.0.0.1 --port 5055 --workers 1
```

Os três endereços e o roteiro do avaliador estão no [README](../README.md).
