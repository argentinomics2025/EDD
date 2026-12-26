import datetime as dt
import io
import os
import re
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

from scripts import ec051_actividad_indec as robot
from scripts.ec051_actividad_indec import (ActividadError, fetch, next_period, period_end, plan, read_emae, read_gdp, read_gdp_sa,
                                           read_industry, read_jobs, read_sectors, read_unemployment, suffixes, validate)

TODAY, PUBLISHED = dt.date(2026, 12, 23), dt.date(2026, 12, 21)


def periods(group, last, step=1):
    out, p = [], robot.FIRST[group]
    while p <= last:
        out.append(p)
        p = next_period(p, step)
    return out


def sheets(rows):
    return mock.patch.object(robot, "sheet", return_value=rows)


class Lectura(unittest.TestCase):
    HEAD = ["Período", "", "Índice Serie Original\n2004=100", "Var % respecto a igual período del año anterior",
            "Índice Serie Desestacionalizada\n2004=100", "Var %", "Índice Serie Tendencia-Ciclo", ""]

    def test_emae_toma_las_columnas_por_nombre_y_el_anio_solo_en_enero(self):
        rows = [["EMAE. Base 2004=100"] + [""] * 7, self.HEAD,
                [2025.0, "Noviembre", 1.0, "", 2.0, "", "", ""], ["", "Diciembre", 3.0, "", 4.0, "", "", ""],
                ["2026*", "Enero", 5.0, "", 6.0, "", "", ""], ["Fuente: INDEC."] + [""] * 7]
        with sheets(rows):
            self.assertEqual(read_emae(b""), {"emae": {"2025-11": 1.0, "2025-12": 3.0, "2026-01": 5.0},
                                              "emae_sa": {"2025-11": 2.0, "2025-12": 4.0, "2026-01": 6.0}})
        with sheets([["Período", "", "Otra cosa"], [2026.0, "Enero", 5.0]]), self.assertRaises(ActividadError):
            read_emae(b"")
        with sheets([self.HEAD, [2026.0, "Enero", "s/d", "", 6.0]]), self.assertRaises(ActividadError):
            read_emae(b"")

    def test_sectores_por_letra(self):
        head = ["Período", ""] + [f"{s} - Sector" for s in robot.SECTORS] + ["Impuestos netos de subsidios"]
        with sheets([head, [2026.0, "Enero"] + [float(i) for i in range(16)]]):
            got = read_sectors(b"")
        self.assertEqual((len(got), got["emae_a"], got["emae_o"]), (15, {"2026-01": 0.0}, {"2026-01": 14.0}))

    def test_pbi_ignora_los_totales_y_cambia_de_anio(self):
        rows = [["Cuadro 1"], ["Valores en millones de pesos a precios de 2004"], [],
                ["", "", "2025 (2)", "", "", "", "", "", "2026 (2)"],
                ["", "", "1º trimestre", "2º trimestre", "3º trimestre", "4º trimestre", "Total", "", "1º trimestre"],
                ["B1b", "Producto Interno Bruto", 1.0, 2.0, 3.0, 4.0, 10.0, "", 5.0],
                ["", "Oferta Global", 9.0, 9.0, 9.0, 9.0, 9.0, "", 9.0]]
        with sheets(rows):
            self.assertEqual(read_gdp(b""), {"pbi": {"2025-01": 1.0, "2025-04": 2.0, "2025-07": 3.0, "2025-10": 4.0, "2026-01": 5.0}})
        rows[1] = ["Valores a precios corrientes"]
        with sheets(rows), self.assertRaises(ActividadError):
            read_gdp(b"")

    def test_pbi_sin_estacionalidad(self):
        head = ["Año", "Trimestre", "PIB", "Importaciones", "Consumo privado", "Consumo público", "FBCF", "Exportaciones"]
        with sheets([head, [2026.0, "I", 1.0, 2.0, 3.0, 4.0, 5.0, 6.0], ["", "II", 1.5, 2.0, 3.0, 4.0, 5.5, 6.0]]):
            got = read_gdp_sa(b"")
        self.assertEqual((got["pbi_sa"], got["inversion_sa"]), ({"2026-01": 1.0, "2026-04": 1.5}, {"2026-01": 5.0, "2026-04": 5.5}))
        with sheets([head[:-1]]), self.assertRaises(ActividadError):
            read_gdp_sa(b"")

    def test_industria(self):
        rows = [["Cuadro 1"] + [""] * 8, ["Período", "", "", "Serie original", "", "", "", "Serie desestacionalizada (1)", ""],
                ["", 2025.0, "Diciembre", 1.0, "", "", "", 2.0, ""], ["", "2026*", "Enero", 3.0, "", "", "", 4.0, ""]]
        with sheets(rows):
            self.assertEqual(read_industry(b""), {"ipi": {"2025-12": 1.0, "2026-01": 3.0}, "ipi_sa": {"2025-12": 2.0, "2026-01": 4.0}})

    def test_desempleo(self):
        rows = [["Cuadro 1.1"], ["", "Año 2025", "", "", "Año 2026", ""],
                ["", "1° trimestre", "2º trimestre (1)", "", "1° trimestre", "2° trimestre*"],
                ["Empleo", 45.0, 45.0, "", 44.0, 44.0], ["Desocupación abierta", 6.6, 7.5, "", 7.8, 7.9]]
        rows[0] += [""] * 5
        with sheets(rows):
            self.assertEqual(read_unemployment(b""), {"desocupacion": {"2025-01": 6.6, "2025-04": 7.5, "2026-01": 7.8, "2026-04": 7.9}})
        with sheets(rows[:4]), self.assertRaises(ActividadError):
            read_unemployment(b"")

    def test_puestos_sin_totales(self):
        rows = [["Insumo de mano de obra. Puestos de trabajo en miles."], [""], ["Sector", "", "2025", "", "", "2026 (3)"],
                ["", "", "4º trimestre", "Total", "", "1º trimestre"], ["", "Total general", 9.0, 9.0, "", 9.0],
                ["A", "Agricultura", 1.0, 5.0, "", 2.0], ["P", "Hogares", 3.0, 5.0, "", 4.0]]
        with sheets(rows):
            self.assertEqual(read_jobs(b""), {"puestos_a": {"2025-10": 1.0, "2026-01": 2.0}, "puestos_p": {"2025-10": 3.0, "2026-01": 4.0}})

    def test_valida_series_completas(self):
        good = {n: {p: 100.12345 for p in periods("emae", "2026-10")} for n in ("emae", "emae_sa")}
        self.assertEqual(validate("emae", good, PUBLISHED)["emae"]["2026-10"], 100.1235)

        def broken(change, published=PUBLISHED):
            data = {n: dict(v) for n, v in good.items()}
            change(data)
            with self.assertRaises(ActividadError):
                validate("emae", data, published)
        broken(lambda d: d["emae"].pop("2010-05"))
        broken(lambda d: d["emae_sa"].pop("2026-10"))
        broken(lambda d: d.pop("emae_sa"))
        broken(lambda d: d["emae"].update({"2026-10": 0.0}))
        broken(lambda d: d["emae"].update({"2026-10": float("nan")}))
        broken(lambda d: None, dt.date(2026, 10, 30))


