# Como apresentar o Lado B

“Se eu disser três artistas de que gosto, como vocês chegam a cinco sugestões? E como provam que o modelo desta tela é o que vocês treinaram?” Deixe o público escolher um trio no começo e guarde a consulta para o final. O fio da apresentação é acompanhar uma escuta do ListenBrainz até a previsão da API.

A proposta abaixo ocupa **12 minutos**, ajustáveis ao tempo da banca. O enunciado pede que o grupo justifique o recorte de dados, compare candidatos, gere o binário campeão e demonstre seu uso pela API. Para a dupla, uma divisão possível é a primeira pessoa conduzir até a publicação do banco e a segunda assumir no treino, com as duas preparadas para explicar o percurso inteiro. [Especificação da disciplina](TrabalhoFinal.pdf)

## O que mostrar e o que dizer

| Tempo | Tela | Fala e evidência |
|---|---|---|
| 0:00–1:00 | Lado B, aba **Descobrir** | **Motivação e objetivo.** Uma lista de artistas populares tende a ser igual para todo mundo. Queremos recomendar cinco artistas a partir de três escolhas. Para avaliar, observamos se a pessoa escutou pelo menos um dos cinco pela primeira vez dentro da janela observada. |
| 1:00–2:00 | Diagrama abaixo | **Arquitetura.** O Airflow coordena duas DAGs. Uma publica dados aprovados. A outra compara candidatos, registra o resultado no MLflow e, se o campeão atende aos critérios, publica o arquivo para a API. O React consulta a FastAPI. |
| 2:00–4:00 | Notebook, seções 2, 4 e 5 | **EDA e recorte.** No treino do experimento original, as 6.289.767 escutas brutas caíram para 6.225.708 após excluir 62.847 envios tardios e 1.212 duplicatas. Os 2.000 artistas com mais ouvintes distintos cobriam 46,49% das escutas do catálogo por nome. O ouvinte mediano tinha 69 escutas e o máximo era 18.146. Por isso usamos presença por ouvinte e artista na comparação dos públicos. |
| 4:00–6:30 | Airflow, grafo de **coleta_listenbrainz**, e histórico de coletas | **ETL e qualidade.** Abra uma execução e mostre download, Parquet, dbt/DuckDB e publicação. O manifesto liga um dia aos lotes e aos seus hashes. Separe quando a música foi ouvida, quando a plataforma recebeu o evento e quando o lote ficou disponível. No catálogo diário, uma faixa de Travis Scott com Don Toliver continua sendo uma reprodução e atribui um crédito a cada artista identificado. O banco só é publicado depois dos testes. |
| 6:30–8:00 | Airflow, **treino_diario**, depois MLflow | **Treino e seleção.** O sensor espera as partições aprovadas. Na rodada de 08/12, o treino cobre 29/11 a 05/12, a validação de 06/12 escolhe entre popularidade, cosseno e SVD e o teste de 07/12 mede o vencedor. Mostre o ID da execução do Airflow na tag `execucao_airflow` do MLflow. |
| 8:00–9:30 | MLflow, experimento **Descoberta musical · Diário por MBID** | **Rastreabilidade.** Abra as três execuções de validação e o resultado do teste na execução principal. Em `comparacao.json`, mostre a decisão de promoção. Abra também `manifestos.json`, o relatório do dbt e o binário em `modelo/campeao.joblib`. Copie os primeiros 12 caracteres do parâmetro `sha256` para comparar com a API. |
| 9:30–11:15 | Swagger e interface do **Docker** | **Serviço.** Em `GET /saude`, confira `origem`, `dia_teste`, `metodo` e `versao`. Mostre o número de artistas, `criterio_catalogo=todos_do_treino` e `calculo_afinidade=sob_demanda`. Execute `POST /recomendacoes` com o trio do início. Mostre cinco artistas distintos, a versão na resposta e a conexão de uma sugestão com o trio. Repita um artista na requisição para mostrar a validação HTTP 422. |
| 11:15–12:00 | Resultado na tela | **Desafios e conclusão.** Explique que “novo” depende da janela observada e que os dados refletem os ouvintes do ListenBrainz. Feche mostrando a sequência de evidências que permite a outra pessoa reproduzir a recomendação. |

