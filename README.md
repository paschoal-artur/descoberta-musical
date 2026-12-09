# Lado B · Descoberta musical

> **Universidade Federal do Ceará (UFC) — Departamento de Computação**  
> **Disciplina:** Engenharia de Sistemas Inteligentes (CK0444 · 2026-2) · **Professor:** Lincoln S. Rocha  
> **Equipe (dupla autorizada):** Artur Garcia (554042) e Artur Paschoal (555158)

Escolha três artistas e receba cinco sugestões. O Lado B usa os hábitos de escuta do ListenBrainz para identificar artistas com público em comum. Na API, as três primeiras sugestões usam a soma das afinidades com o trio. As duas últimas priorizam a maior afinidade mínima com os três. Empates usam a soma e depois a ordem do catálogo. Se faltarem artistas com ligação positiva com os três, as vagas restantes seguem a classificação por soma e o preenchimento por popularidade. A aba **Experimento** abre com a validação e o teste do modelo que serve as recomendações. A opção **Experimento original** mostra a primeira avaliação.

## Como executar localmente

Com o Docker em execução, abra um terminal na raiz do projeto (onde está `compose.yaml`) e execute:

```sh
docker compose up -d --build
```

| Serviço | Endereço | O que fazer |
|---|---|---|
| [Lado B (Interface e API)](http://127.0.0.1:8765) | `127.0.0.1:8765` | Buscar três artistas, receber cinco indicações explicadas e consultar a aba **Experimento**. |
| [Swagger / API interativa](http://127.0.0.1:8765/docs) | `127.0.0.1:8765/docs` | Testar `GET /saude`, `GET /artistas`, `POST /recomendacoes` e `GET /experimento`. |
| [Airflow](http://127.0.0.1:8780) | `127.0.0.1:8780` | Acompanhar as execuções da DAG `coleta_listenbrainz` (usuário `dupla`; senha via `docker compose exec airflow bin/airflow-local senha`). |
| [MLflow](http://127.0.0.1:5055) | `127.0.0.1:5055` | Comparar as execuções de validação (`03/12`), a publicação do campeão e a avaliação de teste (`04/12`) no experimento **Descoberta musical**. |

O serviço de recomendações inicia imediatamente usando o binário versionado (`modelos/campeao-3db7148c98d4.joblib`) e os resultados publicados (`resultados/validacao.json` e `resultados/teste.json`). Em segundo plano, `mlflow` e `airflow` reproduzem a coleta, os testes do `dbt` e as avaliações.

## Arquitetura e fluxo de dados

```mermaid
flowchart TD
    A["Airflow · agendamento diário (09h UTC)"] --> B["Python baixa lotes do ListenBrainz e confere SHA-256"]
    B --> C["Python valida cobertura temporal e grava Parquet"]
    C --> D["Airflow executa dbt build no DuckDB"]
    D -->|testes dbt aprovados| E["Publicação atômica da versão do dia"]
    D -->|Falha| F["DAG falha e preserva versão anterior"]
    E --> V["03/12 · compara 3 candidatos e congela o campeão"]
    E --> T["04/12 · avalia o binário congelado (teste final)"]
    V --> M["MLflow registra métricas e artefato joblib"]
    M --> S["FastAPI confere SHA-256 e carrega o binário"]
    S --> R["React exibe 5 recomendações explicadas"]
    T --> H["Resultados exibidos na aba Experimento"]
    E --> J["treino_diario · compara quatro métodos na validação"]
    J --> K["Testa o campeão, registra no MLflow Diário e promove se aprovado"]
    K -->|SHA-256 conferido| S
```

## Resultados observados

O treino abrange **29/11 a 02/12/2026** (`6.225.708` escutas deduplicadas de `41.243` ouvintes após o corte temporal). Na validação de **03/12/2026**, os três métodos candidatos fizeram cinco recomendações para os mesmos **18.458 ouvintes elegíveis**. Um acerto ocorre quando ao menos uma das cinco indicações aparece nas escutas do dia avaliado e não constava no histórico observado daquele ouvinte.

| Etapa | Método | Ouvintes | Acertos | Hit Rate@5 | Artistas indicados | Cobertura do catálogo |
|---|---|---:|---:|---:|---:|---:|
| Validação (03/12) | Popularidade | 18.458 | 1.289 | 6,98% | 23 | 1,15% |
| Validação (03/12) | **Similaridade de cosseno (campeão)** | 18.458 | **2.682** | **14,53%** | 1.597 | 79,85% |
| Validação (03/12) | SVD (32 dimensões) | 18.458 | 1.804 | 9,77% | 1.985 | 99,25% |
| **Teste final (04/12)** | **Similaridade de cosseno (congelado)** | **19.837** | **2.986** | **15,05%** | **1.608** | **80,40%** |

Na validação, a similaridade de cosseno superou a popularidade em `1.393` ouvintes (`+7,55` pontos percentuais de Hit Rate@5) e foi congelada com SHA-256 `3db7148c98d4780e9cdcba7ca405f0ceb3e57a5123b0bcd765d4faf35edd8903`. No teste independente de **04/12/2026**, exatamente o mesmo binário obteve **15,05%** de Hit Rate@5 sobre **19.837** ouvintes.

Em 03/12, **12.612 dos 18.458** ouvintes escutaram pelo menos um artista do catálogo que ainda não aparecia em seu histórico. Para os outros 5.846, nenhuma lista de cinco artistas elegíveis poderia acertar naquele dia. Os mesmos 2.682 acertos correspondem a 21,27% entre quem tinha uma descoberta possível. A comparação oficial inclui todos os 18.458 ouvintes.

[Validação (03/12)](resultados/validacao.json) · [Teste final (04/12)](resultados/teste.json) · [Análise exploratória](notebooks/analise_exploratoria.ipynb) · [Critérios e plano do trabalho](docs/Plano-de-execucao.md)

## Campeão de cada dia

A DAG `treino_diario` roda às **06h de Fortaleza**, espera as partições aprovadas e recupera dias pendentes desde a rodada de 05/12. No MLflow, abra **Descoberta musical · Diário por MBID** para acompanhar o catálogo corrigido. As rodadas anteriores por nome estão em **Descoberta musical · Diário**. Cada execução principal mostra a data do teste e o método vencedor. Expanda a linha para comparar popularidade, cosseno e SVD na validação. A execução principal contém o teste do vencedor, o arquivo do modelo, os hashes dos manifestos e o relatório do dbt. Quando o campeão diário supera a linha de base por popularidade na validação, obtém acertos no teste e avança `dia_teste`, ele é promovido atomicamente para `modelos/diario/` (com SHA-256). A API FastAPI sobe imediatamente com o binário oficial congelado como fallback garantido e recarrega automaticamente o campeão diário após validar o SHA-256, expondo `origem`, `corte_utc` e `dia_teste` em `GET /saude`, e a aba **Experimento** consulta `/experimento/atual` para exibir a avaliação da versão carregada. A opção **Experimento original** consulta `/experimento` e mostra os resultados de `03/12` e `04/12`.

O experimento **Descoberta musical · Distribuição do Top 5** compara as três regras com o mesmo modelo e os mesmos perfis. Nos quatro dias de 04 a 07/12, mudar só a quinta vaga obteve 15,36% de Hit Rate@5 e 20,84% de listas com o mesmo favorito liderando as cinco sugestões. Mudar a quarta e a quinta obteve 15,27% e 17,82%, respectivamente, em 80.152 avaliações ouvinte-dia. O relatório por data inclui a similaridade média entre os públicos dos dez pares de sugestões de cada lista. O dia 03/12 consta como referência separada.

Na rodada de 08/12, o treino usa a janela deslizante de até **7 dias** (`29/11` a `05/12`), a validação escolhe o campeão em 06/12 e o teste avalia o arquivo escolhido em 07/12. A partir de 09/12, o início do treino avança um dia por rodada para manter o teto de 7 dias e evitar crescimento linear. O treino aceita escutas ouvidas e recebidas antes do início da validação e lotes publicados até o horário da previsão (limite exclusivo de 09h UTC). Na rotina diária, validação e teste contam as escutas entre 09h UTC e a meia-noite, disponíveis antes das 09h UTC seguintes. Assim é possível simular o que já havia sido publicado no instante de cada decisão. O experimento oficial usa o dia inteiro para avaliação.

## Créditos de artistas no treino diário

Uma reprodução conta uma vez na tabela de escutas. No perfil do ouvinte, cada artista identificado em `artist_credit_mbids` recebe um crédito. Uma faixa de Travis Scott com Don Toliver acrescenta uma escuta a cada um. O ETL elimina IDs repetidos na mesma reprodução. A banda Travis e o rapper Travis Scott têm IDs distintos.

Quando o lote traz apenas texto, o dbt aceita uma grafia já associada a um único conjunto de participantes no treino. Créditos ambíguos ficam disponíveis para auditoria na tabela de escutas. O ETL conserva nomes de bandas com vírgulas ou “&”. A interface mostra os nomes consultados no MusicBrainz em 08/12/2026, versionados em `config/nomes-musicbrainz.csv`. Para IDs fora dessa lista, usa a grafia individual do lote quando disponível.

O experimento **Descoberta musical · Créditos de artistas** compara o catálogo anterior por nome e o catálogo por MBID. Os dois usam cosseno, a regra das duas últimas vagas, o mesmo corte de treino e os mesmos ouvintes elegíveis em cada dia. O alvo é um artista identificado por MBID que o ouvinte descobriu no dia avaliado. Cada vaga vale no máximo um artista. Para reproduzir a comparação, defina `MLFLOW_TRACKING_URI` e execute `.venv-modelos/bin/python -m src.modelos.comparar_creditos 2026-12-07`.

Na comparação de 04 a 07/12, a base pareada somou 78.788 avaliações de ouvinte por dia. O catálogo por nome acertou 11.290 vezes (14,33%) e o catálogo por MBID, 12.503 (15,87%). No treino fixo que alimentou essa comparação, 4.760.236 escutas já continham pelo menos um MBID, 392.114 receberam créditos por correspondência de grafia e 1.073.358 ficaram sem identificação de artista.

### Experimento manual de hiperparâmetros

A DAG `grade_beta` roda em paralelo ao campeonato publicado. No Airflow, dispare-a com a data de teste no campo `teste`. Ela usa a janela de treino do campeonato e compara os betas 0,1, 0,2, 0,3, 0,4 e 0,5 na véspera do teste. O MLflow registra cada tentativa como execução filha em **Descoberta musical · Grade temporal de beta**. O teste e o artefato experimental correspondem ao beta escolhido na validação. A API continua seguindo o ponteiro da DAG `treino_diario`.

Para auditar o campeão servido da mesma data, ative `auditar_nomes`. O artefato `prioridades-nomes.json` conta em quantas posições do top 5 cada MBID sem nome apareceu para os trios da avaliação, usando as mesmas exclusões da interface. O comando `python -m src.dados.nomes_exibicao prioridades-nomes.json --limite 40 --relatorio enriquecimento.json` resolve os primeiros IDs por crédito individual identificado ou consulta exata ao MusicBrainz e atualiza `config/nomes-exibicao.csv`. A API lê essa tabela na carga de cada binário. Ao reconstruir e reiniciar somente o serviço, os nomes da busca e das recomendações são atualizados sem alterar o treino ou a versão do modelo.

## Catálogo do treino diário e da API

Cada rodada diária inclui todos os MBIDs presentes nas escutas de treino da janela, inclusive artistas com um único ouvinte. O tamanho varia a cada dia. O cosseno guarda um índice esparso de presença por ouvinte e artista. Ao receber um trio, a API calcula três linhas de público em comum e afinidade. O SVD guarda os vetores dos artistas e também calcula a afinidade do trio sob demanda. A popularidade usa a ordem de público do treino. O quarto candidato diário é o cosseno assimétrico. Ele usa o mesmo índice e reduz o peso do tamanho do público do candidato na normalização (beta de 0,2). Os quatro métodos são avaliados com os mesmos trios e o mesmo catálogo.

Em `GET /saude`, `artistas` informa a contagem da versão carregada, `criterio_catalogo` informa o recorte e `calculo_afinidade` indica como o modelo atende a requisição. A busca aceita nome ou MBID. O parâmetro `limite` controla quantas sugestões a busca devolve. A referência histórica reproduzível de 04/12 usa o Top 2.000.

Na rodada de 07/12 com o protocolo anterior de três candidatos, o treino incluiu 212.454 artistas. Na validação de 06/12, o cosseno acertou para 1.605 dos 21.908 ouvintes, o SVD para 1.015 e a popularidade para 968. No teste de 07/12, o campeão acertou para 2.134 dos 25.733 ouvintes elegíveis (8,29%). A ampliação também muda quais ouvintes entram na avaliação e quais são seus três favoritos. A comparação pareada abaixo mantém os trios fixos para isolar o efeito dos candidatos. [Resultado diário com o catálogo integral](resultados/treino-integral-2026-12-07.json)

O catálogo conserva cada MBID inclusive quando o treino e o arquivo de nomes não fornecem uma grafia individual. Nessa rodada, 51.744 artistas aparecem pelo identificador na busca e nas recomendações. Um exemplo pesquisável pelo nome é Aishah, que teve um ouvinte e ocupou a posição 200.000 na ordenação por público.

## Comparação pareada do cosseno com o catálogo completo

No teste de 07/12, os três catálogos receberam os mesmos trios dos 22.628 ouvintes do experimento diário. A avaliação exclui os artistas que cada pessoa já conhecia. Cada par ouvinte–artista conta uma vez. Para calcular o cosseno, o índice recupera quem ouviu cada artista do trio e conta quais outros artistas essas pessoas ouviram. Com os 2.000 artistas originais, as cinco indicações coincidiram com a referência para cada ouvinte.

| Candidatos da janela de treino | Artistas | Ouvintes com acerto | Hit Rate@5 |
|---|---:|---:|---:|
| Top 2.000 | 2.000 | 2.507 | 11,08% |
| Todos com pelo menos cinco ouvintes | 60.979 | 2.517 | 11,12% |
| Todos os IDs de artista observados | 212.454 | 2.514 | 11,11% |

Dos 10.030.870 eventos de treino, 8.188.981 tinham créditos de artista resolvidos. Os dois índices numéricos e as normas para o catálogo completo ocuparam 40,15 MB. O bloco com três linhas de afinidade ocupa 2,55 MB. Essas medidas descrevem os arrays. O processo também usa memória para os dados, o cálculo temporário e a avaliação.

Para repetir, rode `.venv-modelos/bin/python -m src.modelos.catalogo_amplo 2026-12-07`. Com `MLFLOW_TRACKING_URI` configurada, o resultado aparece em **Descoberta musical · Catálogo ampliado**. O experimento mede o efeito de ampliar os candidatos em um dia de teste. A seleção e a publicação no serviço seguem o protocolo diário. [Resultado da comparação](resultados/catalogo-amplo-2026-12-07.json)

## Histórico das coletas

O [histórico diário de entrada das escutas](resultados/historico-coleta.md) mostra as contagens por lote, a publicação pelo ListenBrainz, a conferência do download e o processamento local. A tarefa de publicação atualiza o histórico. Para regenerá-lo manualmente, execute `.venv/bin/python -m src.dados.historico` na raiz do projeto.

## Estrutura do repositório

| Diretório / Arquivo | Conteúdo |
|---|---|
| `dags/`, `bin/`, `config/` | DAGs de coleta e treino diário, script de inicialização local, dependências e manifesto fixo dos lotes de validação (`config/lotes-validacao.json`). |
| `src/dados/`, `dbt/` | Módulo de Pipeline de Dados: download retomável com SHA-256, partições Parquet, modelos SQL do dbt e testes de qualidade no DuckDB. |
| `notebooks/` | Análise Exploratória de Dados (`analise_exploratoria.ipynb`) com justificativa quantitativa do corte temporal, normalização e catálogo. |
| `src/modelos/`, `modelos/` | Módulo de Pipeline de Modelos: comparação de três candidatos no experimento original e quatro no treino diário, treino do campeão, rastreamento no MLflow e binário `.joblib` compactado (`3,1 MB`). |
| `src/servico/`, `frontend/` | Módulo de Serviço: API FastAPI com verificação de integridade do binário e interface web em React + TypeScript + Vite. |
| `resultados/`, `tests/`, `docs/` | Resultados verificados, testes automatizados e documentação técnica para reprodução e arguição. |

[Guia de coleta e dbt](docs/Coleta-local.md) · [Hospedagem e comandos](docs/Hospedagem.md) · [Roteiro de verificação e apresentação](docs/Roteiro-de-validacao.md) · [Demonstração de falha do dbt](docs/Demonstrar-falha.md) · [Especificação da disciplina](docs/TrabalhoFinal.pdf)
