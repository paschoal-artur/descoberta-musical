"""Treino em janela deslizante de 7 dias com seleção na validação e teste posterior do binário vencedor."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import duckdb
import joblib
import mlflow

from src.dados.banco_treino import arquivos_da_particao, construir_banco
from src.dados.lotes import salvar_json, trava
from src.modelos import pipeline as p
from src.modelos.recomendador import BETA_ASSIMETRICO, VAGAS_TRIO, compactar_modelo, preparar_modelo, vagas_publicadas

EXPERIMENTO = "Descoberta musical · Diário por MBID"
DIA = timedelta(days=1)
HORA = time(9)  # UTC, horário de disponibilidade simulado para cada previsão
JANELA_DIAS = 7
# O experimento oficial (03/12 e 04/12) segue congelado com três métodos. O treino diário
# acrescenta o cosseno assimétrico, que penaliza menos artistas populares no catálogo integral.
METODOS = p.METODOS + ("cosseno_assimetrico",)
PROTOCOLO = f"6-mbid-integral-sob-demanda-{JANELA_DIAS}d-{len(METODOS)}-candidatos-beta-{BETA_ASSIMETRICO}-{VAGAS_TRIO}-vagas"


def inicio_treino(validacao):
    return max(p.INICIO, validacao - timedelta(days=JANELA_DIAS))


def assinatura_manifesto(caminho):
    dados = json.loads(caminho.read_text())
    canonico = {
        **dados,
        "lotes": [{k: v for k, v in lote.items() if k != "bytes_parquet"} for lote in dados.get("lotes", [])],
    }
    return hashlib.sha256(json.dumps(canonico, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def fontes(teste):
    validacao = teste - DIA
    inicio = inicio_treino(validacao)
    arquivos = []
    pastas = []
    if inicio < p.TESTE:
        historico = p.DADOS / f"de-{p.INICIO}-ate-{p.TESTE}-exclusivo"
        arquivos.extend(arquivos_da_particao(historico, p.TESTE))
        pastas.append(historico)
        dia = min(validacao, p.TESTE)
    else:
        dia = inicio
    while dia <= teste:
        pasta = p.DADOS / "diario" / str(dia)
        if not p.banco_aprovado(dia).is_file():
            raise FileNotFoundError(f"Falta a base aprovada de {dia}")
        particao = arquivos_da_particao(pasta, dia + DIA)
        if dia < validacao:
            arquivos.extend(particao)
        pastas.append(pasta)
        dia += DIA
    manifestos = {str(pasta.relative_to(p.DADOS)): assinatura_manifesto(pasta / "manifesto.json") for pasta in pastas}
    return arquivos, manifestos


def publicar_campeao(binario, metodo, validacao, teste, catalogo, resultados, metricas_teste, pasta_publicacao=None):
    """Promove o binário diário à API apenas se superar popularidade, tiver acertos no teste e não retroceder data."""
    if (resultados[metodo]["acertos"] <= resultados["popularidade"]["acertos"]
            or metricas_teste["ouvintes"] <= 0
            or metricas_teste["acertos"] <= 0):
        return {"promovido": False, "motivo": "criterio_qualidade_nao_atingido"}
    destino_dir = Path(pasta_publicacao) if pasta_publicacao is not None else (p.MODELOS / "diario")
    with trava(destino_dir):
        referencia = destino_dir / "atual.json"
        atual = {}
        if referencia.is_file():
            try:
                atual = json.loads(referencia.read_text())
            except (OSError, ValueError):
                atual = {}
        if atual.get("dia_teste") and str(teste) < str(atual["dia_teste"]):
            return {
                "promovido": False,
                "motivo": "dia_mais_recente_ja_publicado",
                "dia_publicado": atual["dia_teste"],
            }
        digest = p.sha256(binario)
        nome = f"campeao-{teste}-{digest[:12]}.joblib"
        destino = destino_dir / nome
        if not (destino.is_file() and p.sha256(destino) == digest):
            temporario = destino_dir / f".{nome}.tmp"
            try:
                shutil.copyfile(binario, temporario)
                if p.sha256(temporario) != digest:
                    raise ValueError("Falha de integridade ao copiar o binário diário")
                os.replace(temporario, destino)
            finally:
                temporario.unlink(missing_ok=True)
        registro = {
            "arquivo": nome,
            "sha256": digest,
            "metodo": metodo,
            "catalogo": catalogo,
            "inicio_treino_utc": str(inicio_treino(validacao)),
            "janela_dias": JANELA_DIAS,
            "corte_utc": str(validacao),
            "dia_teste": str(teste),
            "origem": "diario",
            "publicado_em_utc": datetime.now(timezone.utc).isoformat(),
            "avaliacao": {"validacao": resultados, "teste": metricas_teste},
            "hit_rate_5_validacao": resultados[metodo]["hit_rate_5"],
            "hit_rate_5_teste": metricas_teste["hit_rate_5"],
        }
        salvar_json(referencia, registro)
        arquivos = []
        for item in destino_dir.glob("campeao-*.joblib"):
            if not item.is_file():
                continue
            try:
                arquivos.append((item.stat().st_mtime_ns, item.name, item))
            except OSError:
                continue
        arquivos.sort(reverse=True)
        for _, _, antigo in arquivos[3:]:
            if antigo == destino:
                continue
            try:
                antigo.unlink()
            except OSError:
                pass
        return {"promovido": True, "motivo": "promovido", "registro": registro}


def comparar(db, pasta, validacao, teste):
    base, usuarios, contagens, presenca = p.ler_treino(db, corte=validacao, usar_mbids=True, catalogo_completo=True)
    mlflow.log_params({"catalogo": len(base["ids"]), "criterio_catalogo": base["criterio_catalogo"]})
    perfis = p.montar_avaliacao(db, validacao, base, usuarios, contagens, hora_previsao=HORA)
    resultados = {}
    melhor = None
    binario = pasta / "campeao.joblib"
    for metodo in METODOS:
        modelo = p.ajustar(base, presenca, metodo)
        metricas = p.avaliar(modelo, perfis, vagas_trio=vagas_publicadas(modelo))
        with mlflow.start_run(run_name=f"{validacao} · {metodo}", nested=True,
                              tags={"etapa": "validacao", "data_teste": str(teste)}):
            mlflow.log_params(dict(metodo=metodo, identidade_artista="mbid", validacao=str(validacao), fim_treino_exclusivo=str(validacao),
                                   vagas_trio=vagas_publicadas(modelo), catalogo=len(base["ids"]), sementes=3, sugestoes=5,
                                   dimensoes_svd=p.DIMENSOES if metodo == "svd" else 0,
                                   beta=BETA_ASSIMETRICO if metodo == "cosseno_assimetrico" else (0.5 if metodo == "cosseno" else 0)))
            mlflow.log_metrics(metricas)
        print(f"Validação {validacao} · {metodo} · {metricas}", flush=True)
        resultados[metodo] = metricas
        # Em caso de empate, conserva o primeiro método na ordem do experimento oficial.
        if melhor is None or metricas["acertos"] > resultados[melhor]["acertos"]:
            melhor = metodo
            joblib.dump(compactar_modelo(modelo), binario, compress=3)
        del modelo
    del perfis
    modelo = preparar_modelo(joblib.load(binario))
    teste_perfis = p.montar_avaliacao(db, teste, base, usuarios, contagens, hora_previsao=HORA)
    metricas_teste = p.avaliar(modelo, teste_perfis, vagas_trio=vagas_publicadas(modelo))
    mlflow.log_params({"campeao": melhor, "sha256": p.sha256(binario), "vagas_trio_teste": vagas_publicadas(modelo)})
    mlflow.log_metric("validacao_hit_rate_5", resultados[melhor]["hit_rate_5"])
    mlflow.log_metrics({f"teste_{k}": v for k, v in metricas_teste.items()})
    mlflow.log_artifact(str(binario), artifact_path="modelo")
    promocao = publicar_campeao(binario, melhor, validacao, teste, len(base["ids"]), resultados, metricas_teste)
    mlflow.log_params({"promovido_api": "sim" if promocao["promovido"] else "nao", "motivo_promocao": promocao["motivo"]})
    mlflow.log_dict({"validacao": resultados, "campeao": melhor, "teste": metricas_teste, "promocao": promocao}, "comparacao.json")
    mlflow.set_tag("mlflow.runName", f"{teste} · {melhor}")
    print(f"Teste {teste}: campeão {melhor}, Hit Rate@5 {metricas_teste['hit_rate_5']:.2%}", flush=True)


def restaurar_publicacao(run, pasta, teste):
    """Uma execução já avaliada também pode abastecer um volume novo a partir do MLflow."""
    parametros = run.data.params
    if parametros.get("promovido_api") != "sim":
        return
    destino = p.MODELOS / "diario"
    referencia = destino / "atual.json"
    if referencia.is_file():
        atual = json.loads(referencia.read_text())
        if atual["dia_teste"] > str(teste):
            return
        if (atual.get("avaliacao") and atual["dia_teste"] == str(teste)
                and atual["sha256"] == parametros["sha256"] and (destino / atual["arquivo"]).is_file()):
            if p.sha256(destino / atual["arquivo"]) == parametros["sha256"]:
                return
    cliente = mlflow.MlflowClient()
    with tempfile.TemporaryDirectory(dir=pasta) as tmp:
        binario = Path(cliente.download_artifacts(run.info.run_id, "modelo/campeao.joblib", tmp))
        if p.sha256(binario) != parametros["sha256"]:
            raise ValueError("O modelo no MLflow diverge da assinatura registrada.")
        relatorio = Path(cliente.download_artifacts(run.info.run_id, "comparacao.json", tmp))
        medidas = json.loads(relatorio.read_text())
        publicar_campeao(binario, parametros["campeao"], teste - DIA, teste, int(parametros["catalogo"]),
                         medidas["validacao"], medidas["teste"])


def executar(teste, rodada=None):
    if teste < p.TESTE:
        raise ValueError(f"O primeiro dia de teste diário é {p.TESTE}")
    validacao = teste - DIA
    inicio = inicio_treino(validacao)
    # Uma instalação atualizada pode já ter bancos aprovados sobre Parquets v2.
    subprocess.run([str(p.RAIZ / ".venv/bin/python"), str(p.RAIZ / "src/dados/coleta.py"),
                    "migrar-creditos", "--fim-exclusivo", str(teste + DIA)], check=True)
    arquivos, manifestos = fontes(teste)
    assinatura = hashlib.sha256(json.dumps(manifestos, sort_keys=True).encode()).hexdigest()
    pasta = p.MODELOS / "mlflow" / "diario" / str(teste)
    with trava(pasta):
        experimento = p.abrir_experimento(EXPERIMENTO, "artefatos-diarios")
        tags = dict(etapa="campeonato", data_teste=str(teste), dados_sha256=assinatura, nomes_sha256=p.sha256(p.NOMES_MBID), protocolo=PROTOCOLO)
        filtro = " and ".join(f"tags.{k} = '{v}'" for k, v in tags.items())
        anteriores = mlflow.MlflowClient().search_runs([experimento], filtro + " and attributes.status = 'FINISHED'")
        if anteriores:
            restaurar_publicacao(anteriores[0], pasta, teste)
            print(f"Campeão de {teste} já registrado: {anteriores[0].info.run_id}", flush=True)
            return anteriores[0].info.run_id
        if rodada:
            tags["execucao_airflow"] = rodada
        with mlflow.start_run(run_name=f"{teste} · em avaliação", tags=tags) as run, tempfile.TemporaryDirectory(dir=pasta) as tmp:
            area = Path(tmp)
            mlflow.log_params(dict(identidade_artista="mbid", inicio_treino=str(inicio), fim_treino_exclusivo=str(validacao),
                                   janela_dias=JANELA_DIAS, validacao=str(validacao), teste=str(teste),
                                   hora_previsao_utc=str(HORA)))
            mlflow.log_dict(manifestos, "manifestos.json")
            banco = construir_banco(area, p.DADOS / "diario" / str(validacao), arquivos,
                                    inicio_treino_utc=str(inicio), inicio_validacao_utc=str(validacao),
                                    limite_publicacao_treino_utc=str(datetime.combine(validacao, HORA)))
            mlflow.log_artifact(str(area / "target/run_results.json"), artifact_path="dbt")
            with duckdb.connect(str(banco), read_only=True, config={"threads": "2", "memory_limit": "512MB"}) as db:
                escutas, com_varios = db.execute("""select count(*), count_if(len(artist_credit_mbids) > 1)
                                                    from escutas_treino""").fetchone()
                creditos = db.execute("select sum(total_escutas) from perfil_ouvinte_mbid").fetchone()[0]
                mlflow.log_metrics({"escutas_treino": escutas, "escutas_com_varios_mbids": com_varios,
                                    "creditos_artista_treino": creditos})
                comparar(db, area, validacao, teste)
            return run.info.run_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("teste", type=date.fromisoformat)
    parser.add_argument("--rodada")
    args = parser.parse_args()
    executar(args.teste, args.rodada)
