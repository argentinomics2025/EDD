import copy
import datetime as dt
import json
import os
import unittest
from unittest import mock
from urllib.error import HTTPError

from scripts import ec044_agro_precios as robot
from scripts.ec044_agro_precios import AgroError, GRANOS, build_row, fetch_fob, parse_fas, parse_fob, plan

TODAY = dt.date(2026, 12, 23)
D22, D21 = dt.date(2026, 12, 22), dt.date(2026, 12, 21)
ROW22 = ["22/12/2026", "323428", "280200", "364696", "312224", "290287", "572009", "597702", "1388260", "1871677"]
ROW21 = ["21/12/2026", "320449", "283066", "364696", "312224", "290287", "581998", "597702", "1389507", "1871677"]
USD = {"soja": 478, "maiz": 204, "trigo": 232, "girasol": 542, "sorgo": 215, "cebada": 258}


def page(*rows):
    return f"""<input type="hidden" name="W0031GridContainerDataV" value='{json.dumps(rows)}'/>"""


def post(code, price, start, end, day=D22, circular="2126"):
    return {"fecha": day.isoformat(), "circular": circular, "posicion": code, "precio": price,
            "añoDesde": start[0], "mesDesde": start[1], "añoHasta": end[0], "mesHasta": end[1]}


def payload(day=D22):
    month = (day.year, day.month)
    return {"posts": [post(code, USD[g], month, month, day) for g, (_, code) in GRANOS.items()]
            + [post("10059010120A", 213, month, month, day)]}


def fas(*rows):
    return parse_fas(page(*rows), TODAY)


class Lectura(unittest.TestCase):
    def test_cada_grano_en_su_columna(self):
        self.assertEqual(fas(ROW22, ROW21)[D22], {"soja": 572009, "maiz": 280200, "trigo": 323428,
                                                  "girasol": 597702, "sorgo": 290287, "cebada": 364696})

    def test_fas_roto_se_rechaza(self):
        for html in ("", "<html>503</html>", page(), page(ROW22[:9]), page(ROW22, ROW22),
                     page(["24/12/2026", *ROW22[1:]]), page(["20/12/2026", *ROW22[1:]]),
                     page([*ROW22[:6], "0", *ROW22[7:]]), page([*ROW22[:6], "", *ROW22[7:]])):
            with self.assertRaises(AgroError):
                parse_fas(html, TODAY)

    def test_fob_toma_el_maiz_correcto(self):
        self.assertEqual(parse_fob(payload(), D22), {"values": USD, "circular": 2126})

    def test_fob_sin_publicar(self):
        self.assertIsNone(parse_fob([], D22))
        self.assertIsNone(parse_fob({"posts": []}, D22))

    def test_fob_fin_de_mes_usa_el_mes_siguiente(self):
        day = dt.date(2026, 11, 30)
        posts = [post(code, USD[g], (2026, 12), (2026, 12), day) for g, (_, code) in GRANOS.items()]
        posts.append(post("12019000190C", 442, (2027, 5), (2027, 11), day))
        self.assertEqual(parse_fob({"posts": posts}, day)["values"]["soja"], 478)

    def test_fob_incompleto_o_raro_se_rechaza(self):
        changes = [lambda p: p.pop(0), lambda p: p.append(copy.deepcopy(p[0])), lambda p: p[0].update(precio=None),
                   lambda p: p[0].update(precio=5), lambda p: p[0].update(precio=478.5), lambda p: p[0].update(circular="2125"),
                   lambda p: p[0].update(fecha="2026-12-21"), lambda p: p[0].pop("mesDesde")]
        for change in changes:
            data = payload()
            change(data["posts"])
            with self.assertRaises(AgroError):
                parse_fob(data, D22)

    def test_reintenta_cuando_la_fuente_rechaza(self):
        answers = iter(["Error: Too Many Requests", json.dumps(payload())])
        self.assertIn("posts", fetch_fob(D22, get=lambda url: next(answers), wait=lambda s: None))
        with self.assertRaises(AgroError):
            fetch_fob(D22, get=lambda url: "Error: Too Many Requests", wait=lambda s: None)

    def test_reintenta_fallas_pasajeras_y_no_los_rechazos(self):
        for code, attempts in ((503, 3), (403, 1)):
            opener = mock.Mock(side_effect=lambda *a, **k: (_ for _ in ()).throw(HTTPError("x", code, "", {}, None)))
            with self.assertRaisesRegex(AgroError, f"dinem.magyp.gob.ar respondió {code}"):
                robot.fetch(robot.FAS_URL, opener=opener, wait=lambda s: None)
            self.assertEqual(opener.call_count, attempts)


