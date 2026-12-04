# Coleta de escutas com Airflow local

A dupla coleta os arquivos públicos do ListenBrainz, separa as escutas pela data em UTC e mede quantos ouvintes aparecem em dois períodos. O painel e o banco de metadados do Apache Airflow ficam na máquina. O login do projeto é local. Os downloads usam HTTPS público. [Apache Airflow](https://airflow.apache.org/docs/apache-airflow/3.4.0/start.html) · [Fonte dos arquivos](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/)

## Resultado da validação de 03/12/2026

A coleta verificou o SHA-256 dos 12 arquivos oficiais. Juntos, eles ocupam 4,27 GB. As tabelas têm **7.384.346 escutas** de 29/11 a 03/12. No dia de validação, **26.020 ouvintes** registraram pelo menos uma escuta.

| Histórico usado | Ouvintes no treino | Voltaram em 03/12 | Retorno sobre o treino | Voltaram com pelo menos três artistas no histórico |
|---|---:|---:|---:|---:|
| Todos os lotes coletados | 41.621 | 24.744 | 59,45% | 23.521 |
| Lotes já públicos no início de 03/12 | 38.654 | 23.149 | 59,89% | 21.566 |

Para comparar as cinco recomendações personalizadas com os cinco artistas populares, a dupla pode começar pelos **21.566 ouvintes** da segunda linha com três artistas no histórico. Os lotes publicados na madrugada de 03/12 trazem parte das escutas de 02/12. Eles aumentam o histórico reconstruído depois do fato.

As três tarefas da execução concluíram na primeira tentativa. O lote 2820 foi reprocessado do zero e produziu novamente 1.656.009 registros, com a mesma assinatura de conteúdo. Uma segunda conferência cruzou os conjuntos de IDs e reproduziu as duas contagens da tabela. [Resultado por dia e por cenário](../resultados/recorrencia-2026-12-03.json) · [Manifesto com os lotes e seus intervalos de envio](../dados/processados/de-2026-11-29-ate-2026-12-04-exclusivo/manifesto.json)

## Abrir o painel

Na pasta do projeto, rode o comando abaixo e deixe o terminal aberto enquanto usar o serviço. Ele inicia o agendador, o leitor de DAGs, o painel e o serviço de tarefas adiáveis do Airflow. A máquina precisa estar ligada e ter acesso à internet no horário da coleta.

```sh
bin/airflow-local iniciar
```

Abra **http://127.0.0.1:8780** e entre como **dupla**. Para ver a senha, execute `bin/airflow-local senha` em outro terminal da máquina. Use Ctrl+C no terminal que iniciou o serviço para encerrá-lo. A pasta privada `.airflow/` guarda a senha local, o SQLite e os logs. O ambiente Python fica em `.venv/`. O comando inicia o serviço com uma lista explícita de variáveis do projeto.

## Acompanhar a coleta

No painel, abra **coleta_listenbrainz**. A execução **coleta_validacao_20261203** corresponde ao treino de 29/11 a 02/12 e à validação de 03/12 de 2026. A rotina automática está agendada para as 06h de Fortaleza (09h UTC) entre 05/12 e 10/12, abrangendo a apresentação da disciplina. A janela do estudo termina em 04/12 inclusive. Se um lote atrasar, a tarefa pode tentar de novo e o fluxo seguinte volta a procurar pendências.

| Tarefa | O que faz | Onde conferir |
|---|---|---|
| `baixar_lotes` | Consulta o índice, baixa os arquivos completos no formato Parquet distribuído pelo ListenBrainz e confere o SHA-256 de cada TAR com o valor publicado. Uma transferência interrompida pode reaproveitar blocos já recebidos. | `dados/brutos/listenbrainz/<lote>/origem.json` e o TAR no mesmo diretório |
| `preparar_parquet` | Confere se os intervalos de submissão cobrem a janela, seleciona as escutas pelo horário em que aconteceram e grava o ID de ouvinte, crédito de artista e procedência. Lotes vazios também recebem registro. | `dados/processados/de-2026-11-29-ate-2026-12-04-exclusivo/manifesto.json` e um Parquet por lote |
| `contar_recorrencia` | Cruza os IDs distintos de treino e validação. Conta também os ouvintes que já tinham três créditos de artista diferentes. | `resultados/recorrencia-2026-12-03.json` |

A pasta **até 04/12 exclusivo** guarda apenas escutas anteriores às 00h UTC do dia 04. O lote publicado na madrugada de 04/12 é necessário para completar a validação de 03/12. A partir de 05/12, o fluxo poderá preparar o dia 04 em outra pasta, depois que os arquivos publicados cobrirem o fim do dia. A avaliação do modelo no teste continua sendo uma etapa separada.

## Como interpretar os números

**Recorrência** é a quantidade de IDs de ouvinte que aparecem pelo menos uma vez nos quatro dias de treino e também no dia de validação. O percentual divide essa quantidade pelo total de IDs distintos do treino. Cada pessoa conta uma vez, independentemente do número de faixas que ouviu.

- **Retrospectivo.** Usa todas as escutas com data de treino nos lotes coletados até o fechamento da validação. Responde à pergunta sobre o comportamento observado.
- **Disponível antes da validação.** Para construir o histórico de treino, aceita somente arquivos que o servidor já disponibilizara antes de 03/12 às 00h UTC. Usa o horário `Last-Modified` do TAR oficial como aproximação da disponibilidade pública. Responde a quantos perfis a dupla poderia ter atendido naquele instante usando essa fonte. Nos dois cenários, as escutas de validação são as mesmas.
- **Com três artistas.** Conta quantos recorrentes já tinham pelo menos três nomes de crédito diferentes no respectivo histórico. A comparação remove espaços nas pontas, normaliza Unicode e ignora maiúsculas e minúsculas. Créditos de colaborações e grafias alternativas podem representar artistas de outra forma. Essa contagem mede o público possível para a comparação de recomendações. A qualidade das cinco indicações será medida depois.

Os lotes acompanham a chegada das submissões. Um arquivo de dezembro pode conter músicas ouvidas meses antes. A dupla usa o campo `listened_at` para selecionar os dias e o `user_id` original para reconhecer a mesma conta entre os lotes. Importações que aparecerem depois da coleta podem aumentar os números retrospectivos. [Formato dos lotes](https://listenbrainz.readthedocs.io/en/latest/users/listenbrainz-dumps.html)

## Reproduzir na máquina da dupla

A instalação usa Python 3.12, os pacotes públicos do PyPI e as versões do projeto. Em uma cópia nova, rode na raiz do projeto.

```sh
python3.12 -m venv .venv
PIP_CONFIG_FILE=/dev/null .venv/bin/python -m pip --isolated install --index-url https://pypi.org/simple -c config/airflow-constraints-3.12.txt -r config/requirements-coleta.txt
bin/airflow-local iniciar
```

Para repetir a apuração com os arquivos locais já preparados, execute o comando abaixo. Ele grava o mesmo relatório para os mesmos arquivos.

```sh
.venv/bin/python src/dados/coleta.py medir
```

Para repetir todo o fluxo no painel, use **Trigger** e informe `{"fim_exclusivo":"2026-12-04"}` na configuração da execução. A data é o primeiro dia que deve ficar de fora. O código recusa janelas que avancem sobre o dia UTC ainda em curso.
