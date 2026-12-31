import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from tests.ec022_rest_fuentes_reales import fixture_provenance

class FixtureProvenanceTests(unittest.TestCase):
    def test_actual_powershell_global_replacement_changes_source_base_and_definition(self):
        template=(Path(__file__).parent/'ec022_almacenamiento_aislado.sql').read_text(encoding='utf8')
        series='ec022_test_275118da32e7'
        generated=template.replace("'test'","'"+series+"'")
        expected="values ('{0}','{0}','monthly','index',null,'{0}','{0}')".format(series)
        self.assertIn(expected,generated)
        self.assertIn('.Replace("\'test\'","\'$testSeries\'")',(Path(__file__).parents[1]/'scripts/ec022_roles_continuar.ps1').read_text(encoding='utf8'))
    def test_original_global_replace_for_every_generated_identifier(self):
        for series in ('ec022_test_275118da32e7','ec022_test_abcdef012345','test'):
            values=[series,series,'monthly','index',None,series,series,None,None,True,date(2020,1,1),'b'*64,Decimal(101),'https://example.test']
            self.assertTrue(fixture_provenance(*values))
            for pos,wrong in [(1,'real'),(2,'diaria'),(5,'other'),(6,'other'),(11,'f'*64),(12,Decimal(999)),(13,'https://other.test')]:
                changed=values.copy();changed[pos]=wrong;self.assertFalse(fixture_provenance(*changed))
    def test_name_alone_does_not_authorize_revocation(self):
        name='ec022_test_275118da32e7'
        self.assertFalse(fixture_provenance(name,name,'monthly','index',None,name,name,None,None,True,date(2021,1,1),'b'*64,Decimal(101),'https://example.test'))
