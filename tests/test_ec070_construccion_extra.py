"""EC-070 empleo y permisos: validaciones sin red ni base."""
import os
import unittest
from decimal import Decimal

from scripts.ec070_construccion_extra import number, read_extra


class TestExtra(unittest.TestCase):
    def test_number_rejects_text_and_negative_levels(self):
        self.assertIsNone(number("///"))
        self.assertEqual(number(5.5), Decimal("5.5"))
        with self.assertRaises(ValueError):
            number(-1.0)
        self.assertEqual(number(-10.4, True), Decimal("-10.4"))

    def test_kill_switch_blocks_commit(self):
        import subprocess, sys
        env = {k: v for k, v in os.environ.items() if k != "EC070_CONSTRUCCION_EXTRA_WRITES_ENABLED"}
        r = subprocess.run([sys.executable, "-m", "scripts.ec070_construccion_extra", "--commit"],
                           env=env, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("kill switch", r.stderr)

    def test_real_excel_if_present(self):
        path = os.environ.get("ISAC_XLS_FIXTURE")
        if not path:
            self.skipTest("sin archivo local del INDEC")
        data = read_extra(open(path, "rb").read())
        self.assertGreaterEqual(len(data["construccion_empleo"]), 6)
        self.assertIn("m2", data["construccion_permisos"][-1])


if __name__ == "__main__":
    unittest.main()
