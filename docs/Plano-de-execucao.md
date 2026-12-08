# Plano, decisões metodológicas e resultados do trabalho

**Equipe:** Artur Garcia (554042) e Artur Paschoal (555158) — dupla autorizada pela disciplina **CK0444 (Engenharia de Sistemas Inteligentes · UFC · 2026-2 · Prof. Lincoln S. Rocha)**.

**Pergunta do projeto.** Conhecer os três artistas mais ouvidos de uma pessoa em uma janela recente permite recomendar outros cinco artistas inéditos para ela que aparecerão em sua escuta futura? Como referência de base, comparamos recomendações personalizadas (similaridade de cosseno entre públicos e SVD) contra popularidade global. A unidade de avaliação é o ouvinte.

## 1. O recorte dos dados e a análise exploratória

Os lotes incrementais públicos do ListenBrainz trazem eventos de escuta com horário da reprodução (`listened_at`), momento em que o servidor recebeu a submissão (`created`), identificador do ouvinte (`user_id`), nome do artista (`artist_name`) e identificadores auxiliares (`artist_credit_id`, `recording_msid`). Todos os cálculos da análise exploratória estão registrados e reproduzidos em [notebooks/analise_exploratoria.ipynb](../notebooks/analise_exploratoria.ipynb).

Os 12 arquivos da janela de treino + validação (`29/11` a `03/12`) somaram `7.384.346` escutas; os 3 arquivos do dia de teste (`04/12`) somaram `1.278.055` escutas. Os endereços e hashes SHA-256 estão congelados em [config/lotes-validacao.json](../config/lotes-validacao.json).

| Etapa | Dias UTC (2026) | Regra de recorte e decisão |
|---|---|---|
| Treino | 29/11 a 02/12 | Exige `ouvido_utc` no intervalo `[29/11 00h, 03/12 00h)`, `recebido_utc < 03/12 00h` e `publicado_utc < 03/12 09h UTC` (horário da DAG). Inclui integralmente o lote `2826` de `02/12` (publicado às `02:18 UTC`), barra `62.847` submissões tardias e bloqueia qualquer dado do dia `03/12` em diante. |
| Validação | 03/12 | Compara os três métodos candidatos sobre a mesma população elegível. Seleciona o maior `Hit Rate@5` (em empate: popularidade, cosseno, SVD). |
| Teste final | 04/12 | Mantém exatamente o mesmo catálogo, perfis de treino e binário `.joblib` congelado na validação para medir generalização fora da seleção. |

**Preparação e limpeza ([src/dados/](../src/dados/coleta.py) e [dbt/](../dbt/models/escutas_treino.sql)).**
- O Python verifica SHA-256 dos `.tar`, confere cobertura contínua dos intervalos `START_TIMESTAMP`–`END_TIMESTAMP` e grava Parquets particionados.
- No DuckDB gerenciado pelo `dbt`, `escutas_treino.sql` aplica o corte temporal triplo, descarta nomes vazios (`0` registros nulos no recorte), preserva `artista_exibicao` (NFC) e deduplica repetições idênticas por `(ouvinte, ouvido_utc, coalesce(recording_msid, artista))`, removendo `1.212` duplicatas e consolidando **`6.225.708` escutas** de **`41.243` ouvintes**.
- **Normalização vs. `artist_credit_id`:** `25,87%` das escutas válidas não possuem `artist_credit_id` preenchido. Por isso adotamos `lower(nfc_normalize(trim(artista)))` como chave, reduzindo `495.074` grafias brutas para `478.023` chaves normalizadas (`17.051` variações de caixa/Unicode unificadas). Artistas homônimos podem ser agrupados sob o mesmo nome, limitação conhecida dessa chave.
- **Privacidade do artefato:** o `user_id` aparece apenas na preparação e avaliação offline. O binário `.joblib` servido na API contém somente nomes do catálogo, contagens agregadas de público e coocorrência entre artistas.

**Catálogo do experimento histórico (`CATALOGO = 2000`, mínimo de `5` ouvintes).** Dos `478.023` artistas presentes no treino, `54.538` (`11,41%`) têm ao menos `5` ouvintes distintos. Como mostra a tabela de cobertura em [notebooks/analise_exploratoria.ipynb](../notebooks/analise_exploratoria.ipynb), os **Top-2.000** artistas (cujo 2.000º artista possui `99` ouvintes distintos no treino) cobrem **`46,49%`** de todas as escutas e **`28,69%`** dos `1.902.759` pares ouvinte–artista, permitindo calcular e servir a matriz `2000 × 2000` em CPU em milissegundos e compactar o binário em **`3,1 MB`** (ao recalcular a matriz de similaridade no startup a partir da matriz de coocorrência).

**Atividade dos ouvintes e matriz binária.** A mediana no treino é de `26` artistas distintos e `69` escutas por ouvinte (p99: `290` artistas / `1.454` escutas), porém há `224` contas com mais de `2.000` escutas em 4 dias (máximo de `18.146` escutas / `2.805` artistas). Por isso, os modelos operam sobre uma **matriz de presença binária** (`0/1` por par ouvinte–artista), impedindo que contas automatizadas ou repetições excessivas de uma mesma faixa dominem os pesos.

