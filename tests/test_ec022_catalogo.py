import unittest
from scripts.ec022_catalogo import load_catalog,validate_series

class CatalogTests(unittest.TestCase):
    def test_catalog_has_distinct_uva_and_aggregate_scopes(self):
        rows={r['serie']:r for r in load_catalog()}
        self.assertEqual(rows['bcra_hipotecarios_uva_monto_miles_ars']['ambito'],'hipotecario_uva')
        self.assertEqual(rows['bcra_monto_otorgado_hipotecario']['ambito'],'hipotecario_agregado')
        self.assertEqual(rows['bcra_cer']['base'],'2002-02-02=1')
    def test_missing_catalog_series_fails(self):
        with self.assertRaises(ValueError): validate_series(load_catalog(),[{'observations':[{'series':'missing'}]}])
