import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.ec022_archivar_fuentes import archive

class SourceArchiveTests(unittest.TestCase):
    def test_records_changed_source_without_overwriting_baseline(self):
        with tempfile.TemporaryDirectory() as parent:
            base=Path(parent)/'old';base.mkdir();(base/'source.csv').write_bytes(b'old')
            output=Path(parent)/'new'
            def fake_manifest(kind,raw,at):
                return {'source_url':'https://www.indec.gob.ar/source.csv','source_sha256':hashlib.sha256(raw).hexdigest(),'observations':[{}]}
            with patch('scripts.ec022_archivar_fuentes.SOURCES',{'ipc':('source.csv','https://www.indec.gob.ar/source.csv')}),patch('scripts.ec022_archivar_fuentes.manifest',side_effect=fake_manifest):
                result=archive(output,base,reader=lambda url:b'new')
            self.assertFalse(result['ipc']['same_as_prior'])
            self.assertEqual((base/'source.csv').read_bytes(),b'old')
            self.assertEqual((output/'source.csv').read_bytes(),b'new')
