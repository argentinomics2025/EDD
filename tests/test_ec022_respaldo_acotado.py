import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.ec022_ingesta_selectiva import PROJECT, MIGRATIONS, backup_gate, digest_file


class ScopedRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.dir=Path(self.tmp.name); self.now=datetime(2026,12,1,12,tzinfo=timezone.utc)
        self.inventory_path=self.dir/'inventory.json'; self.report_path=self.dir/'report.json'; self.att_path=self.dir/'attestation.json'
        covers=['public_schema_acl','executor_memberships','ec021_definitions_acl','migration_history']
        state={k:['captured evidence'] for k in covers}
        state['public_schema_acl']={'owner':'owner','entries':[{'grantee':'existing','grantor':'owner','privilege_type':'USAGE','is_grantable':False}]}
        state_hash=hashlib.sha256(json.dumps(state,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
        self.inv={'version':1,'project_ref':PROJECT,'executor_role':'executor','captured_at':'2026-12-01T11:30:00Z','covers':covers,'shared_state':state,'shared_state_sha256':state_hash,'ec022_schemas':0,'ec022_relations':0,'ec022_functions':0,'ec022_roles':0}
        root=Path(__file__).resolve().parent.parent/'docs'/'ec022'/'migraciones_lab'
        added=[{'grantee':r,'grantor':'owner','privilege_type':'USAGE','is_grantable':False} for r in ('ec022_escritor_funcion','ec022_lector_aprobaciones')]
        after=state|{'migration_history':state['migration_history']+[n[:14] for n in MIGRATIONS], 'public_schema_acl':{'owner':'owner','entries':state['public_schema_acl']['entries']+added}}
        self.report={'project_ref':PROJECT,'shared_state_before_sha256':state_hash,'shared_state_after':after,'migrations':[{'name':n,'sha256':digest_file(root/n)} for n in MIGRATIONS]}
        for key in ('new_objects_only','migrations_transactional','temporary_permissions_restored','isolated_rollback_rehearsed','history_preserved','ec021_unchanged','independent_review'):self.report[key]=True
        self.att={'version':1,'project_ref':PROJECT,'backup_scope':'ec022_scoped','verified_at':'2026-12-01T11:59:00Z','restore_report':str(self.report_path)}

    def write(self):
        self.inventory_path.write_text(json.dumps(self.inv),encoding='utf8')
        self.att['inventory_sha256']=digest_file(self.inventory_path); self.report['inventory_sha256']=self.att['inventory_sha256']
        self.report_path.write_text(json.dumps(self.report),encoding='utf8');self.att['restore_report_sha256']=digest_file(self.report_path)
        self.att_path.write_text(json.dumps(self.att),encoding='utf8')

    def gate(self,**kwargs):return backup_gate(self.inventory_path,self.att_path,self.now,**kwargs)

    def test_valid_and_tampered_artifacts(self):
        self.write(); self.assertEqual(self.gate(),self.att['inventory_sha256'])
        self.inventory_path.write_text('{}',encoding='utf8')
        with self.assertRaises(ValueError):self.gate()
        self.write();self.report_path.write_text('{}',encoding='utf8')
        with self.assertRaises(ValueError):self.gate()

    def test_missing_controls_or_preexisting_objects_fail_closed(self):
        for field in ('new_objects_only','migrations_transactional','temporary_permissions_restored','isolated_rollback_rehearsed','history_preserved','ec021_unchanged','independent_review'):
            with self.subTest(field=field):
                self.report[field]=False;self.write()
                with self.assertRaises(ValueError):self.gate()
                self.report[field]=True
        for field in ('ec022_schemas','ec022_relations','ec022_functions','ec022_roles'):
            self.inv[field]=1;self.write()
            with self.subTest(field=field),self.assertRaises(ValueError):self.gate()
            self.inv[field]=0

    def test_changed_scope_state_migrations_or_project_rejected(self):
        valid_acl=self.report['shared_state_after']['public_schema_acl'];self.report['shared_state_after']['public_schema_acl']=['unexpected'];self.write()
        with self.assertRaises(ValueError):self.gate()
        self.report['shared_state_after']['public_schema_acl']=valid_acl
        self.report['shared_state_after']['migration_history']=['unexpected'];self.write()
        with self.assertRaises(ValueError):self.gate()
        self.report['shared_state_after']['migration_history']=self.inv['shared_state']['migration_history']+[n[:14] for n in MIGRATIONS]
        self.report['migrations'][0]['sha256']='0'*64;self.write()
        with self.assertRaises(ValueError):self.gate()
        self.report['migrations'][0]['sha256']=digest_file(Path(__file__).resolve().parent.parent/'docs'/'ec022'/'migraciones_lab'/MIGRATIONS[0])
        self.inv['shared_state']['public_schema_acl']=['changed'];self.write()
        with self.assertRaises(ValueError):self.gate()
        self.inv['project_ref']='other';self.write()
        with self.assertRaises(ValueError):self.gate()

    def test_stale_evidence_blocked_for_ingest_but_allows_rollback(self):
        self.inv['captured_at']='2026-11-29T11:30:00Z';self.att['verified_at']='2026-11-29T11:59:00Z';self.write()
        with self.assertRaises(ValueError):self.gate()
        self.assertEqual(self.gate(rollback=True),self.att['inventory_sha256'])

    def test_managed_membership_exception_is_exact(self):
        rows=[['postgres',name,'supabase_admin',True,False,False] for name in ('ec022_escritor_funcion','ec022_ingestor','ec022_lector_aprobaciones','ec022_validador')]
        self.report['shared_state_after']['executor_memberships']=self.inv['shared_state']['executor_memberships']+rows
        self.write();self.assertEqual(self.gate(),self.att['inventory_sha256'])
        self.report['shared_state_after']['executor_memberships'][-1][-1]=True
        self.write()
        with self.assertRaises(ValueError):self.gate()

    def test_only_two_bounded_public_grants_allowed(self):
        entries=self.report['shared_state_after']['public_schema_acl']['entries']
        entries[-1]['privilege_type']='CREATE';self.write()
        with self.assertRaises(ValueError):self.gate()
        entries[-1]['privilege_type']='USAGE';entries[-1]['is_grantable']=True;self.write()
        with self.assertRaises(ValueError):self.gate()
        entries[-1]['is_grantable']=False;entries[-1]['grantor']='unexpected';self.write()
        with self.assertRaises(ValueError):self.gate()
        entries[-1]['grantor']='owner';entries[0]['privilege_type']='CREATE';self.write()
        with self.assertRaises(ValueError):self.gate()

    def test_full_backup_path_remains_available(self):
        backup=self.dir/'full.dump';backup.write_bytes(b'dump');report=self.dir/'full.json';report.write_bytes(b'report')
        att={'project_ref':PROJECT,'backup_scope':'full_database','restored_independently':True,'verified_schema_roles_and_data':True,'verified_at':'2026-12-01T11:59:00Z','backup_sha256':digest_file(backup),'restore_report':str(report),'restore_report_sha256':digest_file(report)}
        self.att_path.write_text(json.dumps(att),encoding='utf8')
        with patch('scripts.ec022_ingesta_selectiva.subprocess.run') as p:
            p.return_value.returncode=0;self.assertEqual(backup_gate(backup,self.att_path,self.now),att['backup_sha256'])


if __name__=='__main__':unittest.main()