class Decision(unittest.TestCase):
    def fob(self, day):
        return parse_fob(payload(day), day)

    def saved(self, day=D21, row=ROW21):
        return {day: build_row(day, fas(row)[day], self.fob(day))}

    def test_guarda_solo_lo_que_falta(self):
        result = plan(fas(ROW22, ROW21), self.saved(), TODAY, self.fob)
        self.assertEqual([r["fecha"] for r in result["new"]], [D22])
        self.assertEqual(result["warnings"], [])

    def test_segunda_corrida_no_hace_nada(self):
        existing = {**self.saved(), **self.saved(D22, ROW22)}
        self.assertEqual(plan(fas(ROW22, ROW21), existing, TODAY, self.fob), {"new": [], "warnings": []})

    def test_correccion_de_la_fuente_avisa_y_no_pisa(self):
        existing = self.saved()
        existing[D21]["soja_ars"] = 570000
        result = plan(fas(ROW21), existing, TODAY, self.fob)
        self.assertEqual(result["new"], [])
        self.assertIn("corrigió soja", result["warnings"][0])

    def test_digito_de_menos_no_entra(self):
        bad = [*ROW22[:6], "57200", *ROW22[7:]]
        result = plan(fas(bad, ROW21), self.saved(), TODAY, self.fob)
        self.assertEqual(result["new"], [])
        self.assertIn("Salto absurdo", result["warnings"][0])

    def test_un_dia_con_error_no_frena_a_los_demas(self):
        def read(day):
            if day == D21:
                raise AgroError("roto")
            return self.fob(day)
        result = plan(fas(ROW22, ROW21), {}, TODAY, read)
        self.assertEqual([r["fecha"] for r in result["new"]], [D22])
        self.assertEqual(len(result["warnings"]), 1)

    def test_fob_pendiente_espera_y_despues_avisa(self):
        self.assertEqual(plan(fas(ROW22), {}, TODAY, lambda day: None), {"new": [], "warnings": []})
        late = plan(fas(ROW22), {}, dt.date(2026, 12, 28), lambda day: None)
        self.assertIn("Sigue sin FOB", late["warnings"][0])

    def test_fuente_detenida_avisa(self):
        result = plan(fas(ROW21), self.saved(), dt.date(2026, 12, 30), self.fob)
        self.assertIn("Sin publicaciones nuevas", result["warnings"][0])


class Seguridad(unittest.TestCase):
    def test_sin_interruptor_no_escribe_ni_lee_la_fuente(self):
        with mock.patch.dict(os.environ, {"EC021_AGRO_FOB_DB_DSN": "x"}, clear=True), \
                mock.patch.object(robot, "fetch", side_effect=AssertionError("no debía leer")):
            with self.assertRaisesRegex(AgroError, "interruptor"):
                robot.run("commit")

    def test_solo_agrega(self):
        with open(robot.__file__, encoding="utf-8") as file:
            source = file.read().upper()
        for word in ("UPDATE ", "DELETE ", "TRUNCATE", "DROP ", "ON CONFLICT"):
            self.assertNotIn(word, source)


if __name__ == "__main__":
    unittest.main()