class Fuente(unittest.TestCase):
    class Response(io.BytesIO):
        url = robot.BASE + "x.xls"
        headers = {"Last-Modified": "Tue, 22 Dec 2026 01:10:00 GMT"}

    def test_fecha_de_buenos_aires_y_archivo_inexistente(self):
        got = fetch("x.xls", opener=lambda *_, **__: self.Response(robot.XLS + b"."))
        self.assertEqual(got[0], PUBLISHED)
        self.assertIsNone(fetch("x.xls", opener=lambda *_, **__: self.Response(b"<!DOCTYPE html>")))

    def test_reintenta_solo_las_fallas_pasajeras(self):
        calls, waits = [], []

        def opener(code):
            def inner(*_, **__):
                calls.append(code)
                raise HTTPError("", code, "", {}, None)
            return inner
        with self.assertRaises(ActividadError):
            fetch("x", opener=opener(503), wait=waits.append)
        self.assertEqual((len(calls), waits), (3, [5, 20]))
        with self.assertRaises(ActividadError):
            fetch("x", opener=opener(403), wait=waits.append)
        self.assertIsNone(fetch("x", opener=opener(404), wait=waits.append))
        self.assertEqual(len(calls), 5)

    def test_archivos_del_pbi(self):
        self.assertEqual(suffixes(TODAY, 3), ["12_26", "09_26", "06_26"])
        self.assertEqual(suffixes(dt.date(2027, 2, 1), 3), ["12_26", "09_26", "06_26"])
        self.assertEqual(suffixes(dt.date(2027, 3, 1), 3)[0], "03_27")

    def test_archivos_de_puestos(self):
        self.assertEqual(suffixes(TODAY, 1), ["10_26", "07_26", "04_26"])
        self.assertEqual(suffixes(dt.date(2027, 1, 21), 1), ["01_27", "10_26", "07_26"])

    def test_si_un_archivo_nuevo_falla_los_otros_siguen(self):
        def one(group, _today):
            if group == "empleo":
                raise ActividadError("sin archivo")
            if group == "puestos":
                raise IndexError
            return PUBLISHED, {"ipi": {"2026-10": 1.0}}
        with mock.patch.object(robot, "read_extra", side_effect=one):
            got, warnings = robot.read_extras(TODAY)
        self.assertEqual((list(got), len(warnings)), (["industria"], 2))

    def test_fin_de_periodo(self):
        self.assertEqual((period_end("2026-10", 1), period_end("2026-10", 3)), (dt.date(2026, 10, 31), dt.date(2026, 12, 31)))


