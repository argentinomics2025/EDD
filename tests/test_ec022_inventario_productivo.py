import copy
import unittest
from scripts.ec022_inventario_productivo import target,compare
from scripts.ec022_ingesta_selectiva import PROJECT,MIGRATIONS
from scripts.ec022_ejecucion_integral import target as execution_target

class ProductionTargetTests(unittest.TestCase):
    def test_only_authorized_tls_target(self):
        good='host=db.fvyzacodrrmlxgzhneyt.supabase.co dbname=postgres user=postgres sslmode=verify-full'
        target(good)
        for bad in (good+' hostaddr=192.0.2.1',good+' port=5433',good.replace('verify-full','require'),good.replace('postgres','other',1),good.replace('db.fvyzacodrrmlxgzhneyt.supabase.co','localhost')):
            with self.subTest(bad=bad),self.assertRaises(ValueError):target(bad)
    def test_writer_rejects_host_override(self):
        good='host=db.fvyzacodrrmlxgzhneyt.supabase.co dbname=postgres user=ec022_ingest_login sslmode=verify-full'
        execution_target(good,'ec022_ingest_login')
        with self.assertRaises(ValueError):execution_target(good+' hostaddr=192.0.2.1','ec022_ingest_login')

    def test_real_comparison_rejects_changes(self):
        before={'project_ref':PROJECT,'executor_role':'postgres','ec022_counts':dict.fromkeys(('schemas','relations','functions','roles'),0),'ec021':{'relations':['existing']},'memberships':['existing'],'migration_history':['1'],'public_schema_acl':{'owner':'postgres','entries':[{'grantee':'PUBLIC','grantor':'postgres','privilege_type':'USAGE','is_grantable':False}]}}
        after=copy.deepcopy(before);after['migration_history'] += [n[:14] for n in MIGRATIONS]
        after['public_schema_acl']['entries'] += [{'grantee':r,'grantor':'postgres','privilege_type':'USAGE','is_grantable':False} for r in ('ec022_lector_aprobaciones','ec022_escritor_funcion')]
        self.assertFalse(compare(before,after)['independent_review'])
        managed=copy.deepcopy(after)
        managed['memberships'] += [['postgres',name,'supabase_admin',True,False,False] for name in ('ec022_escritor_funcion','ec022_ingestor','ec022_lector_aprobaciones','ec022_validador')]
        self.assertEqual(compare(before,managed)['managed_memberships'],'managed_admin_grants')
        managed['memberships'][-1][-1]=True
        with self.assertRaises(ValueError):compare(before,managed)
        managed['memberships'][-1][-1]=False
        logins=[['postgres',name,'supabase_admin',True,False,False] for name in ('ec022_ingest_login','ec022_publish_login')]
        managed['memberships'] += logins
        self.assertEqual(compare(before,managed)['managed_memberships'],'managed_admin_grants_with_logins')
        managed['memberships'][0]=['unexpected']
        with self.assertRaises(ValueError):compare(before,managed)
        for field in ('ec021','memberships','migration_history'):
            changed=copy.deepcopy(after);changed[field]=[]
            with self.subTest(field=field),self.assertRaises(ValueError):compare(before,changed)
        changed=copy.deepcopy(after);changed['public_schema_acl']['entries'][-1]['privilege_type']='CREATE'
        with self.assertRaises(ValueError):compare(before,changed)

if __name__=='__main__':unittest.main()
