# Auditoria Profunda — Descoberta Musical (Lado B) vs. Especificação CK0444

Auditoria completa de conformidade, código, arquitetura, metodologia de ML, empacotamento e prontidão para arguição frente à especificação [TrabalhoFinal.pdf](TrabalhoFinal.pdf) (UFC · CK0444 · Prof. Lincoln S. Rocha · 2026-2), realizada em **05/12/2026** (3 dias antes da entrega do código via SIGAA em **08/12/2026** e 5 dias antes da arguição em **10/12/2026**).

---

## 1. Resumo Executivo

A engenharia de software do projeto está **acima da média** para um trabalho acadêmico: há separação clara dos três módulos, orquestração real com Airflow, testes de qualidade em dbt/DuckDB com publicação atômica, rastreamento no MLflow, verificação de SHA-256 do binário na API FastAPI, zero vazamento de `user_id` no artefato `.joblib` e interface React bem acabada.

Entretanto, a auditoria identificou **3 bloqueadores críticos**, **4 problemas de alta prioridade** e **6 pontos médios/baixos** que podem custar pontos relevantes tanto na correção do código quanto na arguição oral:

| Requisito de [TrabalhoFinal.pdf](TrabalhoFinal.pdf) | Status | Diagnóstico curto |
|---|---|---|
| **Grupo (3–5 pessoas) e etapas (SIGAA 08/12 + Arguição 10/12)** | **Parcial / Risco** | Exceção para dupla citada, mas sem nome/matrícula do colega, sem líder definido para envio no SIGAA e 100% dos commits de 1 autor. |
| **Módulo 1 — Pipeline de Dados (extração, limpeza, carga)** | **Atendido com ressalvas** | Excelente arquitetura Airflow+DuckDB+dbt, mas há **furo silencioso no corte temporal** (dia `02/12` foi quase todo descartado) e falta deduplicação. |
| **Módulo 1 — Análise Exploratória (EDA) e racional de recorte** | **Crítico (Ausente)** | A especificação exige dados para *análise exploratória* e justificativa completa do recorte; os arquivos exploratórios foram removidos no commit `a9b5e19`. |
| **Módulo 2 — Experimentos com candidatos, treino e binário** | **Parcial / Risco** | 3 candidatos, treino do campeão e `.joblib` com SHA-256 existem, mas falta avaliação do **teste de 04/12**, não há tuning/ablação, só 1 métrica de ranking (`Hit Rate@5`) e há risco de falha de reprodução cross-CPU no SVD. |
| **Módulo 3 — Serviço via API + Demonstração** | **Atendido com ressalvas** | API + React + Docker funcionam bem, mas `teste.json` é ignorado no build Docker, `/docs` não tem exemplos válidos e rejeita nomes capitalizados (`"Radiohead"` → 422). |

---

## 2. Achados Críticos (Resolver antes de 08/12)

