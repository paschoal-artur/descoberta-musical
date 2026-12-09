"""Um evento único pode pertencer a vários artistas no treino e na avaliação."""
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import duckdb

from src.dados.banco_treino import construir_banco
from src.dados.lotes import salvar_json
from src.modelos import pipeline


class TesteCreditos(unittest.TestCase):
    def test_deduplica_antes_de_expandir_e_avalia_os_participantes_do_dia(self):
        a, b, c, d, e = [f"10000000-0000-4000-8000-{i:012d}" for i in range(5)]
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            pasta = raiz / "diario/2026-12-03"
            pasta.mkdir(parents=True)
            treino = raiz / "treino.parquet"
            with duckdb.connect() as db:
                db.execute("""create table eventos(ouvinte bigint, artista varchar, artist_credit_id bigint,
                    artist_credit_mbids varchar[], recording_msid varchar, ouvido_utc timestamp,
                    recebido_utc timestamp default '2026-12-02', publicado_utc timestamp default '2026-12-02')""")
                def ouvir(u, nome, ids, faixa, horario):
                    db.execute("""insert into eventos (ouvinte,artista,artist_credit_id,artist_credit_mbids,
                                  recording_msid,ouvido_utc) values (?,?,1,?,?,?)""",[u,nome,ids,faixa,horario])
                for n, (nome, mbid) in enumerate([("A", a), ("B", b), ("C", c), ("D", d), ("E", e)]):
                    for usuario in range(10, 16):
                        ouvir(usuario,nome,[mbid],nome,f"2026-12-01 00:0{n}")
                for _ in range(2):
                    ouvir(1,"A feat. B",[a,b],"duo","2026-12-01 06:00")
                ouvir(1,"C",[c],"solo","2026-12-01 07:00")
                ouvir(2,"A feat. B",[],"fallback","2026-12-01 09:00")
                ouvir(3,"A, trilha desconhecida",[],"ambiguo","2026-12-01 10:00")
                w1, w2 = "20000000-0000-4000-8000-000000000001", "20000000-0000-4000-8000-000000000002"
                ouvir(4, "W", [w1], "faixa1", "2026-12-01 11:00")
                ouvir(4, "W", [w2], "faixa2", "2026-12-01 12:00")
                ouvir(4, "W", [], "sem-id", "2026-12-01 13:00")
                db.sql("from eventos").write_parquet(str(treino))
                db.execute("delete from eventos")
                ouvir(1,"D & E",[d,e],"nova","2026-12-03 12:00")
                db.sql("from eventos").write_parquet(str(pasta/"1.parquet"))
            salvar_json(pasta/"manifesto.json", dict(inicio="2026-12-03", fim_exclusivo="2026-12-04",
                                                     lotes=[{"lote":1,"escutas":1}]))
            build = raiz / "build"
            build.mkdir()
            banco = construir_banco(build,pasta,[str(treino)])
            with duckdb.connect(str(banco),read_only=True) as db:
                self.assertEqual(db.sql("select count(*) from escutas_treino where ouvinte=1").fetchone()[0],2)
                self.assertEqual(dict(db.sql("select artista,total_escutas from perfil_ouvinte_mbid where ouvinte=1").fetchall()),
                                 {a:1,b:1,c:1})
                self.assertEqual(dict(db.sql("select artista,total_escutas from perfil_ouvinte_mbid where ouvinte=2").fetchall()),{a:1,b:1})
                self.assertEqual(db.sql("select count(*) from perfil_ouvinte_mbid where ouvinte=3").fetchone()[0],0)
                self.assertEqual(dict(db.sql("select artista,total_escutas from perfil_ouvinte_mbid where ouvinte=4").fetchall()),
                                 {w1: 1, w2: 1})
                self.assertEqual(db.sql("select count(*) from creditos_por_nome where artista='w'").fetchone()[0], 0)
                # Catálogo sintético com espaço para três escolhas e cinco resultados.
                db.execute("""create temp table catalogo as select unnest(?) as artista, unnest(range(8))::int as indice""",
                           [[a,b,c,d,e,"f","g","h"]])
                from scipy.sparse import csr_matrix
                with patch.object(pipeline,"DADOS",raiz):
                    perfis = pipeline.montar_avaliacao(db,date(2026,12,3),{"ids":[a,b,c,d,e,"f","g","h"],
                        "identidade_artista":"mbid"},[1],csr_matrix([[1,1,1,0,0,0,0,0]]))
                    self.assertEqual(perfis[0][2],{3,4})
