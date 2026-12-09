"""Constrói uma versão isolada do banco. Só um build aprovado pode ser publicado."""
import argparse
import json
import re
from datetime import date, datetime, timedelta, timezone

from coleta import PROCESSADOS, TESTE, pasta_janela
from banco_treino import arquivos_da_particao, construir_banco
from lotes import salvar_json, trava

MINIMO_ESCUTAS_DIARIAS = 100_000


def diretorio(fim, versao):
    if not re.fullmatch(r"[0-9a-f]{32}", versao):
        raise ValueError("Identificador de versão inválido")
    return PROCESSADOS / "dbt" / str(fim - timedelta(days=1)) / "versoes" / versao


def construir(fim, versao, minimo_escutas=MINIMO_ESCUTAS_DIARIAS):
    pasta = diretorio(fim, versao)
    pasta.mkdir(parents=True, exist_ok=False)
    dia = fim - timedelta(days=1)
    particao = PROCESSADOS / "diario" / str(dia)
    historico = pasta_janela(TESTE)
    construir_banco(pasta, particao, arquivos_da_particao(historico, TESTE),
                    minimo_escutas_diarias=minimo_escutas)
    salvar_json(pasta / "aprovado.json", {"dia": str(dia), "banco": f"versoes/{versao}/musica.duckdb",
                                         "testes": f"versoes/{versao}/target/run_results.json"})


def _validar_aprovado(dia_pasta, fim, versao, aprovado):
    dia_esperado = str(fim - timedelta(days=1))
    banco_rel = f"versoes/{versao}/musica.duckdb"
    testes_rel = f"versoes/{versao}/target/run_results.json"
    if (aprovado.get("dia") != dia_esperado or aprovado.get("banco") != banco_rel
            or aprovado.get("testes") != testes_rel):
        raise ValueError(f"Registro aprovado incompatível com {dia_esperado} e versão {versao}")
    banco_path = dia_pasta / banco_rel
    if not banco_path.is_file():
        raise FileNotFoundError(f"Banco aprovado ausente: {banco_path}")
    if banco_path.stat().st_size <= 0:
        raise ValueError(f"Banco aprovado vazio: {banco_path}")
    testes_path = dia_pasta / testes_rel
    if not testes_path.is_file():
        raise FileNotFoundError(f"Relatório de testes ausente: {testes_path}")
    resultados = json.loads(testes_path.read_text()).get("results", [])
    verificacoes = [r for r in resultados if isinstance(r.get("unique_id"), str) and r["unique_id"].startswith("test.")]
    if not verificacoes or any(r.get("status") != "pass" for r in verificacoes):
        raise ValueError(f"O dbt não aprovou todos os testes em {testes_path}")


def publicar(fim, versao, execucao=None):
    pasta = diretorio(fim, versao)
    aprovado = json.loads((pasta / "aprovado.json").read_text())
    dia = pasta.parent.parent
    _validar_aprovado(dia, fim, versao, aprovado)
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
