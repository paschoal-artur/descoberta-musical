"""E-mail por falha definitiva. Configuração e fila ficam no volume privado do Airflow."""
import argparse
import hashlib
import json
import os
import smtplib
import ssl
import uuid
from datetime import datetime, timezone
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime
from getpass import getpass
from pathlib import Path
from urllib.parse import quote, urlsplit

from lotes import salvar_json, trava


def endereco(valor):
    caixa = Address(addr_spec=valor.strip())
    if not caixa.username or not caixa.domain:
        raise ValueError("Informe um endereço de e-mail completo.")
    return caixa.addr_spec


def configurar(home):
    servidor = input("Servidor SMTP: ").strip()
    modo = input("Segurança [starttls/ssl, padrão starttls]: ").strip().lower() or "starttls"
    if not servidor or modo not in ("starttls", "ssl"):
        raise ValueError("Servidor ou modo TLS inválido")
    porta = int(input("Porta [Enter para o padrão]: ").strip() or (465 if modo == "ssl" else 587))
    origem = endereco(input("E-mail remetente autorizado pelo provedor: "))
    destinos = list(dict.fromkeys(endereco(x) for x in input("E-mails da dupla, separados por vírgula: ").split(",")))
    usuario = input("Usuário SMTP [Enter se o servidor dispensa login]: ").strip()
    senha = getpass("Senha de aplicativo SMTP: ") if usuario else ""
    painel = input("URL do painel acessível à dupla [http://127.0.0.1:8780]: ").strip() or "http://127.0.0.1:8780"
    url = urlsplit(painel)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or not 0 < porta < 65536:
        raise ValueError("URL do painel ou porta inválida")
    config = dict(servidor=servidor, modo=modo, porta=porta, origem=origem, destinos=destinos,
                  usuario=usuario, senha=senha, painel=painel.rstrip("/"))
    with trava(home / "alertas-email"):
        salvar_json(home / "smtp-dupla.json", config)
    print("Configuração SMTP salva. Use 'alertas testar' para confirmar a entrega aos dois endereços.")


def registrar(home, dag, rodada, tarefa, teste=False):
    chave = hashlib.sha256(f"{dag}/{rodada}".encode()).hexdigest()
    pasta = home / "alertas-email"
    caminho = pasta / f"{chave}.json"
    with trava(pasta):
        if not caminho.exists():
            salvar_json(caminho, dict(dag=dag, rodada=rodada, tarefa=tarefa, teste=teste,
                                      hora=datetime.now(timezone.utc).isoformat(), aceitos=[], enviado=False))
    return caminho


def entregar(caminho, cfg):
    with trava(caminho.parent):
        evento = json.loads(caminho.read_text())
        if evento["enviado"]:
            return
        dag = evento["dag"]
        tipo = "Teste de e-mail" if evento["teste"] else "Falha na execução"
        mensagem = EmailMessage()
        mensagem["From"] = cfg["origem"]
        mensagem["Date"] = format_datetime(datetime.fromisoformat(evento["hora"]))
        mensagem["Message-ID"] = f"<{caminho.stem}@{endereco(cfg['origem']).rsplit('@', 1)[1]}>"
        mensagem["Subject"] = f"[Descoberta musical] {tipo} · {dag}"
        link = cfg["painel"] + "/dags/" + quote(dag, safe="") + "/runs/" + quote(evento["rodada"], safe="")
        corpo = ("O Airflow disparou um teste de entrega." if evento["teste"] else
                 f"A execução terminou com falha. Consulte o log da tarefa no painel.\n{link}")
        mensagem.set_content(f"{corpo}\n\nDAG: {dag}\nExecução: {evento['rodada']}\n"
                             f"Tarefa: {evento['tarefa']}\nHorário UTC: {evento['hora']}\n")
        tls = ssl.create_default_context()
        if cfg["modo"] == "ssl":
            conexao = smtplib.SMTP_SSL(cfg["servidor"], cfg["porta"], timeout=12, context=tls)
        elif cfg["modo"] == "starttls":
            conexao = smtplib.SMTP(cfg["servidor"], cfg["porta"], timeout=12)
        else:
            raise ValueError("Modo SMTP inválido")
        with conexao as smtp:
            if cfg["modo"] == "starttls":
                smtp.starttls(context=tls)
            if cfg["usuario"]:
                smtp.login(cfg["usuario"], cfg["senha"])
            erros = []
            for destino in cfg["destinos"]:
                if destino in evento["aceitos"]:
                    continue
                mensagem["To"] = destino
                try:
                    smtp.send_message(mensagem, to_addrs=[destino])
                except smtplib.SMTPRecipientsRefused:
                    erros.append(destino)
                else:
                    evento["aceitos"].append(destino)
                    salvar_json(caminho, evento)
                finally:
                    del mensagem["To"]
            if erros:
                raise RuntimeError("O servidor SMTP recusou destinatários. O aviso continua pendente.")
        evento["enviado"] = True
        salvar_json(caminho, evento)


def pendentes(home):
    return [p for p in sorted((home / "alertas-email").glob("*.json")) if not json.loads(p.read_text())["enviado"]]


def enviar_pendentes(home):
    fila = pendentes(home)
    if not fila:
        return True
    config = home / "smtp-dupla.json"
    if not config.exists():
        print("Alerta em fila (SMTP não configurado). Use 'alertas configurar' para ativar o envio.", flush=True)
        return False
    cfg = json.loads(config.read_text())
    falhas = []
    for p in fila:
        try:
            entregar(p, cfg)
        except (OSError, smtplib.SMTPException, RuntimeError) as exc:
            falhas.append(f"{p.stem[:10]} ({type(exc).__name__})")
    if falhas:
        raise RuntimeError("Entrega pendente. Confira SMTP e execute 'alertas reenviar': " + ", ".join(falhas))
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("acao", choices=["configurar", "testar", "falha", "reenviar", "status"])
    parser.add_argument("detalhes", nargs="*")
    args = parser.parse_args()
    os.umask(0o077)
    home = Path(os.environ["AIRFLOW_HOME"])
    if args.acao == "status":
        print("SMTP configurado:", (home / "smtp-dupla.json").is_file())
        print("Avisos pendentes:", len(pendentes(home)))
    elif args.acao == "configurar":
        configurar(home)
    elif args.acao == "testar":
        cfg = home / "smtp-dupla.json"
        if not cfg.exists():
            parser.error("Configure o SMTP com 'alertas configurar' antes do teste.")
        evento = registrar(home, "coleta_listenbrainz", f"teste-{uuid.uuid4().hex}", "teste de entrega", teste=True)
        entregar(evento, json.loads(cfg.read_text()))
        print("O servidor SMTP aceitou a mensagem de teste para os destinatários configurados.")
    else:
        if args.acao == "falha":
            if len(args.detalhes) != 3:
                parser.error("Informe DAG, execução e tarefa")
            registrar(home, *args.detalhes)
        if enviar_pendentes(home):
            print("Fila de e-mails processada.")
