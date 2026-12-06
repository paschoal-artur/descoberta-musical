import json
import smtplib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/dados"))
import alertas


class TesteAlertas(unittest.TestCase):
    def test_recusa_parcial_e_reenvio_so_para_o_endereco_pendente(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            ficha = alertas.registrar(home, "musica", "rodada-1", "transformar_e_testar")
            self.assertFalse(alertas.enviar_pendentes(home))
            self.assertEqual(alertas.pendentes(home), [ficha])
            cfg = dict(servidor="smtp.example.invalid", modo="starttls", porta=587, usuario="", senha="",
                       origem="airflow@example.invalid", destinos=["a@example.invalid", "b@example.invalid"],
                       painel="http://localhost:8780")
            (home / "smtp-dupla.json").write_text(json.dumps(cfg))
            with patch("alertas.smtplib.SMTP") as criar:
                smtp = criar.return_value.__enter__.return_value
                smtp.send_message.side_effect = [None, smtplib.SMTPRecipientsRefused({}), None]
                with self.assertRaisesRegex(RuntimeError, "pendente"):
                    alertas.enviar_pendentes(home)
                self.assertEqual(json.loads(ficha.read_text())["aceitos"], cfg["destinos"][:1])
                alertas.registrar(home, "musica", "rodada-1", "transformar_e_testar")
                self.assertTrue(alertas.enviar_pendentes(home))
                self.assertTrue(alertas.enviar_pendentes(home))
                self.assertEqual([c.kwargs["to_addrs"][0] for c in smtp.send_message.call_args_list],
                                 [*cfg["destinos"], cfg["destinos"][1]])
                self.assertEqual(smtp.starttls.call_count, 2)
                self.assertEqual(alertas.pendentes(home), [])
