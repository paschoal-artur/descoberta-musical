# Descoberta musical com três artistas

Este é o trabalho final em dupla de Engenharia de Sistemas Inteligentes da UFC. A pessoa escolherá três artistas e receberá cinco sugestões. Vamos medir se a personalização acerta mais descobertas do que indicar os cinco artistas mais populares.

## O que já funciona

O Airflow baixa os lotes públicos do ListenBrainz e verifica o SHA-256 de cada arquivo. O Python usa DuckDB para selecionar as escutas pela data em que aconteceram e gravar tabelas em Parquet. O último passo cruza IDs de ouvintes entre os dias de treino e validação.

| Pergunta | Resultado de 03/12/2026 |
|---|---:|
| Quantas escutas entraram no treino e na validação juntos? | 7.384.346 |
| Quantos ouvintes do treino voltaram na validação? | 24.744 de 41.621 (59,45%) |
| Quantos voltaram e já tinham três artistas no histórico publicado antes de 03/12? | 21.566 |

O treino cobre 29/11 a 02/12 e a validação usa 03/12, sempre em UTC. A avaliação final usa 04/12, depois do fechamento do dia e da publicação dos lotes. O treino dos recomendadores, a API e a interface em React são as próximas entregas. [Critérios e resultados](docs/Coleta-local.md) · [Relatório por dia](resultados/recorrencia-2026-12-03.json)

## Rodar o Airflow na máquina do colega

Com Docker e o plugin Compose instalados, abra um terminal na raiz desta cópia e execute os comandos abaixo.

```sh
docker compose up -d --build
docker compose ps
```

Abra **http://127.0.0.1:8780** nessa máquina. O usuário é `dupla`. Depois que o serviço estiver pronto, consulte a senha gerada nessa instalação com `docker compose exec airflow bin/airflow-local senha`. O agendador precisa da máquina ligada e acordada, com Docker ativo e internet para baixar os lotes. [Primeira coleta, reprodução e acesso da dupla](docs/Hospedagem.md)

## Onde trabalhar

| Local | Conteúdo |
|---|---|
| `compose.yaml`, `Dockerfile`, `bin/`, `config/` | Inicialização do serviço e versões das dependências. |
| `dags/` | Ordem e horários das tarefas do Airflow. |
| `src/dados/` | Download, conferência dos arquivos, preparação e contagem. |
| `dados/amostras/` | Pequena amostra compartilhada para explorar o formato. |
| `dados/brutos/` e `dados/processados/` | Arquivos grandes criados na máquina que faz a coleta. Com Compose, ficam em volumes locais. |
| `resultados/` | Relatório agregado de validação que a dupla pode comparar entre máquinas. |
| `docs/` | [Plano e divisão da dupla](docs/Plano-de-execucao.md), [enunciado](docs/TrabalhoFinal.pdf) e guias. |

## Por que considerar dbt

A primeira transformação candidata é a tabela usada para escolher as três entradas do recomendador. Cada linha reuniria um ouvinte, um artista e o total de escutas daquele artista no histórico disponível antes da validação. O Airflow poderia chamar `dbt build` depois de preparar os Parquet. O adaptador `dbt-duckdb` executaria o SQL no DuckDB e o dbt testaria a unicidade de cada par e a ausência de registros posteriores ao corte. Os modelos de recomendação poderiam ler essa mesma tabela.

Essa é uma proposta para a dupla discutir. Se for adotada, `dbt_project.yml` identificará o projeto, `profiles.yml` descreverá a conexão local e arquivos de propriedades como `schema.yml` descreverão as colunas e os testes. Hoje o arquivo YAML em uso é `compose.yaml`, que descreve como subir o serviço. [Comando dbt build](https://docs.getdbt.com/reference/commands/build) · [Adaptador DuckDB](https://github.com/duckdb/dbt-duckdb)

## Primeira amostra exploratória

A [amostra do projeto](dados/amostras/amostra-2826.jsonl) contém as **primeiras 10.000 escutas** do arquivo `listens/0.listens` no lote incremental 2826, publicado em 03/12/2026. A extração leu os primeiros 4 MiB do arquivo compactado. Cada linha preserva o horário da escuta em segundos Unix e o nome do artista como veio da fonte. O campo `ouvinte` é um número atribuído por ordem de aparição e identifica uma conta apenas dentro desta amostra. Para cruzar lotes, a preparação terá de usar uma chave estável. [Lote original e arquivos de verificação](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2826-20261203-000002-incremental/) · [Documentação dos lotes](https://listenbrainz.readthedocs.io/en/latest/users/listenbrainz-dumps.html)

| Observação na amostra | Resultado |
|---|---:|
| Contas distintas | 680 |
| Nomes distintos nos créditos de artista | 2.105 |
| Pares distintos de ouvinte e nome de artista | 2.339 |
| Contas com pelo menos três nomes de artista | 74 |
| Escutas das duas contas mais ativas | 7.282 |

Para reproduzir a tabela, execute na pasta do projeto, com Python 3:

```sh
python3 src/dados/conferir_amostra.py
```

Por exemplo, duas contas aparecem tanto no público de BTS quanto no de Agust D. É possível identificar esse vínculo mesmo sem informações sobre gênero musical. Duas pessoas ainda são uma evidência fraca para indicar o artista a alguém. Um lote maior permitirá exigir um número mínimo de ouvintes em comum e testar se a associação persiste.

A ordem das linhas acompanha o **envio** dos registros. Este lote de dezembro contém inclusive escutas de 2015. Os primeiros registros servem para testar a leitura e entender a concentração por conta. A seleção para treinar o modelo precisa abranger vários dias e preservar um histórico coerente para cada pessoa.
