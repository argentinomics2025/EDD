import unittest
from scripts.ec100_boletin_retenciones import matches


def item(aviso, title, day="20261229"):
    return f'<a href="/detalleAviso/primera/{aviso}/{day}" class="x"><div>{title}</div></a>'


class Retenciones(unittest.TestCase):
    def test_marca_derechos_de_exportacion(self):
        page = item(1, "PODER EJECUTIVO Decreto 1600/2026 DECTO - Derechos de exportación. Modificación.")
        self.assertEqual([m["id"] for m in matches(page)], ["1"])

    def test_marca_el_decreto_423(self):
        for t in ("Decreto Nº 423/2026. Modificación.", "Decreto 423/2026 Modificación", "decreto N° 423 / 2026"):
            self.assertEqual(len(matches(item(2, t))), 1, t)

    def test_ignora_titulos_comunes(self):
        page = item(3, "Decreto 1546/2026 DECTO-2026-1546-APN-PTE - Disposiciones.") + item(4, "TRATADOS Ley 27830 Aprobación.")
        self.assertEqual(matches(page), [])

    def test_no_repite_el_mismo_aviso(self):
        page = item(5, "Exportaciones. Régimen") + item(5, "Exportaciones. Régimen")
        self.assertEqual(len(matches(page)), 1)

    def test_fecha_y_url(self):
        m = matches(item(6, "Exportaciones", "20270105"))[0]
        self.assertEqual(m["fecha"], "2027-01-05")
        self.assertTrue(m["url"].endswith("/detalleAviso/primera/6/20270105"))


if __name__ == "__main__":
    unittest.main()
