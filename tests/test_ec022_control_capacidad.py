import unittest
from datetime import datetime,timezone
from scripts.ec022_control_capacidad import assess

class CapacityTests(unittest.TestCase):
    def setUp(self):self.now=datetime(2026,12,1,tzinfo=timezone.utc)
    def test_shared_growth_warns(self):
        r=assess(390_000_000,500_000_000,40_000_000,1,'2026-11-30T23:00:00Z',self.now)
        self.assertTrue(r['warning']);self.assertFalse(r['stop'])
    def test_reserve_blocks(self):
        self.assertTrue(assess(410_000_000,500_000_000,0,45_000_000,'2026-12-01T00:00:00Z',self.now)['stop'])
    def test_stale_or_missing_budget_is_rejected(self):
        with self.assertRaises(ValueError):assess(1,0,0,0,'2026-12-01T00:00:00Z',self.now)
        with self.assertRaises(ValueError):assess(1,500,0,0,'2026-11-01T00:00:00Z',self.now)
