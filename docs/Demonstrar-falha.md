# Demonstrar uma falha do dbt

Uma pessoa pode ouvir música em 02/12 e o lote com essa escuta só ser publicado em 03/12. Para prever as descobertas do dia 03, o modelo precisa usar apenas as informações já disponíveis às 00h desse dia. Este exercício mostra o que acontece se a transformação deixar entrar os registros atrasados.

## Preparar a demonstração

1. Prepare uma segunda cópia do projeto, com dados e Airflow próprios. Siga a instalação nativa descrita no guia e inicie o painel de ensaio com `AIRFLOW_LOCAL_PORTA=8782 bin/airflow-local iniciar`. Se usar Docker, faça o ensaio em uma instalação separada da que serve a apresentação.
2. Dispare a DAG para o fim exclusivo `2026-12-04`, aguarde o sucesso e guarde o conteúdo de `dados/processados/dbt/2026-12-03/atual.json`. Ele identifica o banco já aprovado.
3. Na cópia de ensaio, abra `dbt/models/escutas_treino.sql` e comente apenas a condição `and publicado_utc < ...`. Dispare novamente a mesma data de coleta, com outro identificador. No Docker, reconstrua a imagem da cópia após a mudança para que o SQL alterado chegue ao contêiner.
4. No painel, abra o log de `transformar_e_testar`. O teste `treino_respeita_corte` lista as violações. A execução fica em `failed`. As tarefas `publicar_tabelas` e `avaliar_modelo` ficam em `upstream_failed`. Confira que a referência `atual.json` conservou o valor do passo 2.
5. Restaure a condição no SQL. Repita a execução e observe a publicação da nova versão aprovada. Na apresentação, a dupla pode abrir os registros das duas rodadas já preparadas.

No ensaio local com os lotes reais, o teste apontou **1.709.823 linhas** com publicação tardia. O host usado para a turma pode reproduzir o mesmo caso com os lotes congelados. [Evidência das execuções](../resultados/verificacao-diaria.json) · [Instalação nativa](Coleta-local.md#reproduzir-na-máquina-da-dupla)
