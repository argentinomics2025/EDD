import unittest
from datetime import date,datetime,timezone
from decimal import Decimal
from scripts.ec022_normalizar_candidatos import observation_key,plan


class NormalizeTests(unittest.TestCase):
    def row(self, value='1.00',digest='a'*64,published=None):
        return ('serie',date(2020,1,1),digest,Decimal(value),'https://example.org',datetime(2020,1,2,tzinfo=timezone.utc),published)
    def test_decimal_representation_does_not_create_revision(self):
        self.assertEqual(observation_key('s',date(2020,1,1),Decimal('1.00'),None),observation_key('s',date(2020,1,1),Decimal('1'),None))
        self.assertEqual(len(plan([[self.row(),self.row('1',digest='b'*64)]])['revisions']),1)
    def test_value_and_publication_change_are_preserved(self):
        result=plan([[self.row(),self.row('2',digest='b'*64),self.row('1',digest='c'*64,published=date(2020,2,1))]])
        self.assertEqual((len(result['periods']),len(result['revisions']),len(result['downloads'])),(1,3,3))
    def test_non_finite_is_rejected(self):
        with self.assertRaises(ValueError): plan([[self.row('NaN')]])
    def test_first_source_is_preserved(self):
        result=plan([[self.row(),self.row('1',digest='b'*64)]])
        self.assertEqual(next(iter(result['first_sources'].values()))[0],'a'*64)
