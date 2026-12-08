"""Exporta a evidência das partições publicadas nesta instalação do Lado B."""
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from src.dados.lotes import RAIZ, trava

FORTALEZA = ZoneInfo("America/Fortaleza")


def local(hora):
    if not hora:
        return "sem registro"
    return datetime.fromisoformat(hora).astimezone(FORTALEZA).strftime("%d/%m/%Y %H:%M:%S")


def registros_dos_logs(raiz):
    """Recupera horários efetivamente registrados antes da inclusão dos carimbos nas fichas."""
    downloads, publicacoes = {}, {}
    logs = raiz / ".airflow/logs/dag_id=coleta_listenbrainz"
    for tarefa in ("baixar_lotes", "publicar_tabelas"):
        for arquivo in logs.glob(f"run_id=*/task_id={tarefa}/attempt=*.log"):
            with arquivo.open(errors="replace") as linhas:
                for linha in linhas:
                    if "conferido." not in linha and "Banco aprovado:" not in linha:
                        continue
                    try:
                        evento = json.loads(linha)
                    except json.JSONDecodeError:
                        continue
                    msg, hora = evento.get("event", ""), evento.get("timestamp")
                    if not isinstance(msg, str) or not hora:
                        continue
                    lote = re.fullmatch(r"Lote (\d+) conferido\.", msg)
                    if lote and tarefa == "baixar_lotes":
                        chave = int(lote[1])
                        downloads[chave] = min(downloads.get(chave, hora), hora)
                    if msg.startswith("Banco aprovado: ") and tarefa == "publicar_tabelas":
                        caminho = Path(msg.removeprefix("Banco aprovado: "))
                        chave = tuple(caminho.parts[-4:])
                        rodada = arquivo.parent.parent.name.removeprefix("run_id=")
                        publicacoes[chave] = max(publicacoes.get(chave, ("", "")), (hora, rodada))
    return downloads, publicacoes


def ler(arquivo):
    return json.loads(arquivo.read_text(encoding="utf-8"))


def historico_do_treino(dados):
    pasta = dados / "processados/de-2026-11-29-ate-2026-12-04-exclusivo"
    manifesto = pasta / "manifesto.json"
    if not manifesto.exists():
        return ["Histórico inicial ainda indisponível nesta instalação."]
    import duckdb

    arquivos = [str(pasta / f"{l['lote']}.parquet") for l in ler(manifesto)["lotes"]]
    with duckdb.connect(config={"threads": "2"}) as db:
        linhas = db.execute("""
            select cast(ouvido_utc as date), count(*), list(distinct lote order by lote)
            from read_parquet(?) where ouvido_utc < date '2026-12-03'
            group by 1 order by 1
        """, [arquivos]).fetchall()
    tabela = ["| Dia das escutas (UTC) | Escutas antes dos filtros do treino | Lotes com escutas |",
              "|---|---:|---|"]
    for dia, contagem, lotes in linhas:
        quantidade = f"{contagem:,}".replace(",", ".")
        tabela.append(f"| {dia} | {quantidade} | {', '.join(map(str, lotes))} |")
    return tabela


