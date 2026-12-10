import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs,urlparse
from scripts.ec022_archivar_bcra import archive

def reader(url):
    params=parse_qs(urlparse(url).query)
    if 'IdVariable' in params:
        ident=int(params['IdVariable'][0])
        result=[{'idVariable':ident,'descripcion':'Coeficiente de estabilizacion' if ident==30 else 'Unidad adquisitivo',
                 'primerFechaInformada':'2020-01-01','ultFechaInformada':'2020-01-03'}]
    else:
        ident=int(urlparse(url).path.rsplit('/',1)[-1])
        result=[{'idVariable':ident,'detalle':[{'fecha':f'2020-01-0{i}','valor':i} for i in (1,2,3)]}]
    return json.dumps({'status':200,'results':result}).encode(),'2020-01-04T12:00:00+00:00'

class ArchiveTests(unittest.TestCase):
    def test_preserves_exact_page_and_timestamp(self):
        with tempfile.TemporaryDirectory() as parent:
            folder=Path(parent)/'new'
            out=archive(folder,reader,today=date(2020,1,4))
            self.assertEqual(out['bcra_cer']['count'],3)
            manifest=json.loads((folder/'bcra_cer_00000.manifest.json').read_text(encoding='utf8'))
            self.assertEqual(manifest['retrieved_at'],'2020-01-04T12:00:00+00:00')
            self.assertTrue((folder/'bcra_cer_00000.json').exists())
            with self.assertRaises(FileExistsError):archive(folder,reader,today=date(2020,1,4))

    def test_fails_on_duplicate_day(self):
        def duplicate(url):
            raw,at=reader(url)
            if 'IdVariable' not in parse_qs(urlparse(url).query):
                p=json.loads(raw);p['results'][0]['detalle'][1]['fecha']='2020-01-01';raw=json.dumps(p).encode()
            return raw,at
        with tempfile.TemporaryDirectory() as parent:
            with self.assertRaises(ValueError):archive(Path(parent)/'new',duplicate,today=date(2020,1,4))