**Funil de avaliação.** Entra na avaliação todo ouvinte presente no treino com pelo menos `3` artistas no catálogo Top-2.000 (`28.236` pessoas), ao menos `5` artistas disponíveis para sugestão e alguma escuta no dia avaliado:
- **Validação (`03/12`):** `26.020` ativos no dia → `24.430` retornaram do treino → **`18.458` elegíveis** (`12.612`, ou `68,33%`, ouviram ao menos 1 artista novo do catálogo — teto teórico do `Hit Rate@5`).
- **Teste final (`04/12`):** `28.660` ativos no dia → `26.251` retornaram do treino → **`19.837` elegíveis** (`14.097`, ou `71,06%`, com ao menos 1 artista novo no catálogo).
- Na avaliação offline, os 3 artistas mais ouvidos no treino formam as sementes e todos os artistas já ouvidos no treino pela pessoa são excluídos das 5 sugestões; quem escuta apenas conhecidos ou artistas fora do catálogo permanece no denominador como erro. Na API, o usuário informa 3 artistas e a rota exclui os 3 informados.

## 2. Métodos candidatos e interpretação dos resultados

- **Popularidade:** recomenda os artistas disponíveis com maior número de ouvintes distintos no treino.
- **Similaridade de cosseno (campeão):** mede a interseção entre os públicos de dois artistas dividida pela raiz do produto dos tamanhos dos públicos (`|A ∩ B| / sqrt(|A|·|B|)`), somando a afinidade do candidato com as três sementes e completando por popularidade caso faltem candidatos com afinidade positiva. Na explicação da recomendação, aponta a semente de maior similaridade.
- **SVD:** aplica `TruncatedSVD` com `32` dimensões sobre a matriz esparsa binária ouvinte × artista (`n_iter=7`, `random_state=42`) e recomenda por produto interno normalizado entre vetores latentes de artistas.

| Fase | Método | Ouvintes | Acertos | Hit Rate@5 | Artistas recomendados | Cobertura |
|---|---|---:|---:|---:|---:|---:|
| Validação (03/12) | Popularidade | 18.458 | 1.289 | 6,98% | 23 | 1,15% |
| Validação (03/12) | **Cosseno** | 18.458 | **2.682** | **14,53%** | 1.597 | 79,85% |
| Validação (03/12) | SVD | 18.458 | 1.804 | 9,77% | 1.985 | 99,25% |
| **Teste (04/12)** | **Cosseno (congelado)** | **19.837** | **2.986** | **15,05%** | **1.608** | **80,40%** |

O SVD alcançou a maior cobertura (`99,25%`), mas teve menor precisão (`9,77%`), pois a compressão para 32 dimensões suaviza afinidades de nicho frente ao cosseno exato (`14,53%`). O binário campeão ([campeao-3db7148c98d4.joblib](../modelos/campeao-3db7148c98d4.joblib)) foi congelado em [modelos/selecao.json](../modelos/selecao.json) e obteve **15,05%** no dia seguinte (`04/12`), confirmando consistência temporal fora da janela de escolha do método.

**Limitações.** "Novo" refere-se à ausência na janela observada de 4 dias; escutas futuras ocorrem naturalmente sem recomendação e servem como proxy observável de interesse; e a população do ListenBrainz reflete ouvintes ativos da plataforma naquela semana. [Validação completa](../resultados/validacao.json) · [Teste final](../resultados/teste.json)

## 3. Atendimento aos requisitos da disciplina

| Requisito de [TrabalhoFinal.pdf](TrabalhoFinal.pdf) | Implementação no repositório | Evidência e demonstração |
|---|---|---|
| **Módulo 1 · Pipeline de Dados e EDA** | Airflow agenda; Python valida SHA-256/cobertura e gera Parquets; `dbt build` transforma e roda 16 testes no DuckDB; Jupyter Notebook documenta a EDA. | Lotes versionados em `config/lotes-validacao.json`, SQL em `dbt/models/escutas_treino.sql`, 16 testes aprovados, falha controlada em `Demonstrar-falha.md` e EDA em `notebooks/analise_exploratoria.ipynb`. |
| **Módulo 2 · Pipeline de Modelos** | SciPy e scikit-learn implementam os 3 candidatos; MLflow registra parâmetros, métricas e artefato; seleção congelada por SHA-256. | 5 execuções no MLflow (`validacao-*`, `publicacao-do-campeao`, `teste-cosseno`), validação (`03/12`), teste independente (`04/12`) e `.joblib` compactado (`3,1 MB`). |
| **Módulo 3 · Serviço via API** | FastAPI valida o SHA-256 do binário na inicialização e serve a interface React + TypeScript + Vite. | Demonstração interativa na UI e no Swagger (`/docs`) com normalização de entrada e explicação por público em comum. |
| **Entrega e arguição** | Dupla **Artur Garcia (554042)** e **Artur Paschoal (555158)**; pacote completo com `4,2 MB`. | Envio do código via SIGAA até **08/12/2026** pelo representante definido pela dupla; arguição oral conjunta até **10/12/2026**. |

## 4. Cronograma até a entrega

| Data | Marco | Situação |
|---|---|---|
| 04/12 | Pipeline de coleta, dbt, experimento de validação, API e interface React implementados. | Concluído |
| 05/12 | Auditoria completa de conformidade frente ao enunciado. | Concluído ([Auditoria](Auditoria.md)) |
| 06/12 | Correção do corte temporal (inclusão de `02/12`), deduplicação, compactação do binário (`3,1 MB`), execução completa em Docker (validação `03/12`, teste `04/12`), notebook de EDA e 15 testes `unittest` aprovados. | Concluído |
| 07/12 | Revisão final conjunta, ensaio da falha controlada do dbt e preparação do arquivo final de entrega. | Em andamento |
| 08/12 | Envio do código-fonte via SIGAA pelo líder definido pela dupla. | Pendente |
| 09–10/12 | Apresentação, demonstração ao vivo dos três módulos e arguição oral. | Pendente |