### C1. Furo silencioso na janela temporal de treino: o dia `02/12` foi descartado, mas a documentação afirma "4 dias (29/11 a 02/12)"
* **Evidências:** [lotes-validacao.json](../config/lotes-validacao.json#L51-L61), [escutas_treino.sql](../dbt/models/escutas_treino.sql#L7-L10), [verificacao-diaria.json](../resultados/verificacao-diaria.json#L25-L26), [README.md](../README.md#L41), [Plano-de-execucao.md](Plano-de-execucao.md#L11) e histórico `git show d15787d7:resultados/recorrencia-2026-12-03.json`.
* **O que está acontecendo:**
  1. No ListenBrainz, o lote incremental de um dia `D` é gerado à meia-noite de `D+1` e publicado no servidor 1h–2h depois. Em [lotes-validacao.json](../config/lotes-validacao.json#L51-L55), o lote `2826` (`20261203-000002`, que contém as escutas de **02/12/2026**) tem `publicado_utc = "2026-12-03T02:18:28+00:00"`.
  2. Em [escutas_treino.sql](../dbt/models/escutas_treino.sql#L9), o filtro exige `and publicado_utc < timestamp '2026-12-03 00:00:00'`.
  3. Com isso, **todo o lote `2826` é excluído do treino**. O próprio [verificacao-diaria.json](../resultados/verificacao-diaria.json#L26) confirma: ao remover esse filtro, entraram **1.709.823 linhas** (27,2% das 6.289.767 escutas de 29/11–02/12), que correspondem quase integralmente ao dia `02/12` (1.447.148 escutas segundo `recorrencia-2026-12-03.json`) mais envios tardios.
* **Impacto metodológico e na arguição:**
  * [README.md](../README.md#L41) e [Plano-de-execucao.md](Plano-de-execucao.md#L29) afirmam *"O treino abrange 29/11 a 02/12"* e *"quatro dias de histórico"*, mas na prática o modelo só enxergou **3 dias efetivos (`29/11` a `01/12`)**.
  * Cria-se uma **lacuna cega de 24h (`02/12`)** entre o fim real do treino e a validação (`03/12`): um artista ouvido em `02/12` e repetido em `03/12` é tratado como **"descoberta nova"** na validação!
* **Correção recomendada:** Decidir conscientemente entre:
  * **(Opção A — Mais limpa para o modelo):** Ajustar o corte de publicação para `2026-12-03 03:00:00` (ou `09:00:00`, alinhado à DAG) mantendo `ouvido_utc < 2026-12-03 00:00:00` — ou usar `recebido_utc` (`created`) para filtrar escutas submetidas antes da meia-noite — re-treinar e atualizar o binário; **OU**
  * **(Opção B — Sem retreinar):** Documentar explicitamente e com transparência na EDA e em [Plano-de-execucao.md](Plano-de-execucao.md) que o corte estrito de disponibilidade às `00:00 UTC` de `03/12` exclui o lote `2826` (publicado às `02:18 UTC`), deixando **3 dias úteis (`29/11–01/12`)** no treino e explicando o impacto da janela cega de `02/12`.

---

### C2. Ausência completa de Análise Exploratória de Dados (EDA) e de evidências quantitativas do recorte
* **Requisito do PDF:** *"Módulo de Pipeline de Dados: responsável pela extração, limpeza, tratamento e carga dos dados a serem usados para **análise exploratória** e construção do modelo de aprendizado (...). **Todo o racional utilizado para recortar (selecionar) os dados deve ser documentado e explicado durante a arguição**."* ([TrabalhoFinal.pdf](TrabalhoFinal.pdf), p. 1).
* **Evidências:** No commit `a9b5e19`, os únicos artefatos exploratórios existentes (`dados/amostras/amostra-2826.jsonl`, `src/dados/conferir_amostra.py` e `resultados/recorrencia-2026-12-03.json`) foram **deletados** e não substituídos por nada.
* **Lacunas que serão cobradas na arguição:**
  * Nenhum notebook, script ou relatório de EDA no repositório.
  * **Funil de filtragem sem explicação quantitativa:** os dados antigos mostravam `41.621` ouvintes totais → `38.654` antes do corte → `23.149` retornaram em 03/12 → `21.566` tinham ≥3 artistas, mas [validacao.json](../resultados/validacao.json#L8) avalia **16.377** ouvintes. Por que **5.189 ouvintes** saíram do denominador?
  * **Justificativa empírica ausente para hiperparâmetros de recorte:** por que `CATALOGO = 2000` (que percentual das escutas e dos pares ouvinte–artista esses 2.000 artistas cobrem?), por que `HAVING count(*) >= 5`, quantos registros tiveram `artist_name` nulo/vazio ou `user_id` nulo, e qual o efeito de **contas bot / power-users** (que `conferir_amostra.py` chegou a inspecionar e depois sumiu)? Como a matriz `presenca` é binária, uma conta automatizada ouvindo 1.500 artistas injeta +1 em ~1,12 milhão de pares em `comum`.
  * **Colunas extraídas e abandonadas:** [coleta.py](../src/dados/coleta.py#L98-L99) extrai `recebido_utc`, `artist_credit_id` e `recording_msid` para o Parquet, mas nenhum passo seguinte usa essas colunas (nem explica por que `artist_credit_id` foi descartado em favor de string normalizada de `artist_name`, dado que [Plano-de-execucao.md](Plano-de-execucao.md#L17) admite homônimos e variações de grafia!).
* **Correção recomendada:** Adicionar um script/notebook reprodutível de EDA (ex.: `src/dados/eda.py` ou `notebooks/eda.ipynb`) e um relatório versionado em `docs/Analise-exploratoria.md` (com tabelas/estatísticas reais extraídas do DuckDB aprovado: volume por dia, nulos, distribuição cauda longa dos artistas, cobertura do Top-2000, funil completo de ouvintes, contas extremas/outliers e análise `artist_name` vs `artist_credit_id`).

---

### C3. Teste final de 04/12 ainda ausente + bug de empacotamento que esconde `teste.json` em instalações limpas via Docker
* **Evidências:** [Plano-de-execucao.md](Plano-de-execucao.md#L49), [.dockerignore](../.dockerignore#L27-L28), [Dockerfile](../Dockerfile#L14) e [app.py](../src/servico/app.py#L64-L75).
* **O que está acontecendo:**
  1. Hoje é **05/12 às 18h17** e `resultados/teste.json` ainda não foi gerado/versionado no repositório (apenas `validacao.json` e `verificacao-diaria.json` existem em `resultados/`).
  2. **Mesmo quando `resultados/teste.json` for gerado e commitado**, ele **não aparecerá** quando o professor extrair o ZIP do SIGAA e subir o Docker:
     * [.dockerignore](../.dockerignore#L27-L28) só inclui `!resultados/validacao.json` (ignora `resultados/teste.json`).
     * [Dockerfile](../Dockerfile#L14) só faz `COPY resultados/validacao.json resultados-base/validacao.json`.
     * [app.py](../src/servico/app.py#L70-L74) lê `teste.json` apenas do volume `resultados/` (que nasce vazio no `docker compose up`), **sem fallback** para `resultados-base/teste.json`!
* **Correção recomendada:** Executar o teste de `04/12`, commitar `resultados/teste.json` (verificando que `sha256` coincide com [selecao.json](../modelos/selecao.json)), liberar `!resultados/teste.json` no `.dockerignore`, copiá-lo para `resultados-base/` no `Dockerfile` e adicionar o mesmo fallback de `validacao.json` em [app.py](../src/servico/app.py#L70-L74).

---

## 3. Achados de Alta Prioridade

### A1. Risco de quebra na reprodução em outra máquina por igualdade exata de floats do `TruncatedSVD`
* **Evidência:** [pipeline.py](../src/modelos/pipeline.py#L93-L96) e [pipeline.py](../src/modelos/pipeline.py#L208-L214).
* **Problema:** Ao reproduzir a validação quando `selecao.json` já existe (o cenário exato do colega e do professor!), a linha 213 exige igualdade exata de dicionário/float:
  ```python
  if (campeao != anterior["metodo"] or sha256(MODELOS / anterior["arquivo"]) != anterior["sha256"]
          or json.loads(referencia.read_text()) != relatorio):
      raise ValueError("A reprodução divergiu do experimento congelado...")
  ```
  O método `svd` usa `TruncatedSVD` sobre BLAS (`OpenBLAS`). Entre CPUs distintas (Intel/AMD/ARM ou instruções AVX2 vs AVX-512), a não-associatividade de ponto flutuante em `float32` pode alterar um empate limítrofe em 1 de 16.377 ouvintes (ex.: `1824` → `1823` acertos), **fazendo a DAG inteira falhar na demonstração ou na máquina do colega**, mesmo com `cosseno` idêntico e campeão inalterado.
* **Correção recomendada:** Verificar igualdade exata para métodos determinísticos inteiros (`popularidade`, `cosseno`) e campeão/SHA-256, mas aceitar pequena tolerância numérica para `svd` (ex.: `abs(diff_hit_rate) <= 1e-3`) registrando aviso no log em vez de derrubar a DAG.

### A2. Rigor experimental limitado nos candidatos, métrica única e desalinhamento na explicação
* **Evidências:** [pipeline.py](../src/modelos/pipeline.py#L86-L97), [pipeline.py](../src/modelos/pipeline.py#L121-L140), [recomendador.py](../src/modelos/recomendador.py#L21-L43).
* **Problemas encontrados:**
  1. **Sem exploração de hiperparâmetros / ablação:** `svd` foi testado apenas com `DIMENSOES = 32` e matriz binária (`presenca`), sem testar `k ∈ {32, 64, 128, 256}` ou ponderação `log1p(total_escutas)` / TF-IDF. Em 2.000 artistas, `k=32` subajusta fortemente gêneros de nicho — é provável que o professor pergunte *"SVD perdeu porque o método é pior ou porque vocês congelaram k=32 sem ajuste?"*.
  2. **Métrica única de qualidade (`Hit Rate@5`):** não mede ordem (`MRR@5`, `NDCG@5`), nem `Recall@5`, nem novidade/viés de popularidade média das recomendações.
  3. **Explicação pode contradizer o ranking ([recomendador.py](../src/modelos/recomendador.py#L34-L36)):** o ranking soma **similaridade de cosseno**, mas `explicar()` escolhe `artista_em_comum` via `argmax(comum)` (contagem bruta de ouvintes). Se o trio misturar 1 artista muito popular e 2 de nicho, uma indicação puxada pelos artistas de nicho pode ser atribuída ao artista mainstream só porque este tem mais ouvintes em termos absolutos. Usar `argmax(similaridade)` alinha explicação e score.
  4. **Viés alfabético nas sementes offline ([pipeline.py](../src/modelos/pipeline.py#L121)):** em caso de empate de escutas (muito comum em janela de 3–4 dias), o desempate é alfabético (`ordem_nome`), favorecendo artistas que começam com `0`/`A` como sementes de entrada na avaliação.

### A3. Condição de corrida no SQLite do MLflow entre os contêineres `airflow` e `mlflow`
* **Evidências:** [compose.yaml](../compose.yaml#L50-L64) e [pipeline.py](../src/modelos/pipeline.py#L177).
* **Problema:** O contêiner `mlflow` abre `sqlite:////app/modelos/mlflow/experimentos.db` para servir a UI e rodar migrações Alembic, enquanto a tarefa `avaliar_modelo` no contêiner `airflow` grava **diretamente no mesmo arquivo SQLite** (`mlflow.set_tracking_uri("sqlite:///...")`) sem passar pelo servidor HTTP do MLflow. O `flock` em `trava(MODELOS)` não sincroniza o processo do `mlflow server`, podendo gerar `OperationalError: database is locked` durante a escrita ou inicialização simultânea.
* **Correção recomendada:** Configurar `MLFLOW_TRACKING_URI=http://mlflow:5055` no serviço `airflow` (com fallback local para SQLite fora do Docker) e iniciar o `mlflow server` com `--serve-artifacts` / `--artifacts-destination /app/modelos/mlflow/artefatos`.

### A4. Identificação acadêmica incompleta e risco na arguição individual
* **Evidências:** [TrabalhoFinal.pdf](TrabalhoFinal.pdf) (p. 1), [Plano-de-execucao.md](Plano-de-execucao.md#L38-L44), [Roteiro-de-validacao.md](Roteiro-de-validacao.md#L3) e `git log`.
* **Problemas:**
  * Nenhum arquivo lista os **nomes completos, matrículas** e quem é o **líder do grupo** (responsável pelo envio no SIGAA). O segundo integrante aparece apenas como *"o colega"*.
  * Todos os 6 commits do histórico Git são de um único autor (`Artur Paschoal`), e a documentação afirma literalmente que *"A implementação está concentrada nesta entrega. Artur acompanha as decisões e trabalha com o Codex nas correções. O colega instala o projeto..."*. Como o enunciado alerta que *"a nota de cada membro do grupo poderá, eventualmente, ser diferente dos demais membros (para mais ou para menos)"*, expor assimetria extrema na própria documentação de entrega é um risco desnecessário.
  * Remova notas internas operacionais de coordenação (`"trabalha com o Codex"`, `"endereço-do-colega"`, `"adiou a configuração de SMTP"`) dos documentos finais voltados à avaliação, mantendo-os objetivos e acadêmicos.

---

## 4. Achados Médios e Baixos

### M1. Contrato HTTP/Swagger pouco amigável para demonstração em `/docs` e sensibilidade a maiúsculas
* **Evidência:** [app.py](../src/servico/app.py#L18-L63).
* **Detalhes:**
  * `POST /recomendacoes` valida `artista not in app.state.por_id` usando o ID exato em minúsculas NFC. Se durante a arguição alguém testar no Swagger `{"artistas": ["Radiohead", "Linkin Park", "Björk"]}` (capitalizado), recebe **HTTP 422**. Normalizar `unicodedata.normalize("NFC", a.strip()).lower()` (ou documentar e dar exemplo explícito) evita tropeços ao vivo.
  * Falta `response_model`, `summary`/`description` e `json_schema_extra={"examples": [...]}` no modelo `Escolhas`: atualmente o Swagger mostra `{"artistas": ["string"]}`, que falha imediatamente ao clicar em *Execute*.

### M2. `pipeline.py` contorna o contrato do dbt ao reler Parquets brutos
* **Evidência:** [pipeline.py](../src/modelos/pipeline.py#L64-L72) e [pipeline.py](../src/modelos/pipeline.py#L103-L105).
* **Detalhes:** Em `ler_treino()`, o pipeline volta aos Parquets brutos e **duplica** o filtro `ouvido_utc >= ... and ouvido_utc < ... and publicado_utc < ...` só para recuperar a grafia original do artista (perdida porque [escutas_treino.sql](../dbt/models/escutas_treino.sql#L3) aplicou `lower()` sem guardar `artista_exibicao`). Da mesma forma, `montar_avaliacao()` lê os Parquets diários diretamente em vez de uma tabela validada pelo dbt.

### M3. Callback `on_success_callback` gera falhas contínuas no log quando SMTP não está configurado
* **Evidência:** [coleta_listenbrainz.py](../dags/coleta_listenbrainz.py#L20-L35) e [alertas.py](../src/dados/alertas.py#L112-L128).
* **Detalhes:** Como o SMTP não foi configurado ([Hospedagem.md](Hospedagem.md#L57)), qualquer falha (inclusive na demonstração controlada do dbt!) deixa um arquivo pendente em `.airflow/alertas-email/`. A partir daí, `reenviar_pendencias` no `on_success_callback` lança `RuntimeError` → `CalledProcessError` em **todas as execuções futuras bem-sucedidas**.

### M4. Lacunas nos testes do dbt e ausência de deduplicação de escutas
* **Evidências:** [schema.yml](../dbt/models/schema.yml#L1-L22), [resumo_confere_com_lotes.sql](../dbt/tests/resumo_confere_com_lotes.sql#L1-L7) e [escutas_treino.sql](../dbt/models/escutas_treino.sql#L1-L10).
* **Detalhes:**
  * Em `resumo_confere_com_lotes.sql`, se um dia tiver `0` escutas (`escutas_no_manifesto = 0`), `primeira_escuta` e `ultima_escuta` ficam `NULL`, e `NULL <> dia` avalia para `UNKNOWN` em SQL, fazendo o teste passar silenciosamente. Falta `escutas <= 0 or primeira_escuta is null or ultima_escuta is null`.
  * `schema.yml` não declara `not_null` para `escutas_treino.artista` nem testes de coluna para `resumo_diario`.
  * Lotes incrementais com intervalos sobrepostos (permitidos por `conferir_cobertura` em [coleta.py](../src/dados/coleta.py#L118-L120)) não são deduplicados em `escutas_treino.sql`, podendo inflar `total_escutas` e alterar a seleção do top-3 de sementes.

### M5. Limite de tamanho do ZIP no SIGAA (~10–11 MB) e expiração dos dumps incrementais do ListenBrainz
* **Evidências:** `git ls-files` soma **11 MB** no disco; [campeao-e5de828f9203.joblib](../modelos/campeao-e5de828f9203.joblib) sozinho tem **9,5 MB** (9.863.610 bytes, já comprimido com zlib).
* **Riscos:**
  1. Se a tarefa no SIGAA tiver limite de **10 MB**, o ZIP do repositório pode ser recusado. O binário armazena **duas matrizes densas simétricas 2000×2000** (`comum` 16 MB + `similaridade` 16 MB = 32 MB descomprimidos), sendo que `similaridade` no método `cosseno` é calculável em milissegundos no startup a partir de `comum` — remover a redundância ou usar triângulo superior reduziria o arquivo para ~4–5 MB.
  2. O ListenBrainz remove dumps incrementais antigos de `data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/` periodicamente (retenção curta, normalmente de semanas). Até 10/12 os lotes tendem a continuar no ar, mas vale guardar uma cópia local de contingência dos `.tar` e documentar essa limitação.

### B1. Pequenos ajustes de Frontend e Cobertura de Testes
* **Frontend ([main.tsx](../frontend/src/main.tsx#L144-L173), [main.tsx](../frontend/src/main.tsx#L477)):**
  * Linha 477: `metodos[metodo].toLowerCase()` quebraria se `metodo` vier fora do mapa (usar `(metodos[metodo] ?? metodo).toLowerCase()`).
  * Aba **Experimento**: não destaca visualmente o campeão na tabela, omite `cobertura_catalogo`, e no bloco do teste de 04/12 não exibe `acertos`, `artistas_recomendados` nem o hash/versão do modelo congelado (que é um dos pontos-chave do roteiro de validação!).
* **Testes automatizados (`tests/`):** há 8 testes unitários no total (cobrindo caminhos felizes e alguns casos críticos), mas faltam testes para `lotes.py` (validação de SHA-256 / rejeição de hash inválido), `conferir_cobertura()` (lacuna entre lotes), `transformar.py` (bloqueio de publicação quando o dbt falha), `explicar()` / `busca_normalizada()` e o branch de reprodução de `selecao.json`.

---

## 5. Evidências das Verificações Executadas

| Verificação | Comando executado | Resultado observado |
|---|---|---|
| Integridade do binário | `sha256sum modelos/campeao-e5de828f9203.joblib` | `e5de828f920339bc04e147469ab1929b5f2a9cabdd5535e681f6d02734043149` — **bate 100%** com [selecao.json](../modelos/selecao.json#L3). |
| Privacidade do binário | Inspeção do stream zlib descomprimido (32.066.610 bytes) | Contém `ids`, `nomes`, `publico`, `comum`, `similaridade`, `metodo=cosseno`, `corte_utc=2026-12-03`; **ausência confirmada** de `user_id` e `ouvinte`. |
| Sintaxe Python | `python3 -m py_compile dags/coleta_listenbrainz.py src/dados/*.py src/modelos/*.py src/servico/*.py tests/*.py` | `PY_COMPILE OK` (exit 0). |
| Testes executáveis no host | `python3 -m unittest tests/test_alertas.py -v` | `Ran 1 test in 0.030s — OK`. |
| Demais testes / build | Verificação do ambiente host | Host possui Python `3.14.4` (sem `python3.12`, `duckdb`, `joblib`, `fastapi`, `mlflow`, `sklearn` nem imagens Docker construídas ainda), portanto `test_coleta`, `test_modelagem`, `test_servico` e `docker compose` **não foram executados neste host**. |
| Permissões e tamanho | `ls -la bin/airflow-local` e `git ls-files -z \| du` | `bin/airflow-local` é `-rwxr-xr-x`; total versionado = **11 MB** (`campeao-*.joblib` = 9,5 MB). |

---

## 6. Perguntas Prováveis na Arguição Oral (Preparem-se para responder)

1. **Sobre o recorte (Módulo 1):** *"Se vocês filtraram `publicado_utc < 2026-12-03 00:00:00` e o lote `2826` (do dia 02/12) foi publicado às `02:18 UTC`, o modelo de vocês treinou mesmo com 4 dias ou só com 3 dias? O que acontece com quem descobriu um artista no dia 02/12?"*
2. **Sobre EDA e filtros (Módulo 1):** *"Por que exatamente 2.000 artistas e mínimo de 5 ouvintes? Que fração das escutas esses 2.000 representam? Como vocês lidaram com contas robôs/rádios e homônimos de artistas sem usar `artist_credit_id`?"*
3. **Sobre modelagem (Módulo 2):** *"Por que o SVD teve 11,14% contra 16,86% do cosseno? Vocês testaram outros números de componentes além de 32 ou pesos por frequência/TF-IDF? Por que escolheram apenas Hit Rate@5 e não NDCG@5 ou MRR@5?"*
4. **Sobre train/serve skew (Módulos 2 e 3):** *"Na avaliação offline vocês excluem todos os artistas conhecidos do usuário e usam o top-3 do histórico; na API vocês só excluem os 3 escolhidos. Quanto essa diferença altera o comportamento real?"*
5. **Sobre engenharia e arquitetura (Módulos 1–3):** *"Por que existem três ambientes virtuais separados (`.venv`, `.venv-dbt`, `.venv-modelos`) e duas versões do DuckDB (`2.0.0` vs `1.4.4`)? O que acontece se um teste do dbt falhar durante a madrugada?"*

---

## 7. Plano de Ação Recomendado (05/12 → 08/12)

Ordem sugerida de execução para fechar 100% dos requisitos antes do envio no SIGAA:

1. **Decidir e alinhar o corte de `02/12` (C1)** — corrigir a janela/regra (ou documentar honestamente os 3 dias efetivos) para eliminar contradição entre SQL e documentação.
2. **Criar a Análise Exploratória de Dados (C2)** — script/notebook reprodutível + `docs/Analise-exploratoria.md` cobrindo volume diário, nulos, distribuição de artistas, cobertura do Top-2000, outliers/bots e funil completo até os 16.377 ouvintes.
3. **Executar e empacotar o teste de `04/12` (C3)** — rodar a fase `testar`, commitar `resultados/teste.json`, atualizar `.dockerignore`, `Dockerfile` e `src/servico/app.py` (fallback `resultados-base/teste.json`) e enriquecer a aba **Experimento** no React.
4. **Blindar a reprodutibilidade e a API (A1, A2, A3, M1, M3)** — tolerância numérica no SVD na revalidação, adicionar `MRR@5`/`NDCG@5` (e breve ablação de `k` no SVD ou justificativa), corrigir `explicar()` para usar `similaridade`, melhorar Swagger `/docs` (exemplos + normalização de entrada), evitar erro contínuo do callback de alertas sem SMTP e revisar concorrência do MLflow.
5. **Regularizar entrega acadêmica (A4, M5)** — incluir nomes, matrículas e líder do grupo no `README.md`, limpar notas internas ("o colega", "Codex"), validar build completo (`docker compose up -d --build` + suíte `unittest` completa dentro do contêiner) e conferir o tamanho do `.zip` no limite do SIGAA.