Na demonstração, passem do notebook para uma coleta com a frase “O notebook mede a cobertura do recorte original. Hoje a janela diária inclui todos os artistas identificados no treino”. Na passagem para a API, perguntem “Qual dos quatro candidatos da rodada diária está respondendo agora?”. [Notebook executado](../notebooks/analise_exploratoria.ipynb) · [Histórico das coletas](../resultados/historico-coleta.md)

```mermaid
flowchart LR
    LB[ListenBrainz] --> C[Airflow · coleta]
    C --> P[Parquet e manifesto]
    P --> D[dbt e DuckDB]
    D -->|Testes aprovados| B[Banco publicado]
    B --> T[Airflow · treino diário]
    T --> M[MLflow · parâmetros, métricas e binário]
    T -->|Promoção aprovada| V[Volume de modelos · binário e SHA-256]
    V --> A[FastAPI]
    A --> I[React e Swagger]
```

O treinador grava o mesmo binário no MLflow e no volume de modelos compartilhado pelo Compose. A FastAPI verifica o arquivo nesse volume e recarrega a versão publicada. Isso permite demonstrar a ligação entre experimento e serviço comparando os hashes.

## Ensaio antes da apresentação

1. Na raiz do repositório, reconstrua os serviços com os volumes existentes. `docker compose ps` informa as portas efetivamente publicadas. No computador da dupla, a configuração local usa Airflow em 8781, MLflow em 5056 e aplicação em 8765. As portas padrão do repositório são 8780, 5055 e 8765. Use a aplicação da porta **8765** na apresentação.

   ```sh
   docker compose build airflow servico
   docker compose up -d --no-build --wait
   docker compose ps
   ```

2. Para reproduzir o exemplo de dezembro, rode o ensaio abaixo. Ele pede ao Airflow que execute primeiro a coleta e depois o treino, aguarda as tarefas, lê o relatório do dbt, baixa o binário do MLflow e confere o hash e a resposta da FastAPI. O comando usa o usuário do contêiner e a credencial interna do Airflow. Se o Docker do computador exigir `sudo`, acrescente-o antes de `docker`.

   ```sh
   docker compose exec -T airflow .venv-modelos/bin/python -u - 2026-12-07 < bin/ensaio-docker.py
   ```

   Para mostrar a rodada mais recente, use como argumento o dia de teste já encerrado. As partições de treino e validação precisam estar disponíveis. A DAG agendada pode recuperar as partições pendentes. Uma execução antiga pode ser consultada no MLflow mesmo quando a API já promoveu uma data mais recente. O ensaio acusa essa diferença. Em uma repetição com os mesmos dados e protocolo, o treinador pode reutilizar uma execução anterior do MLflow. Nesse caso, o ID de origem indica qual execução produziu o binário.

3. Registre os dois IDs das DAGs, o ID do MLflow e a versão da API impressos pelo ensaio. Deixe abertas as abas do notebook, da coleta, do treino, do MLflow, de `/docs` e da interface. Durante a fala, use a execução concluída para mostrar os logs e faça a consulta à API ao vivo. Assim o tempo da banca fica disponível para explicar decisões de engenharia.

4. Na consulta, um exemplo reproduzível é `{"artistas":["Taylor Swift","Slipknot","Travis Scott"]}`. Para testar a busca, digite `scott travis`. Para testar a validação, use `{"artistas":["Taylor Swift","Taylor Swift","Travis Scott"]}`. O top 5 pode mudar quando o campeão diário muda.

## Evidências do ensaio de 08/12/2026 no Docker

