import unittest
from scripts.ec028_bond_series_audit import get_json, summarize, latest, run, ID_RE


class Resp:
    def __init__(self, payload, size=10):
        self._p, self.content = payload, b"x" * size
    def raise_for_status(self): pass
    def json(self): return self._p


class FakeHttp:
    def __init__(self):
        self.urls = []
    def get(self, url, params=None, timeout=None, headers=None):
        self.urls.append(url)
        if "/search/" in url:
            return Resp({"data": [{"field": {"id": "a_1", "title": "T", "units": "USD", "time_index_end": "2026-12-08"},
                                    "dataset": {"title": "D", "license": "CC BY 4.0", "source": "S", "publisher": {"name": "P"}}}]})
        return Resp({"data": [["2026-12-08", 1.0]]})


class AuditTests(unittest.TestCase):
    def test_rejects_other_host(self):
        with self.assertRaises(ValueError):
            get_json("https://example.com/x", {}, http=FakeHttp())
    def test_rejects_http_scheme(self):
        with self.assertRaises(ValueError):
            get_json("http://apis.datos.gob.ar/x", {}, http=FakeHttp())
    def test_rejects_oversized(self):
        class Big(FakeHttp):
            def get(self, *a, **k): return Resp({}, size=3_000_000)
        with self.assertRaises(ValueError):
            get_json("https://apis.datos.gob.ar/x", {}, http=Big())
    def test_summarize_is_defensive(self):
        self.assertEqual(summarize({})["id"], None)
        self.assertEqual(summarize({"field": {"id": "z"}})["id"], "z")
    def test_series_id_validated(self):
        with self.assertRaises(ValueError):
            latest("a b; drop", http=FakeHttp())
        self.assertTrue(ID_RE.fullmatch("179.1_PARY_COTIZION_0_0_15"))
    def test_run_is_read_only_and_never_embi(self):
        fake = FakeHttp()
        out = run(http=fake)
        self.assertFalse(out["writes_to_supabase"])
        self.assertTrue(all(u.startswith("https://apis.datos.gob.ar/") for u in fake.urls))
        self.assertGreaterEqual(out["series_found"], 2)
        by_id = {x["id"]: x for x in out["series"]}
        self.assertEqual(by_id["a_1"]["license"], "CC BY 4.0")


if __name__ == "__main__":
    unittest.main()
