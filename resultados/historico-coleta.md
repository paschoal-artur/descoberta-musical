# Histórico de entrada das escutas

Cada partição corresponde a um dia de escuta em UTC. Os horários de publicação, download e processamento abaixo estão em **Fortaleza (UTC−3)**. O agendamento é às 06h do dia seguinte. Uma recuperação posterior mantém a data real de execução. O [registro versionado da dupla](verificacao-diaria.json) documenta também as rodadas da instalação de entrega. O [manifesto do treino e da validação](../config/lotes-validacao.json) lista o histórico inicial utilizado a partir de 29/11.

| Dia das escutas (UTC) | Situação local | Escutas na partição | Testes dbt aprovados | Resultado do dbt em Fortaleza | Publicação local em Fortaleza |
|---|---|---:|---:|---|---|
| 2026-12-03 | Publicada | 1.094.579 | 9 | 04/12/2026 16:34:22 | 04/12/2026 16:34:25 |
| 2026-12-04 | Publicada | 1.278.055 | 16 | 08/12/2026 09:39:24 | 08/12/2026 09:39:26 |
| 2026-12-05 | Publicada | 1.370.094 | 16 | 08/12/2026 09:40:25 | 08/12/2026 09:40:29 |
| 2026-12-06 | Publicada | 1.316.698 | 16 | 08/12/2026 09:41:06 | 08/12/2026 09:41:09 |
| 2026-12-07 | Publicada | 1.605.965 | 16 | 08/12/2026 09:41:39 | 08/12/2026 09:41:41 |

O volume é a quantidade de eventos que passaram pelo recorte diário. O treino usa filtros adicionais. Cada contagem de testes corresponde à versão do dbt executada nesta máquina. O horário do dbt vem de `run_results.json` da versão publicada. A coluna de publicação local usa o carimbo escrito ao atualizar `atual.json` ou a confirmação da mesma versão do banco no log de publicação do Airflow.

## Histórico inicial de treino

Contagem nos Parquets da janela congelada, antes dos cortes de recebimento e da deduplicação do modelo. O dia 03/12 aparece acima na validação.

| Dia das escutas (UTC) | Escutas antes dos filtros do treino | Lotes com escutas |
|---|---:|---|
| 2026-11-29 | 1.483.526 | 2816, 2818, 2820, 2824, 2826, 2828 |
| 2026-11-30 | 1.672.142 | 2818, 2820, 2824, 2826, 2828 |
| 2026-12-01 | 1.686.951 | 2820, 2824, 2826, 2828 |
| 2026-12-02 | 1.447.148 | 2824, 2826, 2828 |

## Lotes utilizados em cada partição diária

Cada link abre o checksum oficial. A data na fonte vem do cabeçalho HTTP Last-Modified. A conferência local vem da ficha do download ou do log de verificação do Airflow. Um lote pode alimentar mais de um dia. Zero significa que nenhuma escuta do lote entrou naquela partição. As contagens refletem os lotes congelados no manifesto. Uma escuta enviada mais tarde pode aparecer em outro lote.

