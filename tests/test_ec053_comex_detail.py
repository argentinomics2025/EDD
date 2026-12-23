import sys
import unittest
from decimal import Decimal
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ec053_comex_detail as detail


class Sheet:
    def __init__(self, name, rows):
        self.name, self.rows = name, rows
        self.nrows = len(rows)

    def cell_value(self, r, c):
        row = self.rows[r]
        return row[c] if c < len(row) else ""


class Book:
    def __init__(self, sheets):
        self.sheets = {s.name: s for s in sheets}

    def sheet_by_name(self, name):
        return self.sheets[name]

    def sheet_names(self):
        return list(self.sheets)


def pad(n):
    return [[""] * 15 for _ in range(n)]


def socios_sheet(title="Cuadro 25. Principales países. Noviembre de 2026", expo_total=300):
    rows = pad(5)
    rows[0][0] = title
    rows.append(["Total", expo_total, 5, 100, "", "Total", 200, 3, 100, "", "Total", 100])
    rows.append(["Brasil", 100, 2, 33, "", "China", 120, 4, 60, "", "Brasil", -20])
    rows.append(["Chile", 100, 3, 33, "", "Brasil", 50, 1, 25, "", "Chile", 50])
    rows.append(["Resto", 100, 1, 33, "", "Resto", 30, 0, 15, "", "Resto", 70])
    rows.append(["Nota: datos provisorios."])
    return Sheet("c25", rows)


def rubros_sheet(name, total, parts, title="Cuadro. Noviembre de 2026"):
    rows = [[title] + [""] * 8] + [[""] * 9 for _ in range(4)]
    rows.append(["Total", "", "", total, 1, 2, 3, 4, 5])
    for label, value in parts:
        rows.append(["", label, "", value, 1, 2, 3, 4, 5])
        rows.append(["", "", "Sub " + label, value / 2, 1, 2, 3, 4, 5])
    rows.append(["Fuente: INDEC"])
    return Sheet(name, rows)


def book(**kw):
    return Book([Sheet("c1", pad(6)), socios_sheet(**kw.get("socios", {})),
                 rubros_sheet("c10", 300, [("PP", 100), ("MOA", 200)]),
                 rubros_sheet("c16", 200, [("BK", 150), ("Resto (1)", 50)])])


class DetailTests(unittest.TestCase):
    def test_socios_merge_flows_by_country(self):
        rows, totals = detail.read_socios(book(), 2026, 11)
        by = {r["pais"]: r for r in rows}
        self.assertEqual(totals["expo"], Decimal(300))
        self.assertEqual(by["Brasil"]["expo_usd_m"], Decimal(100))
        self.assertEqual(by["Brasil"]["impo_usd_m"], Decimal(50))
        self.assertEqual(by["Brasil"]["saldo_usd_m"], Decimal(50))
        self.assertEqual(by["China"]["expo_usd_m"], None)
        self.assertEqual(by["China"]["impo_var_ia"], Decimal(4))

    def test_wrong_month_is_rejected(self):
        with self.assertRaises(ValueError):
            detail.read_socios(book(), 2026, 10)

    def test_socios_that_do_not_add_up_are_rejected(self):
        with self.assertRaises(ValueError):
            detail.read_socios(book(socios={"expo_total": 999}), 2026, 11)

    def test_rubros_include_subrubros_and_match_totals(self):
        rows, totals = detail.read_rubros(book(), 2026, 11)
        self.assertEqual(totals, {"expo": Decimal(300), "impo": Decimal(200)})
        self.assertIn(("expo", "PP", "Sub PP"), {(r["flujo"], r["rubro"], r["subrubro"]) for r in rows})
        # La nota al pie "(1)" no queda en el nombre.
        self.assertIn("Resto", {r["rubro"] for r in rows})

    def test_rubros_that_do_not_add_up_are_rejected(self):
        bad = Book([Sheet("c1", pad(6)), socios_sheet(), rubros_sheet("c10", 999, [("PP", 100)]), rubros_sheet("c16", 200, [("BK", 200)])])
        with self.assertRaises(ValueError):
            detail.read_rubros(bad, 2026, 11)

    def test_same_rows_detects_a_revision(self):
        columns = detail.SOCIOS_COLUMNS
        row = {"periodo": "2026-11-01", "pais": "Brasil", "expo_usd_m": Decimal(100), "expo_var_ia": Decimal(1),
               "impo_usd_m": Decimal(50), "impo_var_ia": None, "saldo_usd_m": Decimal(50)}
        stored = {("Brasil",): tuple(row[c] for c in columns)}
        self.assertTrue(detail.same_rows(stored, [row], columns, ("pais",)))
        self.assertFalse(detail.same_rows(stored, [{**row, "expo_usd_m": Decimal(101)}], columns, ("pais",)))
        self.assertFalse(detail.same_rows(stored, [row, {**row, "pais": "Chile"}], columns, ("pais",)))

    def test_writer_is_off_without_the_kill_switch(self):
        import os
        os.environ.pop("EC053_COMEX_DETAIL_WRITES_ENABLED", None)
        sys.argv = ["x", "--xls", "/nonexistent", "--period", "2026-11", "--commit"]
        with self.assertRaises(PermissionError):
            detail.main()


if __name__ == "__main__":
    unittest.main()
