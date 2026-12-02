import unittest
from scripts.ec022_ejecutor_local import assert_lab

class LabBoundaryTests(unittest.TestCase):
    def test_only_named_loopback_lab(self):
        base='host=127.0.0.1 port=56491 dbname=ec022_rehearsal user=postgres'
        assert_lab(base)
        for dsn in (base+' hostaddr=192.0.2.1',base.replace('127.0.0.1','db.example.com'),base.replace('ec022_rehearsal','postgres'),base.replace('56491','5432'),base.replace('postgres','other')):
            with self.subTest(dsn=dsn),self.assertRaises(ValueError):assert_lab(dsn)

if __name__=='__main__':unittest.main()
