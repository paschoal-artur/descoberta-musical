# Hospedar na máquina do colega

O Airflow, o MLflow, a API e o React rodam na própria máquina. Basta uma instalação local de Docker com Compose. A conta do GitHub dá acesso ao código privado. A aplicação e o agendador têm funcionamento local.

## Primeira instalação

Extraia o ZIP de entrega ou, com acesso ao repositório pessoal da dupla, clone o projeto. Abra um terminal na pasta que contém `compose.yaml`.

```sh
docker compose version
docker compose up -d --build
docker compose ps
```

A instalação constrói as imagens, abre a interface e inicia a agenda. A primeira reprodução da validação transfere cerca de 4,27 GB de lotes e também ocupa espaço com as imagens, os Parquets e os bancos. Como margem para a semana e para o build, recomendamos reservar 20 GB livres. Mantenha a máquina ligada e acordada. Os dados e as execuções ficam em volumes do Docker.

| Serviço | Endereço no host | O que esperar |
|---|---|---|
| React e FastAPI | [Lado B](http://127.0.0.1:8765) | Disponível com o binário incluído. A documentação da API fica em `/docs`. |
| Airflow | [Painel de tarefas](http://127.0.0.1:8780) | Usuário `dupla`. A senha é gerada na primeira instalação. |
| MLflow | [Experimentos](http://127.0.0.1:5055) | O serviço inicia após o Airflow estar saudável. As três rodadas e a publicação do campeão aparecem após a validação local. |

```sh
docker compose exec airflow bin/airflow-local senha
```

## Reproduzir a validação de 03/12

A DAG está configurada com recuperação de datas agendadas. Para iniciar uma reprodução explicitamente, use o comando abaixo uma vez. Em nova rodada manual, escolha outro identificador e outra data lógica dentro do período do trabalho. A opção `fim_exclusivo` determina qual dia processar.

```sh
docker compose exec airflow bin/airflow-local dags trigger coleta_listenbrainz \
  --logical-date 2026-12-04T12:00:00Z \
  --run-id validacao_do_colega \
  --conf '{"fim_exclusivo":"2026-12-04"}'
```

No painel, acompanhe as cinco tarefas, do download à avaliação. O teste de 04/12 foi agendado para **05/12 às 06h de Fortaleza**. Se o fornecedor atrasar os lotes, a tarefa de download tem três novas tentativas com intervalo de 15 minutos. Depois de esgotadas, abra o log, confira a disponibilidade do lote e use **Clear** na tarefa que falhou para permitir uma nova tentativa. O agendamento processa os dias encerrados até a manhã de 10/12. [Roteiro da dupla](Roteiro-de-validacao.md)

## Atualização e acesso

- Atualizar uma instalação clonada do GitHub: `git pull --ff-only` e `docker compose up -d --build`.
- Pausar conservando os dados: `docker compose stop`. Voltar: `docker compose start`.
- Diagnosticar a inicialização: `docker compose logs --tail 80 airflow servico mlflow`.
- Consultar os modelos, testes e fluxo em Python nativo: [guia de coleta](Coleta-local.md).

Os endereços acima se referem ao computador que hospeda os serviços. Para Artur acompanhar a máquina do colega via SSH autorizado, substitua o usuário e o endereço abaixo pelos dados fornecidos pelo colega.

```sh
ssh -N -L 8781:127.0.0.1:8780 -L 8766:127.0.0.1:8765 -L 5056:127.0.0.1:5055 usuario@endereco-do-colega
```

Com o túnel aberto, Artur acessa Airflow na porta 8781, Lado B na 8766 e MLflow na 5056, todas em `127.0.0.1`.

## Alertas por e-mail

A dupla adiou a configuração de SMTP e dos destinatários. Por enquanto, confira o estado e os logs no Airflow. Uma execução que falhar pode deixar um aviso na fila local. Quando a dupla decidir ativar o canal, use `docker compose exec airflow bin/airflow-local alertas configurar` no host. Os comandos `alertas status` e `alertas testar` permitem verificar a fila e confirmar a entrega com os endereços escolhidos naquela ocasião.
