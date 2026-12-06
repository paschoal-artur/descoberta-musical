# Demonstrar uma falha controlada do dbt

Para evitar vazamento temporal na avaliação de `03/12`, o modelo [escutas_treino.sql](../dbt/models/escutas_treino.sql) exige que a escuta tenha sido ouvida e recebida antes de `2026-12-03 00:00:00 UTC` (`and recebido_utc < ...`) e publicada antes do disparo da DAG às `09:00:00 UTC`. Este roteiro mostra o bloqueio automático do pipeline quando essa trava é removida em uma cópia isolada.

## Passos do ensaio

1. Prepare uma segunda cópia isolada do projeto (ou um ambiente nativo separado com `AIRFLOW_LOCAL_PORTA=8782 bin/airflow-local iniciar`) para não interferir no ambiente da apresentação.
2. Execute a coleta e transformação até `2026-12-04` (`fim_exclusivo: "2026-12-04"`) e confirme o valor atual de `dados/processados/dbt/2026-12-03/atual.json` (versão aprovada inicial).
3. Na cópia de ensaio, abra [dbt/models/escutas_treino.sql](../dbt/models/escutas_treino.sql) e comente apenas a linha:
   `and recebido_utc < timestamp '{{ var("inicio_validacao_utc") }}'`
   (Em ambiente Docker, reconstrua a imagem da cópia com `docker compose up -d --build airflow` para levar o SQL alterado ao contêiner.)
4. Dispare novamente a DAG `coleta_listenbrainz` para `fim_exclusivo: "2026-12-04"` com outro `run_id` (ex.: `ensaio_falha_dbt`).
5. No painel do Airflow, observe:
   - `transformar_e_testar` termina em `failed` com o teste `treino_respeita_corte` acusando as linhas com `recebido_utc >= 2026-12-03` (na janela `29/11–02/12`, a EDA mede **`62.847` escutas** barradas por esse filtro).
   - `publicar_tabelas` e `avaliar_modelo` ficam bloqueadas em `upstream_failed`.
   - `dados/processados/dbt/2026-12-03/atual.json` mantém exatamente a versão aprovada do passo 2.
6. Restaure a condição comentada em `dbt/models/escutas_treino.sql`, reconstrua (se Docker) e dispare nova rodada para comprovar a recuperação e a publicação da nova versão aprovada.
