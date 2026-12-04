import hashlib
import json
import unittest
from scripts.ec022_cargar_laboratorio import check_api

class ApiProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.raw=json.dumps({'status':200,'results':[{'idVariable':31,'detalle':[{'fecha':'2020-01-01','valor':14.05}]}]}).encode()
        self.batch={'source_url':'https://api.bcra.gob.ar/estadisticas/v4.0/Monetarias/31?Offset=0',
                    'source_sha256':hashlib.sha256(self.raw).hexdigest(),'retrieved_at':'2020-01-02T00:00:00Z',
                    'publication_date':None,'observations':[{'series':'bcra_uva','period':'2020-01-01','value':'14.05'}]}
    def test_verified_page_yields_single_row(self):
        self.assertEqual(len(check_api(self.raw,self.batch)),1)
    def test_refuses_changed_observation(self):
        self.batch['observations'][0]['value']='99'
        with self.assertRaises(ValueError):check_api(self.raw,self.batch)
    def test_refuses_wrong_api_variable(self):
        self.batch['source_url']=self.batch['source_url'].replace('/31?','/30?')
        with self.assertRaises(ValueError):check_api(self.raw,self.batch)
