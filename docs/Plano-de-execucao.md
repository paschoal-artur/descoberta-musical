# Plano de execução de descoberta musical

## O que vamos entregar

A pessoa escolhe três artistas e recebe cinco sugestões em uma tela feita em **React**. A pergunta do trabalho é simples: conhecer o gosto dessa pessoa ajuda a indicar artistas que ela vai ouvir pela primeira vez? Vamos comparar o resultado com uma lista dos cinco artistas mais populares.

**Onde estamos em 04/12.** A coleta e os testes do dbt estão implementados. A execução manual do dia 03/12 usa os lotes já disponíveis. A rotina automática prepara um dia por vez, às 06h de Fortaleza, durante a semana de entrega.

## Como a coleta funciona

1. O Airflow consulta o índice público do ListenBrainz, baixa os arquivos novos e confere a integridade dos lotes.
2. O Python seleciona as escutas do dia UTC fechado e grava Parquet. O histórico do experimento fica em uma janela própria.
3. O Airflow executa o dbt. O DuckDB constrói as tabelas e os testes conferem datas, campos obrigatórios, pares únicos e o total diário.
4. A DAG publica a versão aprovada. Uma falha definitiva entra na fila de e-mails da dupla. [Configuração e reenvio de alertas](Hospedagem.md#alertas-por-e-mail)


## Quatro dias de treino, um de validação e um de teste

Vamos usar a **data em que a música foi ouvida**, com dias de 00h a 00h em UTC. O lote registra quando os dados chegaram ao ListenBrainz. Uma escuta antiga pode chegar hoje, por isso também guardamos o lote e sua disponibilidade. Um registro recebido depois do corte fica fora do histórico usado para gerar aquela recomendação. [Como o ListenBrainz organiza as escutas](https://listenbrainz.readthedocs.io/en/latest/users/listenbrainz-dumps.html)

| Etapa | Exemplo com 04/12/2026 como dia de teste | Para que serve |
|---|---|---|
| Treino | 29 e 30/11, 01 e 02/12 | Aprender quais artistas costumam ser ouvidos pelas mesmas pessoas. |
| Validação | 03/12 | Comparar os métodos e escolher as configurações olhando as escutas desse dia. |
| Teste | 04/12 | Com a escolha já fechada, gerar as listas a partir do histórico anterior e conferir o resultado nas escutas do dia 04. |

**Podemos usar hoje para o teste.** Podemos reservar 04/12 agora e apurar o dia inteiro depois que ele terminar e os lotes correspondentes estiverem disponíveis, a partir de 05/12. Para o teste retrospectivo, o modelo escolhido pode ser treinado novamente com os cinco dias anteriores. Os resultados de 04/12 ficam reservados para a avaliação final. Se quatro dias derem poucos ouvintes recorrentes, a dupla decide na validação se amplia apenas o histórico de treino. Um dia de teste mede o desempenho naquele dia.

## Como saber se uma sugestão foi boa

**Três listas para comparar.** A primeira traz os artistas com mais ouvintes. A segunda procura artistas com público em comum com os três escolhidos, usando similaridade de cosseno. A terceira aprende padrões de gosto de vários ouvintes com um método chamado SVD. Uma pessoa conta uma vez por artista na tabela de públicos.

**Exemplo.** Para cada ouvinte com três artistas no histórico e alguma escuta no dia avaliado, usamos seus três mais ouvidos como entrada. Cada método sugere outros cinco nomes. Se pelo menos um deles aparece pela primeira vez no histórico observado desse ouvinte no dia avaliado, contamos um acerto.

A métrica principal é a **porcentagem de ouvintes com pelo menos um acerto**, chamada Hit Rate@5. Vamos apresentar a porcentagem e o número de pessoas avaliadas, usando as mesmas pessoas e o mesmo catálogo para os três métodos. Também vamos registrar quantos artistas diferentes foram indicados e quantas vagas precisaram ser completadas com populares.

## A interface em React

**Escolher.** Usaremos **React, TypeScript e Vite** para criar uma tela que funciona no celular e no projetor. Ao digitar, a pessoa verá nomes do catálogo e poderá selecioná-los pelo teclado. Os três artistas escolhidos ficam visíveis e podem ser trocados. O botão **Descobrir artistas** é habilitado quando houver três nomes diferentes.

**Explorar.** A tela envia os três IDs à FastAPI e mostra cinco sugestões em ordem. Quando os dados permitirem, cada indicação mostra com qual escolha ela tem público em comum e quantas pessoas ouviram ambos. Sugestões baseadas em popularidade recebem essa identificação. A lista terá contraste, texto legível e respostas claras durante o carregamento ou se a API falhar.

**Demonstrar.** Uma pessoa da turma escolhe o trio e troca um artista para ver o que muda. A dupla mostra a mesma chamada em `POST /recomendacoes` e termina com a comparação real contra a lista de populares. O visual funciona com recursos locais, inclusive sem buscar capas ou áudio na internet.

## Quem faz o quê e quando

**Pessoa A** cuida da coleta, das tabelas e da API. **Pessoa B** cuida dos modelos, da avaliação e do React. As duas pessoas definem juntas as informações que a API recebe e devolve e escolhem o líder que fará o envio.

| Data | Pessoa A | Pessoa B | Entrega verificável |
|---|---|---|---|
| 04/12 | Programar a consulta ao índice e medir o tamanho dos primeiros lotes. | Desenhar as duas telas e começar a lista de populares. | Lote identificado e formato da resposta da API combinado. |
| 05/12 | Processar os lotes do período e repetir um deles. | Conferir o perfil de treino aprovado pelo dbt e montar a primeira tela em React. | Tabelas por dia, totais conferidos e teste reservado. |
| 06/12 | Implementar busca de artistas e recomendações pela API. | Comparar os métodos, escolher na validação, salvar o modelo e avaliar no dia de teste. | Resultado registrado e API usando o modelo salvo. |
| 07/12 | Iniciar o projeto em outra máquina e testar a tela. | Conectar React à API e reproduzir uma coleta seguindo as instruções de A. | Demonstração completa com três escolhas e cinco sugestões. |
| 08/12 | Conferir o código e as instruções. | Conferir a versão do modelo e os exemplos. | O líder envia o código pelo SIGAA. |
| 09–10/12 | Mostrar um lote e uma chamada à API. | Conduzir a demonstração musical e explicar um acerto e uma falha. | Ambos preparados para a arguição até 10/12. |

## Ferramentas e suposições

**Ferramentas.** Airflow organiza as etapas. Python e Parquet preparam as escutas. O dbt transforma e testa as tabelas no DuckDB. SciPy e scikit-learn treinam os modelos. MLflow registra as comparações, e joblib salva o modelo que a FastAPI carrega. React, TypeScript e Vite fazem a interface. Git, pytest e Docker Compose permitem versionar, testar e iniciar o projeto.

**Suposições.** Usaremos um notebook com CPU e acesso à internet para a coleta. Se o volume exceder a capacidade da máquina, manteremos o mesmo subconjunto de ouvintes em todos os dias, preservando seus históricos. A primeira entrega recomenda artistas sem exigir conta ou assinatura de streaming. A qualidade das sugestões será medida com os dados disponíveis.

## Atendimento aos requisitos da disciplina

| Requisito | Situação em 04/12 | O que apresentar |
|---|---|---|
| Equipe | Atendido. Professor autorizou a dupla. | Nomes dos integrantes e líder do envio. |
| Pipeline de dados | Executado para treino e validação. O dia de teste está reservado. | Airflow executando a coleta, tabelas prontas, contagens e justificativa dos seis dias. |
| Pipeline de modelos | Planejado. | Comparação dos métodos no MLflow, resultado final e arquivo do modelo escolhido. |
| Serviço por API | Planejado. | FastAPI carregando o modelo salvo e respondendo à mesma requisição usada pelo React. |
| Código e apresentação | Prazos definidos. | Envio pelo SIGAA até 08/12. Demonstração e arguição dos dois integrantes até 10/12. |

O enunciado de Engenharia de Sistemas Inteligentes da UFC define as três entregas técnicas. As ferramentas acima são escolhas da dupla para realizar e demonstrar cada uma.

[Enunciado do trabalho](TrabalhoFinal.pdf) · [Amostra e conferência inicial](../README.md)
