import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from src.dados.historico import relatorio


class TesteHistorico(unittest.TestCase):
    def test_data_logica_reprocessamento_e_lote_reutilizado(self):
        with tempfile.TemporaryDirectory() as temp:
            raiz = Path(temp)
            dia = "2026-12-04"
            pasta = raiz / "dados/processados/dbt" / dia
            manifesto = raiz / "dados/processados/diario" / dia / "manifesto.json"
            ficha = raiz / "dados/brutos/listenbrainz/1/origem.json"
            rel = "versoes/abc"
            arquivos = {
                pasta / "atual.json": {"dia": dia, "banco": f"{rel}/musica.duckdb", "testes": f"{rel}/target/run_results.json"},
                pasta / rel / "target/run_results.json": {
                    "metadata": {"generated_at": "2026-12-08T12:00:00Z"},
                    "results": [{"unique_id": "test.escutas", "status": "pass"}],
                },
                manifesto: {"inicio": dia, "fim_exclusivo": "2026-12-05", "lotes": [
                    {"lote": 1, "escutas": 4, "sha256_origem": "abc", "publicado_utc": "2026-12-05T01:00:00Z"}]},
                ficha: {"url": "https://example.org/1", "sha256": "abc", "baixado_em_utc": "2026-12-08T11:59:00Z"},
            }
            for caminho, conteudo in arquivos.items():
                caminho.parent.mkdir(parents=True, exist_ok=True)
                caminho.write_text(json.dumps(conteudo))
            rodada = "scheduled__2026-12-05T09:00:00+00:00"
            log = raiz / ".airflow/logs/dag_id=coleta_listenbrainz" / f"run_id={rodada}/task_id=publicar_tabelas/attempt=1.log"
            log.parent.mkdir(parents=True)
            log.write_text(json.dumps({"event": f"Banco aprovado: {pasta}/{rel}/musica.duckdb",
                                       "timestamp": "2026-12-08T12:01:00Z"}))
            texto = relatorio(raiz, date(2026, 12, 6))
            self.assertIn("2026-12-04 | Publicada | 4 | 1 | 08/12/2026 09:00:00 | 08/12/2026 09:01:00", texto)
            self.assertIn("04/12/2026 22:00:00 | 08/12/2026 08:59:00", texto)
            self.assertIn(rodada, texto)
            self.assertIn("2026-12-05 | Pendente", texto)
            self.assertNotIn("2026-12-06 | Pendente", texto)
