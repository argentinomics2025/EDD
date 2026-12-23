import copy
import datetime as dt
import io
import os
import unittest
import zipfile
from unittest import mock
from urllib.error import HTTPError

from scripts import ec048_energia_produccion as robot
from scripts.ec048_energia_produccion import GAS, GAS_SHALE, OIL, OIL_SHALE, EnergiaError, build, plan, read_workbook, request

PUBLISHED, TODAY = dt.date(2026, 12, 2), dt.date(2026, 12, 23)
MONTH = {OIL[0]: 2_000_000, OIL[1]: 1_500_000, OIL[3]: 100_000.4, OIL_SHALE: 2_500_000,
         GAS[0]: 3_000_000, GAS[1]: 900_000, GAS[2]: 100_000, GAS_SHALE: 2_700_000, "Producción de Gasolina Estabilizada (m3)": 9}


def months(last=(2026, 10)):
    return {f"{y}-{m:02d}": dict(MONTH) for y in range(2019, last[0] + 1) for m in range(1, 13) if (y, m) <= last}


def workbook(concepts, rows, *, extra_column=False):
    """Un Excel mínimo con una tabla dinámica: rows = (año, mes, índice de concepto, cantidad o None)."""
    items = "".join(f'<s v="{c}"/>' for c in concepts)
    definition = ('<cacheFields><cacheField name="anio" numFmtId="0"><sharedItems><s v="2025"/><s v="2026"/></sharedItems></cacheField>'
                  '<cacheField name="mes"><sharedItems/></cacheField>'
                  f'<cacheField name="concepto"><sharedItems>{items}</sharedItems></cacheField>'
                  '<cacheField name="cantidad"><sharedItems/></cacheField><cacheField name="calc" databaseField="0"/></cacheFields>')
    body = "".join(f'<r><x v="{y - 2025}"/><n v="{m}"/><x v="{c}"/>' + ("<m/>" if q is None else f'<n v="{q}"/>')
                   + ("<m/>" if extra_column else "") + "</r>" for y, m, c, q in rows)
    book, outer = io.BytesIO(), io.BytesIO()
    with zipfile.ZipFile(book, "w") as z:
        z.writestr("xl/pivotCache/pivotCacheDefinition1.xml", definition)
        z.writestr("xl/pivotCache/pivotCacheRecords1.xml", f'<?xml version="1.0"?><pivotCacheRecords>{body}</pivotCacheRecords>')
    with zipfile.ZipFile(outer, "w") as z:
        z.writestr("TD.xlsx", book.getvalue())
    return outer.getvalue()


class Lectura(unittest.TestCase):
    def test_suma_por_mes_y_concepto(self):
        raw = workbook([OIL[0], OIL_SHALE], [(2026, 10, 0, 1.5), (2026, 10, 0, 2), (2026, 10, 1, 1), (2025, 9, 0, 4), (2026, 10, 0, None)])
        self.assertEqual({k: dict(v) for k, v in read_workbook(raw).items()}, {"2026-10": {OIL[0]: 3.5, OIL_SHALE: 1}, "2025-09": {OIL[0]: 4}})

    def test_columnas_cambiadas_o_archivo_roto(self):
        for raw in (workbook([OIL[0]], [(2026, 10, 0, 1)], extra_column=True), workbook([OIL[0]], [(2026, 10, 7, 1)]), b"<html>"):
            with self.assertRaises(EnergiaError):
                read_workbook(raw)

    def test_total_sin_gasolina_ni_doble_conteo(self):
        row = build(months(), PUBLISHED)["2026-10"]
        self.assertEqual(row, {"petroleo_m3": 3_600_000, "petroleo_nc_m3": 2_500_000, "gas_mm3": 4_000_000, "gas_nc_mm3": 2_700_000})

    def test_rechaza_lo_que_no_cierra(self):
        def broken(change):
            data = months()
            change(data)
            with self.assertRaises(EnergiaError):
                build(data, PUBLISHED)
        broken(lambda d: d.clear())
        broken(lambda d: d.pop("2024-03"))
        broken(lambda d: d["2026-10"].pop(GAS[1]))
        broken(lambda d: d["2026-10"].update({OIL[0]: 20_000_000}))
        broken(lambda d: d["2026-10"].update({OIL_SHALE: 4_000_000}))
        broken(lambda d: d.update({"2026-11": dict(MONTH), "2026-12": dict(MONTH)}))


class Descarga(unittest.TestCase):
    def test_no_insiste_con_un_rechazo_y_si_con_una_falla(self):
        calls = []

        def opener(code):
            def call(*_, **__):
                calls.append(code)
                raise HTTPError(robot.URL, code, "", {}, None)
            return call
        for code, times in ((403, 1), (503, 3)):
            calls.clear()
            with self.assertRaises(EnergiaError):
                request("GET", opener=opener(code), wait=lambda _: None)
            self.assertEqual(len(calls), times)


class Decision(unittest.TestCase):
    def setUp(self):
        self.source = build(months(), PUBLISHED)
        self.existing = {p: {**r, "publicado": dt.date(2026, 11, 3)} for p, r in copy.deepcopy(self.source).items()}

    def test_primera_carga(self):
        result = plan(self.source, {}, PUBLISHED, TODAY)
        self.assertEqual((len(result["new"]), result["warnings"]), (94, []))

    def test_sin_cambios_no_agrega(self):
        self.assertEqual(plan(self.source, self.existing, PUBLISHED, TODAY), {"new": [], "warnings": []})

    def test_mes_nuevo_y_correccion(self):
        del self.existing["2026-10"]
        self.existing["2026-09"]["petroleo_m3"] -= 1000
        result = plan(self.source, self.existing, PUBLISHED, TODAY)
        self.assertEqual([r["periodo"].isoformat() for r in result["new"]], ["2026-09-01", "2026-10-01"])
        self.assertEqual(result["warnings"], [])

    def test_correccion_grande_o_sin_fecha_nueva_avisa(self):
        self.existing["2026-09"]["petroleo_m3"] //= 2
        self.assertEqual((lambda r: (r["new"], len(r["warnings"])))(plan(self.source, self.existing, PUBLISHED, TODAY)), ([], 1))
        self.existing["2026-09"].update(petroleo_m3=3_599_000, publicado=PUBLISHED)
        self.assertEqual((lambda r: (r["new"], len(r["warnings"])))(plan(self.source, self.existing, PUBLISHED, TODAY)), ([], 1))

    def test_avisa_si_no_hay_meses_nuevos(self):
        self.assertEqual(plan(self.source, self.existing, PUBLISHED, dt.date(2027, 1, 19))["warnings"], [])
        self.assertEqual(len(plan(self.source, self.existing, PUBLISHED, dt.date(2027, 1, 20))["warnings"]), 1)
        self.assertEqual(robot.month_end("2026-12"), dt.date(2026, 12, 31))

    def test_apagado_no_escribe(self):
        with mock.patch.dict(os.environ, {"EC021_AGRO_FOB_DB_DSN": "x"}, clear=True), self.assertRaisesRegex(EnergiaError, "apagado"):
            robot.run("commit")


if __name__ == "__main__":
    unittest.main()
