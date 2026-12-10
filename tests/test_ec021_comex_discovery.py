import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import ec021_comex_latest_link as discovery
from ec021_comex_latest_link import candidates,download,read_values,NoRedirect,MAGIC

class _Resp:
    def __init__(self,url,body): self.url,self.body=url,body
    def __enter__(self): return self
    def __exit__(self,*a): return False
    def geturl(self): return self.url
    def read(self,n): return self.body[:n]

class _Opener:
    def __init__(self,body): self.body=body
    def open(self,req,timeout=None): return _Resp(req.full_url,self.body)

class DiscoveryTests(unittest.TestCase):
    def test_bounded_dates(self):
        a=candidates("2026-11")
        self.assertEqual(len(a),11)
        self.assertEqual(a[0],"https://www.indec.gob.ar/ftp/cuadros/economia/ica_cuadros_19_11_26.xls")
        self.assertEqual(len(set(a)),11)
    def test_official_calendar_day_first(self):
        a=candidates("2026-12")
        self.assertEqual(a[0],"https://www.indec.gob.ar/ftp/cuadros/economia/ica_cuadros_18_12_26.xls")
        self.assertEqual(len(a),11)
        self.assertEqual(len(set(a)),11)
    def test_html_placeholder_is_not_published(self):
        url="https://www.indec.gob.ar/ftp/cuadros/economia/ica_cuadros_19_12_26.xls"
        self.assertIsNone(download(url,_Opener(b"<!DOCTYPE html><html>no encontrado</html>")))
    def test_empty_or_oversized_still_fails(self):
        url="https://www.indec.gob.ar/ftp/cuadros/economia/ica_cuadros_19_12_26.xls"
        with self.assertRaises(ValueError):
            download(url,_Opener(b""))
        with self.assertRaises(ValueError):
            download(url,_Opener(MAGIC+b"0"*discovery.LIMIT))
    def test_real_xls_magic_is_returned(self):
        url="https://www.indec.gob.ar/ftp/cuadros/economia/ica_cuadros_18_12_26.xls"
        self.assertEqual(download(url,_Opener(MAGIC+b"x")),MAGIC+b"x")
    def test_inspect_skips_html_candidates(self):
        seen=[]
        def fake_download(url):
            seen.append(url)
            return None
        old=discovery.download
        discovery.download=fake_download
        try:
            with self.assertRaises(ValueError):
                discovery.inspect("2026-12")
        finally:
            discovery.download=old
        self.assertEqual(len(seen),11)
    def test_invalid_release(self):
        for value in ["2026-13","2025-00","2026-11-11","foo"]:
            with self.assertRaises(ValueError):
                candidates(value)
    def test_reject_other_host(self):
        with self.assertRaises(ValueError):
            download("https://example.com/ica_cuadros_19_11_26.xls")
    def test_unexpected_workbook(self):
        with self.assertRaises(Exception):
            read_values(b"not an xls","2026-10")

if __name__=="__main__":unittest.main()