| Dia das escutas (UTC) | Lote | Escutas | Arquivo publicado na fonte (Fortaleza) | Download conferido localmente (Fortaleza) | SHA-256 |
|---|---:|---:|---|---|---|
| 2026-12-03 | [2826](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2826-20261203-000002-incremental/listenbrainz-spark-dump-2826-20261203-000002-incremental.tar.sha256) | 2 | 02/12/2026 23:18:28 | 04/12/2026 15:31:49 | `93bab46bdf0bfec22a47a957bdc2ea1ebda9f8cc333e80a84ec65af893e0a45b` |
| 2026-12-03 | [2827](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2827-20261203-000003-incremental/listenbrainz-spark-dump-2827-20261203-000003-incremental.tar.sha256) | 0 | 02/12/2026 21:00:12 | 04/12/2026 15:31:52 | `27ed3940c85fabf01fa9d82a6c755a137a9d7fee066c2ff346996519f84972cc` |
| 2026-12-03 | [2828](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2828-20261204-000003-incremental/listenbrainz-spark-dump-2828-20261204-000003-incremental.tar.sha256) | 1.094.577 | 03/12/2026 22:36:51 | 04/12/2026 15:34:56 | `9b8c6b21d2f4245452ca3d382f18bdcc73ae5e8c6eb1e98b213d7fddf502266d` |
| 2026-12-03 | [2829](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2829-20261204-000003-incremental/listenbrainz-spark-dump-2829-20261204-000003-incremental.tar.sha256) | 0 | 03/12/2026 21:00:08 | 04/12/2026 15:34:59 | `e8282024490cd3825ef4d5939c56a4633368918c694c3136401193883d59a941` |
| 2026-12-04 | [2828](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2828-20261204-000003-incremental/listenbrainz-spark-dump-2828-20261204-000003-incremental.tar.sha256) | 0 | 03/12/2026 22:36:51 | 04/12/2026 15:34:56 | `9b8c6b21d2f4245452ca3d382f18bdcc73ae5e8c6eb1e98b213d7fddf502266d` |
| 2026-12-04 | [2829](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2829-20261204-000003-incremental/listenbrainz-spark-dump-2829-20261204-000003-incremental.tar.sha256) | 0 | 03/12/2026 21:00:08 | 04/12/2026 15:34:59 | `e8282024490cd3825ef4d5939c56a4633368918c694c3136401193883d59a941` |
| 2026-12-04 | [2830](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2830-20261205-000003-incremental/listenbrainz-spark-dump-2830-20261205-000003-incremental.tar.sha256) | 1.278.055 | 05/12/2026 00:15:09 | 08/12/2026 09:38:43 | `1f9adaaaa32ae25c30599970e5225c0a5a5e7138511bb23b5596c539b27bd664` |
| 2026-12-05 | [2830](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2830-20261205-000003-incremental/listenbrainz-spark-dump-2830-20261205-000003-incremental.tar.sha256) | 0 | 05/12/2026 00:15:09 | 08/12/2026 09:38:43 | `1f9adaaaa32ae25c30599970e5225c0a5a5e7138511bb23b5596c539b27bd664` |
| 2026-12-05 | [2831](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2831-20261206-000003-incremental/listenbrainz-spark-dump-2831-20261206-000003-incremental.tar.sha256) | 1.370.094 | 05/12/2026 23:57:19 | 08/12/2026 09:38:30 | `8ef77cea9637d4aa2cea29e751ae927407e75de2858e6565dabd12a2a272ba49` |
| 2026-12-05 | [2832](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2832-20261206-000002-incremental/listenbrainz-spark-dump-2832-20261206-000002-incremental.tar.sha256) | 0 | 05/12/2026 21:00:07 | 08/12/2026 09:33:37 | `001a5fa67660374c1aa765070c6fce8a4ec2838f9789fe1c371a42245ebff541` |
| 2026-12-06 | [2831](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2831-20261206-000003-incremental/listenbrainz-spark-dump-2831-20261206-000003-incremental.tar.sha256) | 40 | 05/12/2026 23:57:19 | 08/12/2026 09:38:30 | `8ef77cea9637d4aa2cea29e751ae927407e75de2858e6565dabd12a2a272ba49` |
| 2026-12-06 | [2832](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2832-20261206-000002-incremental/listenbrainz-spark-dump-2832-20261206-000002-incremental.tar.sha256) | 0 | 05/12/2026 21:00:07 | 08/12/2026 09:33:37 | `001a5fa67660374c1aa765070c6fce8a4ec2838f9789fe1c371a42245ebff541` |
| 2026-12-06 | [2833](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2833-20261207-000002-incremental/listenbrainz-spark-dump-2833-20261207-000002-incremental.tar.sha256) | 1.316.658 | 06/12/2026 22:13:49 | 08/12/2026 09:38:19 | `3e564e797f01249ae919084196c0d12cb8bf14ba8566b2fd961192fc2a2a8d44` |
| 2026-12-06 | [2834](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2834-20261207-000003-incremental/listenbrainz-spark-dump-2834-20261207-000003-incremental.tar.sha256) | 0 | 06/12/2026 21:00:09 | 08/12/2026 09:38:23 | `c95da2c7e0a8e0bf0f49287ddc1ec61a6d10f50fa4b438d3ded6deb75b14fa8f` |
| 2026-12-07 | [2833](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2833-20261207-000002-incremental/listenbrainz-spark-dump-2833-20261207-000002-incremental.tar.sha256) | 16 | 06/12/2026 22:13:49 | 08/12/2026 09:38:19 | `3e564e797f01249ae919084196c0d12cb8bf14ba8566b2fd961192fc2a2a8d44` |
| 2026-12-07 | [2834](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2834-20261207-000003-incremental/listenbrainz-spark-dump-2834-20261207-000003-incremental.tar.sha256) | 0 | 06/12/2026 21:00:09 | 08/12/2026 09:38:23 | `c95da2c7e0a8e0bf0f49287ddc1ec61a6d10f50fa4b438d3ded6deb75b14fa8f` |
| 2026-12-07 | [2835](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2835-20261208-000002-incremental/listenbrainz-spark-dump-2835-20261208-000002-incremental.tar.sha256) | 1.605.949 | 07/12/2026 22:48:35 | 08/12/2026 09:40:11 | `9521918c54c8c047f0270a6e86df03443da20c005ca689c2fb1d34c3819f1cbf` |
| 2026-12-07 | [2836](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/listenbrainz-dump-2836-20261208-000003-incremental/listenbrainz-spark-dump-2836-20261208-000003-incremental.tar.sha256) | 0 | 07/12/2026 21:00:09 | 08/12/2026 09:38:36 | `883c5dcaea3613df2bf18c8df3660d6aacb1945d6bf1c5d0fe870670e2c625e1` |

## Como conferir no Airflow

Abra a DAG `coleta_listenbrainz` e procure o identificador da rodada. A data contida no identificador é a data lógica. Os horários Start e End mostram a execução real. Em cada Parquet, `ouvido_utc` informa quando a música tocou, `recebido_utc` quando o ListenBrainz recebeu o evento e `lote` identifica a origem.

- 2026-12-03 · `validacao_entrega_final`
- 2026-12-04 · `scheduled__2026-12-05T09:00:00+00:00`
- 2026-12-05 · `scheduled__2026-12-06T09:00:00+00:00`
- 2026-12-06 · `scheduled__2026-12-07T09:00:00+00:00`
- 2026-12-07 · `scheduled__2026-12-08T09:00:00+00:00`

Para regenerar com os manifestos e relatórios locais, execute `.venv/bin/python -m src.dados.historico` na raiz do projeto.