| Camada | O que a dupla pode abrir |
|---|---|
| Airflow e dbt | A coleta `ensaio__20261208T184113534463` aprovou **21 testes** e publicou a partição de 07/12. Nessa coleta, `avaliar_modelo` aparece como `skipped` porque essa tarefa só reproduz o experimento original de 03 e 04/12. O treino do dia aparece na outra DAG. [Coleta no Airflow](http://127.0.0.1:8781/dags/coleta_listenbrainz/runs/ensaio__20261208T184113534463) |
| Dados do treino | A janela de 29/11 a 05/12 forneceu **10.030.870 escutas**, das quais **641.959** tinham mais de um ID de artista. Os créditos separados permitem que uma colaboração conte para o histórico de cada artista. |
| Treino e MLflow | A DAG `treino_diario` concluiu a execução `ensaio__20261208T184223926394`. Na validação de 06/12, o Hit Rate@5 foi **4,82%** para popularidade, **6,68%** para SVD e **9,85%** para cosseno. No teste de 07/12, o cosseno acertou para **2.507 dos 22.628 ouvintes elegíveis (11,08%)**. [Treino no Airflow](http://127.0.0.1:8781/dags/treino_diario/runs/ensaio__20261208T184223926394) · [Execução e artefatos no MLflow](http://127.0.0.1:5056/#/experiments/6/runs/6df4e5128a9c4bcda374f999514b8c27) |
| Publicação | O SHA-256 do binário baixado do MLflow foi `2b5ab5a6b9a468d689c3ae0a36a3b8a23708969a7db013e10a831ad332fd9ff1`. A API respondeu com a versão `2b5ab5a6b9a4`, origem `diario` e identidade `mbid`. [Saúde da API](http://127.0.0.1:8765/saude) |
| Consulta ao vivo | Com **Taylor Swift, Slipknot e Travis Scott**, a API retornou **The Weeknd, Future, Drake, Eminem e Arctic Monkeys**, nessa ordem. Uma segunda chamada com Taylor Swift repetida retornou HTTP 422. Na busca, “Travis” e “Travis Scott” aparecem com IDs distintos. [Interface](http://127.0.0.1:8765/) · [Swagger](http://127.0.0.1:8765/docs) |

Os links acima abrem a instalação Docker da dupla. Os identificadores permitem localizar as execuções mesmo quando uma rodada posterior muda a versão ativa da API.

## Respostas curtas para a arguição

- **Quais métodos entram no treino diário?** Popularidade estabelece a linha de base. Cosseno compara públicos em comum ajustando pelo tamanho de cada público. SVD aprende uma representação de 32 dimensões. O cosseno assimétrico reduz a penalização pelo tamanho do público do candidato. Os quatro usam a mesma janela de validação. O experimento original comparou popularidade, cosseno e SVD.
- **O que representa um acerto?** Pelo menos uma das cinco indicações apareceu entre os artistas novos ouvidos naquele dia. Na avaliação offline conhecemos o histórico do ouvinte e excluímos os artistas já ouvidos. Na interface, conhecemos apenas os três artistas informados.
- **Que número mostrar?** Na aba **Experimento**, o cosseno obteve 14,53% na validação e 15,05% no teste do experimento original por nome. Na aba do MLflow diário, leia o resultado da rodada que está demonstrando. Ela usa IDs de artista, outra janela temporal e o corte de disponibilidade das escutas. [Validação original](../resultados/validacao.json) · [Teste original](../resultados/teste.json)
- **Que ganho veio do ETL?** Na comparação por nome versus MBID de 04 a 07/12, foram 78.788 avaliações ouvinte-dia pareadas. O Hit Rate@5 passou de 14,33% para 15,87%. Grafias ambíguas sem IDs continuam auditáveis na tabela de eventos. [Resultados e protocolo](../README.md#créditos-de-artistas-no-treino-diário)
- **E se os dados ou o modelo falharem?** Uma reprovação do dbt bloqueia a publicação da nova versão. Para promover um campeão diário, ele deve superar popularidade na validação, registrar acerto no teste e respeitar a data já publicada. A API confere a integridade antes de trocar o modelo ativo. [Ensaio de falha em cópia isolada](Demonstrar-falha.md)
- **Por que as vagas 4 e 5 podem surpreender?** No campeão por cosseno, as três primeiras posições usam a soma das afinidades. As duas últimas priorizam candidatos cuja ligação mais fraca com o trio é maior, quando há ligação positiva com os três. Os ouvintes em comum são contados para cada par.