class Decision(unittest.TestCase):
    SOURCE = {"emae": (PUBLISHED, {"emae": {"2026-09": 150.03, "2026-10": 150.02}, "emae_sa": {"2026-09": 152.2, "2026-10": 152.1}})}
    OLD = dt.date(2026, 11, 24)

    def existing(self, **change):
        return {("emae", "2026-09"): (self.OLD, 150.03), ("emae_sa", "2026-09"): (self.OLD, 152.2), **change}

    def test_solo_lo_nuevo_y_lo_corregido(self):
        got = plan(self.SOURCE, self.existing(), TODAY)
        self.assertEqual([r[:2] for r in got["new"]], [("emae", dt.date(2026, 10, 1)), ("emae_sa", dt.date(2026, 10, 1))])
        old = self.existing()
        old[("emae", "2026-09")] = (self.OLD, 149.5)
        got = plan(self.SOURCE, old, TODAY)
        self.assertEqual((len(got["new"]), got["new"][0][2], got["warnings"]), (3, PUBLISHED, []))

    def test_un_cambio_raro_frena_todo_el_archivo(self):
        for edition, value in ((self.OLD, 100.0), (PUBLISHED, 149.9)):
            old = self.existing()
            old[("emae", "2026-09")] = (edition, value)
            got = plan(self.SOURCE, old, TODAY)
            self.assertEqual((got["new"], len(got["warnings"])), ([], 1))

    def test_avisa_si_el_indec_dejo_de_publicar(self):
        self.assertEqual(plan(self.SOURCE, {}, dt.date(2027, 1, 21))["warnings"], [])
        self.assertEqual(len(plan(self.SOURCE, {}, dt.date(2027, 2, 10))["warnings"]), 1)


class Seguridad(unittest.TestCase):
    def test_apagado_no_lee_ni_escribe(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(robot, "read_source") as source:
            for mode in ("commit", "check"):
                with self.assertRaises(ActividadError):
                    robot.run(mode)
            source.assert_not_called()

    def test_solo_agrega(self):
        code = Path(robot.__file__).read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\b(UPDATE|DELETE|TRUNCATE|DROP|ALTER|ON CONFLICT)\b", code))

    def test_las_series_entran_en_la_tabla(self):
        sql = (Path(robot.__file__).parents[1] / "docs/ec051/sumar_series.sql").read_text(encoding="utf-8")
        allowed = re.search(r"serie ~ '([^']+)'", sql).group(1)
        for names in robot.EXPECTED.values():
            for name in names:
                self.assertRegex(name, allowed)


if __name__ == "__main__":
    unittest.main()
