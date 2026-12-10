import tempfile
import unittest
from datetime import date,datetime,timezone
from decimal import Decimal
from pathlib import Path
from scripts.ec022_manifiestos_compactos import build,verify_batch


class ManifestTests(unittest.TestCase):
    def test_determinism_repeated_and_changed_values(self):
        row=('uva',date(2020,1,1),'a'*64,Decimal('1.00'),'https://api.bcra.gob.ar/1',datetime(2020,1,2,tzinfo=timezone.utc),None)
        with tempfile.TemporaryDirectory() as root:
            files={'a'*64:'source/raw'};one=build(root,[[row]],files,'f'*64)
            self.assertEqual(one,build(root,[[row]],files,'f'*64))
            verify_batch(one[0][1],[row],'f'*64,'source/raw')
            changed=list(row);changed[3]=Decimal('2')
            with self.assertRaises(ValueError):verify_batch(one[0][1],[tuple(changed)],'f'*64,'source/raw')
            one[0][1].write_bytes(b'tampered')
            with self.assertRaises(ValueError):verify_batch(one[0][1],[row],'f'*64,'source/raw')
