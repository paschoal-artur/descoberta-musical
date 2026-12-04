# Coleta diária com Airflow e dbt

A rotina diária lê um dia UTC encerrado por execução. As datas automáticas vão de 05 a 10/12, às 06h de Fortaleza. No painel, 05/12 corresponde ao processamento das escutas de 04/12. Lotes podem chegar depois da meia-noite. Se a cobertura estiver incompleta, a tarefa de download tenta novamente. A janela de treino e a data de validação ficam fixas para a comparação de modelos.

| Tarefa no Airflow | O que executa | Saída na máquina que hospeda a coleta |
|---|---|---|
| `baixar_lotes` | Consulta o índice, verifica SHA-256 e cobertura do intervalo pelos lotes. | `dados/brutos/listenbrainz/<lote>/` |
| `preparar_parquet` | Prepara o histórico congelado e a partição do dia UTC. Inclui os lotes disponíveis até o fechamento da partição na manhã seguinte. | `dados/processados/diario/AAAA-MM-DD/` e o histórico que termina em 04/12 exclusivo |
| `transformar_e_testar` | Executa `dbt build` em uma versão nova do banco. Os arquivos SQL e YAML ficam em `dbt/`. | Banco DuckDB e `target/run_results.json` por tentativa |
| `publicar_tabelas` | Atualiza a referência à versão aprovada somente após o sucesso do dbt. | `dados/processados/dbt/AAAA-MM-DD/atual.json` |

O corte da validação é 03/12 às 00h UTC. O treino usa tanto o horário da escuta quanto o de publicação do lote. Uma escuta de 02/12 só publicada em 03/12 fica fora desse treino. A tabela diária trata cada novo dia encerrado. A avaliação do teste de 04/12 é uma etapa posterior da modelagem.

## Reproduzir na máquina da dupla

Em Linux ou Ubuntu no WSL2, com Python 3.12, Bash e `flock`, execute na raiz do projeto.

```sh
python3.12 -m venv .venv
.venv/bin/pip install -c config/airflow-constraints-3.12.txt -r config/requirements-coleta.txt
python3.12 -m venv .venv-dbt
.venv-dbt/bin/pip install -r config/requirements-dbt.txt
bin/airflow-local iniciar
```

Abra **http://127.0.0.1:8780**, entre como `dupla` e consulte a senha em outro terminal com `bin/airflow-local senha`. No painel, use **Trigger** com `{"fim_exclusivo":"2026-12-04"}` para processar 03/12. A data informada é a primeira que deve ficar de fora. Para usar Docker, instalar os alertas por e-mail ou abrir o painel do colega, siga o [guia de hospedagem](Hospedagem.md).

A primeira exploração está preservada em [resultados](../resultados/recorrencia-2026-12-03.json). Para reproduzir aquela consulta pontual, a dupla pode executar `.venv/bin/python src/dados/coleta.py medir` depois de preparar a janela da validação.

Para a apresentação, a dupla pode provocar uma violação de corte temporal em uma cópia isolada e conferir a falha no painel. [Roteiro da demonstração](Demonstrar-falha.md)
