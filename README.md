# Descoberta musical com três artistas

Este é o trabalho final em dupla de Engenharia de Sistemas Inteligentes da UFC. A pessoa escolherá três artistas e receberá cinco sugestões. Vamos medir se a personalização acerta mais descobertas do que indicar os cinco artistas mais populares.

## O que já funciona

Às **06h de Fortaleza**, o Airflow coleta o último dia UTC encerrado. O Python baixa os lotes do ListenBrainz, verifica os arquivos e prepara o Parquet. O Airflow chama `dbt build` e publica o banco DuckDB quando os testes passam. Uma falha definitiva gera um aviso para os dois e-mails configurados no host da dupla.

```mermaid
flowchart LR
  A[Baixar lotes] --> B[Preparar Parquet do dia]
  B --> C[Rodar SQL e testes do dbt]
  C -->|Aprovado| D[Publicar tabelas]
  C -. Falha .-> E[E-mail para a dupla]
```

O treino do experimento usa 29/11 a 02/12. A validação usa 03/12 e o teste usa 04/12 depois do fechamento, sempre em UTC. Novas partições diárias ficam separadas do histórico usado na validação. O treinamento dos recomendadores, a API e a interface em React são as próximas entregas. [Coleta e instalação nativa](docs/Coleta-local.md) · [Configurar os alertas](docs/Hospedagem.md#alertas-por-e-mail)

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

## Tabelas do dbt

- `escutas_treino` reúne escutas cujo horário e cuja publicação são anteriores ao início da validação.
- `perfil_ouvinte_artista` conta essas escutas por par de ouvinte e artista. É a entrada para o futuro recomendador.
- `resumo_diario` confere a partição do dia com o manifesto da coleta. O relatório histórico de recorrência pode ser consultado sob demanda nos [resultados da primeira coleta](resultados/recorrencia-2026-12-03.json).

Os modelos e os testes estão em [dbt](dbt). O arquivo `dados/processados/dbt/AAAA-MM-DD/atual.json` aponta para o banco aprovado daquele dia e para os resultados dos testes. [Como funciona o dbt build](https://docs.getdbt.com/reference/commands/build)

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
