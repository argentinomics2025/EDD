import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from scripts.ec022_archivo_cas import archive
from scripts.ec022_paquete_respaldo import create

class PackageTests(unittest.TestCase):
    def test_package_integrity_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            r=Path(root);src=r/'source';src.mkdir();(src/'raw').write_bytes(b'original')
            cas=r/'cas';manifest=archive(cas,[src])['manifest'];proofs=r/'proofs';proofs.mkdir()
            for i in range(48):
                blob=gzip.compress(json.dumps({'version':'ec022-procedencia-v1','archivo_manifiesto':manifest,'n':i}).encode(),mtime=0)
                (proofs/(hashlib.sha256(blob).hexdigest()+'.json.gz')).write_bytes(blob)
            backup=r/'db.dump';backup.write_bytes(b'backup');migration=r/'migration.sql';migration.write_text('select 1')
            output=r/'backup.zip';result=create(cas,manifest,proofs,backup,[migration],output)
            self.assertEqual(hashlib.sha256(output.read_bytes()).hexdigest(),result['sha256']);self.assertFalse(result['independent_copy_verified'])
            with self.assertRaises(ValueError):create(cas,manifest,proofs,backup,[migration],output)
