import tempfile
import unittest
from pathlib import Path
from scripts.ec022_archivo_cas import archive,verify,restore


class ArchiveTests(unittest.TestCase):
    def test_exact_bytes_dedup_repeat_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);source=root/'source';source.mkdir()
            (source/'a').write_bytes(b'abc'*100);(source/'b').write_bytes(b'abc'*100)
            dest=root/'archive';result=archive(dest,[source]);self.assertEqual(result['objects'],1)
            self.assertEqual(result,archive(dest,[source]));self.assertEqual(verify(dest,result['manifest'])['verified_files'],2)
            out=root/'restored';self.assertEqual(restore(dest,result['manifest'],out)['restored_files'],2)
            self.assertEqual((out/'source/a').read_bytes(),(source/'a').read_bytes())
            with self.assertRaises(ValueError):restore(dest,result['manifest'],out)
            next((dest/'objects').iterdir()).write_bytes(b'bad')
            with self.assertRaises((ValueError,OSError,EOFError)):verify(dest,result['manifest'])
    def test_refuses_nested_archive(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):archive(Path(root)/'child',[root])
