# Roteiro de validação da dupla

O colega hospeda a aplicação e testa esta versão de ponta a ponta. Artur acompanha as decisões e reproduz eventuais falhas com o Codex. Ao reportar um problema, registrem a etapa, a entrada usada, o resultado esperado e o observado. Para o Airflow, incluam o identificador da execução e a tarefa.

## Aceite na máquina do colega

| Verificação | Ação | Resultado esperado |
|---|---|---|
| Instalação limpa | Extrair o ZIP ou clonar o repositório pessoal. Na pasta de `compose.yaml`, executar `docker compose up -d --build` e depois `docker compose ps`. | Serviços `airflow`, `servico` e `mlflow` em execução. Interface e API abrem com o modelo incluído. |
| Busca e seleção | Abrir a interface, buscar `bjork`, usar ↓ e Enter para selecionar Björk e adicionar Radiohead e Linkin Park. | Busca aceita acentos e teclado. Botão habilita com três escolhas diferentes. |
| Recomendações | Clicar em **Descobrir artistas** com esse trio. Remover um artista e selecionar outro. Repetir em tela de celular. | O primeiro trio retorna Nirvana, System of a Down, Green Day, Muse e Red Hot Chili Peppers. Cada indicação traz uma explicação. A troca limpa a lista anterior. |
| API | Abrir o Swagger em `/docs`. Em `POST /recomendacoes`, enviar o JSON abaixo. Repetir com um ID duplicado. | HTTP 200 e cinco IDs distintos na primeira chamada. HTTP 422 na segunda. Em `GET /saude`, o modelo tem versão `e5de828f9203` e 2.000 artistas. |
| Coleta e dbt | Conferir a execução automática ou disparar a validação seguindo o guia de hospedagem. Abrir as cinco tarefas. | Todas concluem em `success`. A etapa de dbt aprova nove testes. |
| Repetição da validação | Reprocessar a validação na mesma instalação. Abrir a página **Experimento** e o MLflow. | O cosseno volta a acertar para 2.761 de 16.377 ouvintes. Permanecem três rodadas de validação e uma publicação do campeão para o mesmo resultado. |
| Falha controlada | Seguir a demonstração em uma cópia independente antes da aula. | O teste do dbt falha, a DAG falha e o banco anterior continua aprovado. |
| Teste final | Depois da execução de 05/12 às 06h e da publicação dos lotes, abrir **Experimento** e `GET /experimento`. | A seção de 04/12 informa o número real de ouvintes e o Hit Rate@5. O hash de `teste.json` coincide com o de `modelos/selecao.json`. |
| Persistência | Parar os serviços com `docker compose stop`, iniciar com `docker compose start` e abrir o Airflow e o MLflow. | Os resultados, a senha local e o histórico de execuções permanecem nos volumes. |

```json
{"artistas": ["radiohead", "linkin park", "björk"]}
```

Para executar a suíte automatizada dentro do contêiner da coleta:

```sh
docker compose exec airflow .venv-modelos/bin/python -m unittest discover -s tests -v
```

O teste automatizado do protocolo usa escutas inventadas em uma pasta temporária para exercitar também a fase final. O resultado mostrado ao público vem exclusivamente dos lotes reais publicados.

## Demonstração para o professor

1. **Pergunta e fonte.** Abrir a interface, propor o problema e mostrar por que eventos de escuta permitem avaliar uma recomendação.
2. **Dados.** Abrir uma execução no Airflow e a tabela de perfis. Explicar por que o lote também precisava estar disponível antes do corte e mostrar o teste do dbt que faz valer essa regra.
3. **Experimento.** Comparar os três candidatos no MLflow. Explicar o denominador de 16.377 ouvintes e por que a popularidade dá uma referência. Abrir a execução de publicação e identificar o binário.
4. **Serviço.** Pedir três artistas à turma. Mostrar as cinco sugestões, uma explicação por público em comum e a mesma resposta pela API.
5. **Limitações.** Explicar o sentido de “novo no histórico observado”, o limite de quatro dias e a diferença entre métrica de validação e teste final. Alternar quem apresenta cada módulo durante o ensaio.

[Hospedagem e comandos](Hospedagem.md) · [Demonstração de falha](Demonstrar-falha.md) · [Plano e prazos](Plano-de-execucao.md)
