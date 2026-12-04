# Demonstrar uma falha do dbt

A escuta pode acontecer em 02/12 e o arquivo só ficar público depois de 03/12 às 00h UTC. Incluir essa linha no treino daria ao recomendador uma informação que a dupla ainda não tinha. O teste `treino_respeita_corte` encontra registros nessas condições.

## Roteiro para a dupla

1. Prepare uma cópia independente do repositório antes da apresentação, com sua própria pasta de dados e seu próprio Airflow. No Linux ou WSL2, siga a [instalação nativa](Coleta-local.md#reproduzir-na-máquina-da-dupla) na cópia. Inicie o painel dessa cópia com `AIRFLOW_LOCAL_PORTA=8782 bin/airflow-local iniciar` e abra **http://127.0.0.1:8782**. Para demonstrar o e-mail, configure o SMTP dessa instalação com o endereço de painel correspondente. [Configuração do e-mail](Hospedagem.md#alertas-por-e-mail)
2. Dispare a DAG com `{"fim_exclusivo":"2026-12-04"}`. Mostre a execução aprovada e a versão registrada em `dados/processados/dbt/2026-12-03/atual.json`.
3. **Na cópia de demonstração**, abra `dbt/models/escutas_treino.sql` e comente apenas a linha que começa com `and publicado_utc <`. Dispare outra execução para a mesma data.
4. Abra o log de `transformar_e_testar`. O teste de corte encontra escutas de lotes publicados tarde. A DAG fica em `failed`, `publicar_tabelas` fica em `upstream_failed` e o arquivo `atual.json` continua apontando para a versão aprovada. Com o SMTP configurado, o alerta indica a execução e a tarefa.
5. Restaure a linha na cópia e dispare uma terceira rodada. Os testes aprovam as tabelas e o Airflow publica a nova versão. A correção é só para a cópia da aula.

A [verificação registrada](../resultados/verificacao-diaria.json) mostra o resultado observado com o Airflow local e dois destinatários de teste capturados por um servidor SMTP de laboratório.