def relatorio(raiz, hoje):
    dados = raiz / "dados"
    conferidos, publicacoes = registros_dos_logs(raiz)
    dias, detalhes, execucoes = [], [], []
    dia = date(2026, 12, 3)
    while dia < min(hoje, date(2026, 12, 10)):
        chave = dia.isoformat()
        dia += timedelta(days=1)
        pasta = dados / "processados/dbt" / chave
        ref = pasta / "atual.json"
        if not ref.exists():
            dias.append(f"| {chave} | Pendente | — | — | — | — |")
            continue
        atual = ler(ref)
        manifesto = ler(dados / "processados/diario" / chave / "manifesto.json")
        testes = ler(pasta / atual["testes"])
        if not (atual["dia"] == manifesto["inicio"] == chave and manifesto["fim_exclusivo"] == dia.isoformat()):
            raise ValueError(f"Manifesto ou publicação incompatível com {chave}")
        verificacoes = [r for r in testes["results"] if r["unique_id"].startswith("test.")]
        if not verificacoes or any(r["status"] != "pass" for r in verificacoes):
            raise ValueError(f"O dbt não aprovou todos os testes para {chave}")
        total = sum(l["escutas"] for l in manifesto["lotes"])
        fmt = f"{total:,}".replace(",", ".")
        hora_log, rodada_log = publicacoes.get((chave, *Path(atual["banco"]).parts), (None, None))
        hora_publicacao = atual.get("publicado_local_utc") or hora_log
        rodada = atual.get("execucao_airflow") or rodada_log
        dias.append(f"| {chave} | Publicada | {fmt} | {len(verificacoes)} | "
                    f"{local(testes['metadata']['generated_at'])} | {local(hora_publicacao)} |")
        if rodada:
            execucoes.append(f"- {chave} · `{rodada}`")
        for lote in manifesto["lotes"]:
            codigo = lote["lote"]
            ficha = ler(dados / "brutos/listenbrainz" / str(codigo) / "origem.json")
            if lote["sha256_origem"] != ficha["sha256"]:
                raise ValueError(f"SHA-256 divergente para o lote {codigo} em {chave}")
            horario = ficha.get("baixado_em_utc") or conferidos.get(codigo)
            qtd = f"{lote['escutas']:,}".replace(",", ".")
            detalhes.append(f"| {chave} | [{codigo}]({ficha['url']}.sha256) | {qtd} | "
                            f"{local(lote['publicado_utc'])} | {local(horario)} | `{ficha['sha256']}` |")
    return "\n".join([
        "# Histórico de entrada das escutas", "",
        "Cada partição corresponde a um dia de escuta em UTC. Os horários de publicação, download e processamento "
        "abaixo estão em **Fortaleza (UTC−3)**. O agendamento é às 06h do dia seguinte. Uma recuperação posterior "
        "mantém a data real de execução. O [registro versionado da dupla](verificacao-diaria.json) documenta "
        "também as rodadas da instalação de entrega. O [manifesto do treino e da validação](../config/lotes-validacao.json) "
        "lista o histórico inicial utilizado a partir de 29/11.", "",
        "| Dia das escutas (UTC) | Situação local | Escutas na partição | Testes dbt aprovados | Resultado do dbt em Fortaleza | Publicação local em Fortaleza |",
        "|---|---|---:|---:|---|---|", *dias, "",
        "O volume é a quantidade de eventos que passaram pelo recorte diário. O treino usa filtros adicionais. Cada contagem de testes corresponde à versão do dbt executada nesta máquina. "
        "O horário do dbt vem de `run_results.json` da versão publicada. A coluna de publicação local usa "
        "o carimbo escrito ao atualizar `atual.json` ou a confirmação da mesma versão do banco no log de publicação do Airflow.", "",
        "## Histórico inicial de treino", "",
        "Contagem nos Parquets da janela congelada, antes dos cortes de recebimento e da deduplicação do modelo. "
        "O dia 03/12 aparece acima na validação.", "", *historico_do_treino(dados), "",
        "## Lotes utilizados em cada partição diária", "",
        "Cada link abre o checksum oficial. A data na fonte vem do cabeçalho HTTP Last-Modified. A conferência "
        "local vem da ficha do download ou do log de verificação do Airflow. Um lote pode alimentar mais de "
        "um dia. Zero significa que nenhuma escuta do lote entrou naquela partição. As contagens refletem os lotes "
        "congelados no manifesto. Uma escuta enviada mais tarde pode aparecer em outro lote.", "",
        "| Dia das escutas (UTC) | Lote | Escutas | Arquivo publicado na fonte (Fortaleza) | Download conferido localmente (Fortaleza) | SHA-256 |",
        "|---|---:|---:|---|---|---|", *detalhes, "",
        "## Como conferir no Airflow", "",
        "Abra a DAG `coleta_listenbrainz` e procure o identificador da rodada. A data contida no identificador "
        "é a data lógica. Os horários Start e End mostram a execução real. Em cada Parquet, `ouvido_utc` informa "
        "quando a música tocou, `recebido_utc` quando o ListenBrainz recebeu o evento e `lote` identifica a origem.", "",
        *execucoes, "",
        "Para regenerar com os manifestos e relatórios locais, execute `.venv/bin/python -m src.dados.historico` na raiz do projeto.", ""
    ])


if __name__ == "__main__":
    destino = RAIZ / "resultados/historico-coleta.md"
    with trava(destino.parent):
        texto = relatorio(RAIZ, datetime.now(timezone.utc).date())
        temporario = destino.with_suffix(".md.tmp")
        temporario.write_text(texto, encoding="utf-8")
        temporario.replace(destino)
    print(destino)
