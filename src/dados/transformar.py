"""Constrói uma versão isolada do banco. Só um build aprovado pode ser publicado."""
import argparse
import json
import re
from datetime import date, datetime, timedelta, timezone

from coleta import PROCESSADOS, TESTE, pasta_janela
from banco_treino import arquivos_da_particao, construir_banco
from lotes import salvar_json, trava


def diretorio(fim, versao):
    if not re.fullmatch(r"[0-9a-f]{32}", versao):
        raise ValueError("Identificador de versão inválido")
    return PROCESSADOS / "dbt" / str(fim - timedelta(days=1)) / "versoes" / versao


def construir(fim, versao):
    pasta = diretorio(fim, versao)
    pasta.mkdir(parents=True, exist_ok=False)
    dia = fim - timedelta(days=1)
    particao = PROCESSADOS / "diario" / str(dia)
    historico = pasta_janela(TESTE)
    construir_banco(pasta, particao, arquivos_da_particao(historico, TESTE))
    salvar_json(pasta / "aprovado.json", {"dia": str(dia), "banco": f"versoes/{versao}/musica.duckdb",
                                         "testes": f"versoes/{versao}/target/run_results.json"})


def publicar(fim, versao, execucao=None):
    pasta = diretorio(fim, versao)
    aprovado = json.loads((pasta / "aprovado.json").read_text())
    dia = pasta.parent.parent
    referencia = dia / "atual.json"
    with trava(dia):
        atual = json.loads(referencia.read_text()) if referencia.is_file() else {}
        if atual.get("banco") != aprovado["banco"] or not atual.get("publicado_local_utc"):
            aprovado["publicado_local_utc"] = datetime.now(timezone.utc).isoformat()
            if execucao:
                aprovado["execucao_airflow"] = execucao
            salvar_json(referencia, aprovado)
            atual = aprovado
        # O recibo sobrevive a uma nova versão; repetir a mesma publicação preserva seu horário.
        recibo = pasta / "publicacao.json"
        if not recibo.exists():
            salvar_json(recibo, atual)
    print("Banco aprovado:", pasta / "musica.duckdb")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("acao", choices=["construir", "publicar"])
    parser.add_argument("fim_exclusivo", type=date.fromisoformat)
    parser.add_argument("versao")
    parser.add_argument("--execucao", help="Identificador da execução que publicou o dia")
    args = parser.parse_args()
    if args.acao == "construir":
        construir(args.fim_exclusivo, args.versao)
    else:
        publicar(args.fim_exclusivo, args.versao, args.execucao)
