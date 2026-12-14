import ast
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import pandas as pd


class Stopped(BaseException):
    pass


class PrivateBookingEntryTests(unittest.TestCase):
    def test_pvt_uses_private_form_before_number_pricing_and_mail(self):
        tree = ast.parse(Path("portal_pages/1_Booking.py").read_text(encoding="utf-8"))
        booking_mode = next(node for node in tree.body if isinstance(node, ast.If)
                            and isinstance(node.test, ast.Compare)
                            and isinstance(node.test.left, ast.Name) and node.test.left.id == "mode")
        code = compile(ast.Module(body=booking_mode.orelse, type_ignores=[]), "booking-private", "exec")
        for offline in (False, True):
            with self.subTest(offline=offline):
                ui, client = Mock(), Mock()
                ui.selectbox.return_value = "pvt"
                ui.session_state = {}
                ui.stop.side_effect = Stopped
                stays = pd.DataFrame()
                with patch("modules.calendar_private.load_private_stays", return_value=stays) as load, \
                        patch("modules.calendar_private.render_private_stays") as render:
                    if offline:
                        load.side_effect = RuntimeError("offline")
                    with self.assertRaises(Stopped):
                        exec(code, dict(st=ui, supabase=client, year="2027"))
                    self.assertIn("pvt", ui.selectbox.call_args.kwargs["options"])
                    if offline:
                        render.assert_not_called()
                        ui.error.assert_called_once()
                    else:
                        render.assert_called_once_with(ui, client, stays, 2027, expanded=True)
                    # The normal booking form and all financial/mail logic are unreachable.
                    ui.text_input.assert_not_called()
                    ui.date_input.assert_not_called()
                    client.table.assert_not_called()


if __name__ == "__main__":
    unittest.main()
