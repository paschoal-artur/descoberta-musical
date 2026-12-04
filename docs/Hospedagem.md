# Rodar a coleta na máquina do colega

O GitHub guarda o código que a dupla compartilha. A máquina do colega roda o Airflow e guarda o banco do agendador, a senha local e os dados de escuta. O serviço pode funcionar durante todo o trabalho sem conta ou assinatura de Airflow. [Instalação local do Apache Airflow](https://airflow.apache.org/docs/apache-airflow/stable/start.html)

## Primeira instalação com Docker

1. Aceite o convite para o [repositório privado da dupla](https://github.com/paschoal-artur/descoberta-musical) com sua própria conta do GitHub. No computador que hospedará a coleta, execute os comandos abaixo.

   ```sh
   git clone https://github.com/paschoal-artur/descoberta-musical.git
   cd descoberta-musical
   ```

2. Confira se `docker compose version` funciona. Na pasta do projeto, execute `docker compose up -d --build`. A primeira execução instala o Python e as dependências dentro de uma imagem.
3. Espere `docker compose ps` indicar `healthy`. Abra **http://127.0.0.1:8780** nessa máquina. O usuário é `dupla`. Consulte a senha criada ali com `docker compose exec airflow bin/airflow-local senha`.
4. Para reproduzir a validação imediatamente, abra **coleta_listenbrainz → Trigger** e informe `{"fim_exclusivo":"2026-12-04"}` na configuração. Para a primeira execução via terminal, use o comando abaixo. A data lógica identifica a rodada do estudo. Ele pode ser usado também para reproduzir o trabalho depois do fim do cronograma.

```sh
docker compose exec airflow bin/airflow-local dags trigger coleta_listenbrainz \
  --logical-date 2026-12-04T12:00:00Z \
  --run-id validacao_inicial \
  --conf '{"fim_exclusivo":"2026-12-04"}'
```

5. No painel, acompanhe **baixar_lotes → preparar_parquet → transformar_e_testar → publicar_tabelas**. O download inicial para reproduzir a validação ocupa 4,27 GB. A saída publicada indica onde estão o banco aprovado e os resultados do dbt. Para consultar a primeira publicação no contêiner, rode `docker compose exec airflow cat dados/processados/dbt/2026-12-03/atual.json`.

O agendamento acompanha o prazo da disciplina. De **05 a 10/12/2026, às 06h de Fortaleza**, a execução trata o dia UTC anterior. O agendador recupera datas pendentes em sequência quando o host volta a funcionar. A rodada de 05/12 pode preparar as escutas de 04/12 depois que os lotes cobrirem o dia. A avaliação do modelo é posterior. Quando a instalação do colega estiver funcionando, a dupla pode pausar a DAG no painel da máquina antiga para manter um único agendador.

## Alertas por e-mail

Com o serviço em funcionamento, execute os comandos abaixo no computador que hospeda o Airflow.

```sh
docker compose exec airflow bin/airflow-local alertas configurar
docker compose exec airflow bin/airflow-local alertas testar
docker compose exec airflow bin/airflow-local alertas status
```

Na instalação nativa, use os mesmos comandos a partir de `bin/airflow-local`. Informe servidor e porta SMTP do provedor pessoal, modo de criptografia (STARTTLS ou SSL), remetente autorizado, os dois destinatários separados por vírgula e, caso exigidos, usuário e senha de aplicativo. A senha é digitada sem eco e fica no volume privado do Airflow. O endereço do painel deve ser o que a dupla consegue abrir. Quem acessa pelo túnel SSH descrito adiante pode informar `http://127.0.0.1:8781`. Os dois integrantes devem conferir o recebimento da mensagem de teste.

- **Lote atrasado ou download interrompido.** O Airflow tenta novamente até três vezes, com 15 minutos de intervalo. O e-mail de incidente sai se a execução terminar em falha.
- **Teste de qualidade reprovado.** A DAG falha na mesma tentativa. A publicação fica bloqueada. O e-mail informa a tarefa, a execução, o horário e onde abrir o painel.
- **SMTP indisponível.** O aviso fica na fila privada em `.airflow/alertas-email/`. Depois de corrigir o SMTP, rode `docker compose exec airflow bin/airflow-local alertas reenviar`. A próxima conclusão de DAG também tenta esvaziar a fila. Destinatários já aceitos pelo SMTP ficam registrados. O comando `status` mostra quantos avisos estão pendentes.
- Esses alertas cobrem execuções que o Airflow consegue registrar. Durante uma queda de energia ou com a máquina desligada, o próprio host fica impossibilitado de enviar e-mail. [Callbacks do Airflow](https://airflow.apache.org/docs/apache-airflow/stable/administration-and-deployment/logging-monitoring/callbacks.html)

## Voltar depois

- Para atualizar o código do GitHub, execute `git pull --ff-only` e `docker compose up -d --build`.
- Para parar o serviço e guardar os dados, execute `docker compose stop`. Para voltar, execute `docker compose start`. Os volumes declarados em `compose.yaml` preservam os arquivos entre reinícios.
- A máquina deve permanecer ligada e acordada no horário da execução. Configure o Docker para iniciar quando a máquina ligar se a dupla quiser retomar o agendamento após um reinício.

## Acessar de outra máquina

O painel abre em `127.0.0.1` na máquina que hospeda o Airflow. Se o colega habilitar SSH e conceder acesso, Artur pode abrir um túnel pela rede em que alcança a máquina dele. Substitua o usuário e o endereço no comando e deixe esse terminal aberto.

```sh
ssh -N -L 8781:127.0.0.1:8780 usuario@endereco-do-colega
```

No computador de Artur, abra **http://127.0.0.1:8781**. Esse endereço chega ao painel do colega e a porta 8780 continua livre para a cópia local de Artur.

## Instalação com Python

Em Linux ou Ubuntu no WSL2, a mesma coleta pode ser executada diretamente com Python 3.12, Bash e `flock`. O [guia da coleta](Coleta-local.md#reproduzir-na-máquina-da-dupla) contém os comandos de instalação. Use `bin/airflow-local iniciar` e deixe o terminal aberto. Nessa modalidade, os lotes e tabelas ficam diretamente na pasta do projeto.
