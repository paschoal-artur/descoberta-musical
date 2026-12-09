# Como o Airflow executa o dbt e o modelo

A DAG `coleta_listenbrainz` processa **um dia UTC encerrado por execução**, com agendamento às `09:00 UTC` (`06:00` de Fortaleza). Na inicialização com `catchup=True`, a rodada de `04/12` prepara `03/12` e executa a validação; a rodada de `05/12` prepara `04/12` e avalia o modelo congelado no teste final; as rodadas seguintes atualizam as tabelas diárias.

| Tarefa no Airflow | O que ela faz | Resultado |
|---|---|---|
| `baixar_lotes` | Python baixa os arquivos incrementais do ListenBrainz, verifica SHA-256 e confere continuidade dos intervalos `START_TIMESTAMP`–`END_TIMESTAMP`. Reutiliza arquivos íntegros. | TARs e metadados em `dados/brutos/listenbrainz/`. |
| `preparar_parquet` | Particiona eventos por data de escuta e grava o manifesto da partição. Tentativas repetidas usam os mesmos lotes congelados no manifesto. | Histórico de treino e partições em `dados/processados/diario/AAAA-MM-DD/`. |
| `transformar_e_testar` | Executa `dbt build` em um DuckDB isolado por tentativa. | Três tabelas e relatório `target/run_results.json`. |
| `publicar_tabelas` | Confirma a aprovação dos testes e atualiza a referência atômica do dia. | `dados/processados/dbt/AAAA-MM-DD/atual.json`. |
| `avaliar_modelo` | Em `03/12`, treina e compara os 3 candidatos e congela o campeão. Em `04/12`, avalia o binário congelado conferindo o SHA-256. Nos demais dias fica em `skipped`. | Métricas em `resultados/`, execuções no MLflow e binário `.joblib` compactado. |

A tarefa `publicar_tabelas` registra o horário real da publicação e o identificador da rodada. Também atualiza o [histórico por dia e lote](../resultados/historico-coleta.md), inclusive durante a recuperação de dias anteriores.

A segunda DAG, `treino_diario`, espera a publicação da validação e do teste. Ela refaz o treino em uma **janela deslizante de até 7 dias** até a véspera da validação usando os mesmos modelos SQL e testes do dbt. O MLflow registra os quatro candidatos e o teste do arquivo vencedor em **Descoberta musical · Diário por MBID**. Quando o campeão supera a popularidade na validação, acerta no teste e não retrocede `dia_teste`, o pipeline também promove atomicamente o binário para `modelos/diario/` (`atual.json` + `.joblib`), que a API FastAPI adota automaticamente após validar o SHA-256, mantendo o modelo oficial congelado como fallback e preservando o relatório oficial em `/experimento`. Repetir uma rodada concluída com os mesmos manifestos e a mesma versão do protocolo reutiliza o registro. Os cortes horários e um exemplo de datas estão em [Campeão de cada dia](../README.md#campeão-de-cada-dia).

## Responsabilidade de cada arquivo do dbt

O Airflow define **quando** rodar cada etapa e bloqueia etapas seguintes em caso de falha. O `dbt` recebe a lista de Parquets do manifesto e executa modelos SQL e testes de dados no DuckDB.

| Arquivo | Responsabilidade |
|---|---|
| `dags/coleta_listenbrainz.py` e `src/dados/transformar.py` | Dispara o executável do `dbt` passando variáveis de data, arquivos Parquet e total do manifesto. |
| `dbt/dbt_project.yml` e `dbt/profiles.yml` | Define o projeto, as datas de corte (`inicio_treino_utc`, `inicio_validacao_utc`, `limite_publicacao_treino_utc`) e a conexão DuckDB. |
| `dbt/models/escutas_treino.sql` | Filtra escutas com `ouvido_utc` em `[29/11, 03/12)`, `recebido_utc < 03/12 00h` e `publicado_utc < 03/12 09h`, preserva `artista_exibicao` (NFC) e deduplica repetições por `(ouvinte, ouvido_utc, chave_gravacao)`. |
| `dbt/models/perfil_ouvinte_artista.sql` | Usa `ref('escutas_treino')` para agregar `total_escutas` por par `(ouvinte, artista)`. |
| `dbt/models/resumo_diario.sql` | Calcula volume e limites de horário da partição diária avaliada. |
| `dbt/models/schema.yml` | Declara **13 testes `not_null`** nas colunas obrigatórias dos três modelos. |
| `dbt/tests/` | Declara **3 testes SQL customizados**: `treino_respeita_corte`, `par_ouvinte_artista_unico` e `resumo_confere_com_lotes` (cada um deve retornar 0 violações). |

Se qualquer um dos **16 testes do dbt** falhar, a DAG falha em `transformar_e_testar`: a referência anterior (`atual.json`) permanece intacta e `avaliar_modelo` é bloqueada em `upstream_failed`. [Demonstração de falha controlada](Demonstrar-falha.md)

## Dados para o notebook

A [análise exploratória](../notebooks/analise_exploratoria.ipynb) abre seis CSVs de eventos, um por dia UTC, e o manifesto `fontes.json` em `dados/processados/eda-csv/`. Para usar o material em outro computador, copie essa pasta inteira ou gere os arquivos na raiz do repositório. O conversor lê o formato nativo dos lotes Spark do ListenBrainz, reaproveita os lotes locais verificados e baixa os faltantes. Os eventos conservam seus horários e as repetições originais para aplicar os filtros no notebook.

```sh
# Preparação única, em um ambiente com pyarrow (já incluído em .venv-modelos).
.venv-modelos/bin/python -m src.dados.preparar_csv_eda
```

Para executar a EDA com um kernel independente, crie o ambiente abaixo e selecione `.venv-eda/bin/python` no Jupyter ou no VS Code. As tabelas e o gráfico da execução completa também ficam visíveis no notebook versionado.

```sh
python3 -m venv .venv-eda
.venv-eda/bin/pip install -r config/requirements-eda.txt
```

## Execução nativa do pipeline

Em Linux ou WSL2, a execução usa Python 3.12, Bash, `flock` e Node 22.12+ ou 24.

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

Em outros dois terminais, inicie o MLflow e o serviço FastAPI/React:

```sh
mkdir -p modelos/mlflow/artefatos
.venv-modelos/bin/mlflow server \
  --backend-store-uri "sqlite:///$PWD/modelos/mlflow/experimentos.db" \
  --artifacts-destination "$PWD/modelos/mlflow/artefatos" \
  --serve-artifacts --host 127.0.0.1 --port 5055 --workers 1
```

```sh
.venv-modelos/bin/python -m uvicorn src.servico.app:app --host 127.0.0.1 --port 8765
```
