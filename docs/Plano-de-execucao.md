# Plano e resultados do trabalho

**Pergunta do projeto.** Conhecer três artistas de que uma pessoa gosta permite indicar outros cinco que ela escutará? Para comparar as recomendações com uma alternativa simples, o estudo usa cinco artistas populares como referência. A unidade de avaliação é o ouvinte.

## O recorte dos dados

Os lotes públicos incrementais do ListenBrainz contêm eventos de escuta com horário, ID de ouvinte e nome do artista. Isso permite aprender afinidades e depois verificar se uma recomendação coincidiu com uma escuta futura. Os 12 arquivos do histórico somaram 7.384.346 escutas dentro da janela até o fim de 03/12. Seus endereços e hashes estão versionados para a dupla reproduzir o recorte. [Lista dos arquivos](../config/lotes-validacao.json) · [Fonte pública](https://data.metabrainz.org/pub/musicbrainz/listenbrainz/incremental/)

| Etapa | Dias UTC, em 2026 | Decisão |
|---|---|---|
| Treino | 29/11 a 02/12 | Aceitar apenas eventos ouvidos e disponíveis para download antes de 03/12 às 00h UTC. Assim, uma escuta antiga publicada com atraso fica fora do treino. |
| Validação | 03/12 | Comparar os três métodos na mesma população. Selecionar o maior Hit Rate@5. Em empate, a ordem predefinida é popularidade, cosseno e SVD. |
| Teste final | 04/12 | Manter o mesmo catálogo, perfis, regra de pontuação e binário selecionado. Avaliar uma vez que os dados do dia estejam completos. |

**Preparação.** O Python confere a integridade dos arquivos e a cobertura temporal dos lotes e gera o Parquet. O dbt normaliza espaços, caixa e Unicode dos nomes e cria o perfil de cada ouvinte. O ID do ouvinte aparece só na preparação e na avaliação. O binário servido contém nomes, públicos e relações agregadas entre artistas.

**Catálogo.** O treino possui 38.654 ouvintes no levantamento inicial. Selecionamos até 2.000 artistas por número de ouvintes distintos, exigindo pelo menos cinco ouvintes por artista. Isso permite calcular e servir as relações entre todos os pares em CPU e limita o efeito de nomes raros. Artistas com o mesmo nome podem ser agrupados e variações de grafia ainda podem dividir um artista.

**Quem entra na avaliação.** Cada pessoa precisa ter três artistas no catálogo durante o treino, pelo menos cinco artistas disponíveis para recomendar e alguma escuta no dia avaliado. Os três artistas mais ouvidos formam a entrada. Em empate usamos a ordem alfabética. Excluímos das sugestões todos os artistas observados no histórico daquela pessoa. Quem escuta apenas conhecidos ou artistas fora do catálogo continua no denominador e conta como erro. Na interface, a pessoa informa somente três nomes, então a API consegue excluir os três informados.

## Métodos e interpretação

- **Popularidade** recomenda os artistas disponíveis com maior número de ouvintes distintos no treino.
- **Cosseno** mede a interseção entre os públicos de dois artistas, dividida pela raiz do produto dos tamanhos dos públicos. Soma a afinidade de cada candidato com as três escolhas. Se faltarem candidatos com afinidade positiva, completa a lista pela popularidade.
- **SVD** aprende 32 dimensões a partir da matriz esparsa de presença ouvinte × artista, com semente 42. A proximidade entre os vetores de artistas determina as sugestões.

No dia 03/12, o cosseno acertou para **2.761 de 16.377 pessoas (16,86%)**. A popularidade acertou para **1.346 (8,22%)** e o SVD para **1.824 (11,14%)**. O SVD indicou mais nomes distintos, 1.973, mas teve menos acertos que o cosseno. O critério principal predefinido selecionou o cosseno. A etapa de modelagem treina o campeão com o mesmo histórico, serializa o modelo e registra o SHA-256. A API confere esse identificador na inicialização. [Métricas](../resultados/validacao.json) · [Seleção congelada](../modelos/selecao.json)

**O alcance da conclusão.** “Novo” significa ausente nos quatro dias de histórico. Uma escuta futura é um sinal observável de interesse. Ela pode ocorrer mesmo sem recomendação. A janela curta e a população do ListenBrainz limitam o que se pode afirmar sobre outros públicos e semanas. O teste de 04/12 dá à dupla uma segunda medição, separada da escolha do método.

## Ferramentas e requisitos da disciplina

| Entrega do enunciado | Implementação | Como demonstrar |
|---|---|---|
| Extração, limpeza, tratamento, carga e justificativa do recorte | Airflow agenda. Python verifica os arquivos, Parquet conserva as escutas, dbt transforma e testa as tabelas no DuckDB. | Mostrar os lotes fixos, o SQL de corte e os nove testes. Em cópia isolada, provocar falha e conferir o bloqueio da publicação. |
| Experimentos, treino do campeão e geração do binário | SciPy e scikit-learn implementam os candidatos. O MLflow registra parâmetros, métricas e o artefato joblib. | Abrir as três execuções de validação e a publicação do campeão. Relacionar o hash ao arquivo distribuído. |
| Serviço via API e demonstração | FastAPI lê o binário. React, TypeScript e Vite fornecem a interface. | Escolher três artistas na tela, verificar cinco respostas e repetir a requisição no Swagger. |
| Composição, envio e arguição | A dupla foi autorizada pelo professor. Cada integrante deve explicar as decisões e demonstrar o sistema. | Um integrante escolhido pela dupla envia o código no SIGAA até 08/12. Ambos respondem às perguntas até 10/12. |

[Especificação original](TrabalhoFinal.pdf)

## Divisão do trabalho e cronograma

A implementação está concentrada nesta entrega. **Artur** acompanha as decisões e trabalha com o Codex nas correções. **O colega** instala o projeto na máquina que hospedará o Airflow, executa o roteiro de ponta a ponta e registra resultados ou falhas para validação conjunta. **Os dois** ensaiam os três módulos e definem quem fará o envio.

| Data | Trabalho | Evidência esperada |
|---|---|---|
| 04/12 | Implementar e conferir a validação, o modelo congelado, a API e a interface. Colega pode iniciar a instalação. | Resultado de 03/12 e demonstração navegável. |
| 05/12 | Conferir a execução automática das 06h e o teste de 04/12. | Métricas de teste e mesmo SHA-256 da seleção. |
| 06/12 | Colega reproduz a coleta, testa teclado e celular, confere métricas e ensaia uma falha do dbt. | Roteiro preenchido com resultados e registros. |
| 07/12 | Dupla corrige e repete os itens divergentes. | Instalação validada no host da apresentação. |
| 08/12 | Conferir a versão final e enviar o código via SIGAA. | Comprovante guardado pelo líder escolhido. |
| 09–10/12 | Ensaiar e apresentar os três módulos. | Ambos explicam o corte temporal, a métrica e a resposta do serviço. |

**Condições operacionais.** O host precisa ficar ligado, ter internet para baixar os lotes e espaço para dados, bancos e imagens. A validação inicial transfere cerca de 4,27 GB de lotes. O recomendador funciona com o binário incluído, sem conta em serviço de streaming. O canal de e-mail fica para configuração posterior pela dupla.
