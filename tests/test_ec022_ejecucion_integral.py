import io
import json
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch
import scripts.ec022_ejecucion_integral as flow


class Response(io.BytesIO):
    def __enter__(self):return self
    def __exit__(self,*args):self.close()


class ExecutionTests(unittest.TestCase):
    def test_target_rejects_wrong_project_identity_or_tls(self):
        flow.target('host=db.fvyzacodrrmlxgzhneyt.supabase.co dbname=postgres user=ec022_ingest_login sslmode=verify-full',flow.WRITER)
        for value in ('host=localhost dbname=postgres user=ec022_ingest_login sslmode=verify-full','host=db.fvyzacodrrmlxgzhneyt.supabase.co dbname=postgres user=postgres sslmode=verify-full','host=db.fvyzacodrrmlxgzhneyt.supabase.co dbname=postgres user=ec022_ingest_login sslmode=require'):
            with self.subTest(value=value),self.assertRaises(ValueError):flow.target(value,flow.WRITER)

    def test_rest_requires_selected_value_and_rejects_excluded(self):
        row=('bcra_uva',date(2026,1,1),'a'*64,Decimal('100.5'),None)
        ok={'serie':'bcra_uva','periodo':'2026-01-01','huella':'a'*64,'valor':'100.5','unidad':'ARS/UVA','frecuencia':'diaria','moneda':'ARS','base':'2016-03-31=14.05 ARS','tipo':'nivel','ambito':'general'}
        def reply(request,timeout=0):
            return Response(json.dumps([ok] if 'bcra_uva' in request.full_url else []).encode())
        with patch.object(flow,'COUNTS',{'bcra_uva':1}),patch.object(flow,'EXCLUDED',('ripte_nominal',)),patch.object(flow,'urlopen',side_effect=reply):
            flow.verify_rest('https://fvyzacodrrmlxgzhneyt.supabase.co','sb_publishable_test', [row])
        def leaked(request,timeout=0):return Response(json.dumps([ok]).encode())
        with patch.object(flow,'COUNTS',{'bcra_uva':1}),patch.object(flow,'EXCLUDED',('ripte_nominal',)),patch.object(flow,'urlopen',side_effect=leaked),self.assertRaises(ValueError):
            flow.verify_rest('https://fvyzacodrrmlxgzhneyt.supabase.co','sb_publishable_test',[row])
    def test_service_or_secret_keys_are_rejected(self):
        self.assertTrue(flow.public_key('sb_publishable_test'))
        self.assertFalse(flow.public_key('sb_secret_test'))
        self.assertFalse(flow.public_key('x.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.x'))
        self.assertTrue(flow.public_key('x.eyJyb2xlIjoiYW5vbiJ9.x'))
