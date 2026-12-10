import os
import hashlib
import json
import sys
import tempfile
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
from scripts.ec022_etapas_productivas import migration_files,require_authorization,same_before
from scripts.ec022_ingesta_selectiva import PROJECT,MIGRATIONS,backup_gate
from scripts.ec022_evidencia_etapas import main as evidence_main

class StagedGuardTests(unittest.TestCase):
    def test_disabled_unless_both_controls_present(self):
        for value,apply in (('',False),('',True),('1',False),('no',True)):
            with self.subTest(value=value,apply=apply),patch.dict(os.environ,{'EC022_PRODUCTIVO_HABILITADO':value}),self.assertRaises(PermissionError):require_authorization(apply)
        with patch.dict(os.environ,{'EC022_PRODUCTIVO_HABILITADO':'1'}):require_authorization(True)

    def test_migrations_frozen_and_preflight_must_match(self):
        self.assertEqual(len(migration_files()),5)
        inventory={'project_ref':'p','executor_role':'postgres','executor_attributes':[True],'ec022_counts':{'schemas':0,'roles':0,'functions':0,'relations':0},'public_schema_acl':{'entries':['x']},'memberships':['x'],'migration_history':['x'],'ec021':{'relations':['x']}}
        same_before(inventory,inventory)
        changed=inventory|{'memberships':['other']}
        with self.assertRaises(ValueError):same_before(inventory,changed)
        changed=inventory|{'ec022_counts':{'schemas':1,'roles':0,'functions':0,'relations':0}}
        with self.assertRaises(ValueError):same_before(changed,changed)

    def test_documentary_review_builds_compatible_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);now=datetime.now(timezone.utc).isoformat()
            acl={'owner':'postgres','entries':[{'grantee':'PUBLIC','grantor':'postgres','privilege_type':'USAGE','is_grantable':False}]}
            before={'project_ref':PROJECT,'captured_at':now,'executor_role':'postgres','ec022_counts':dict.fromkeys(('schemas','relations','functions','roles'),0),'ec021':{'relations':['synthetic']},'memberships':['synthetic'],'migration_history':['1'],'public_schema_acl':acl}
            after=json.loads(json.dumps(before));after['migration_history'] += [x[:14] for x in MIGRATIONS]
            after['public_schema_acl']['entries'] += [{'grantee':x,'grantor':'postgres','privilege_type':'USAGE','is_grantable':False} for x in ('ec022_escritor_funcion','ec022_lector_aprobaciones')]
            payloads={'base':before,'migration':{'stage':'migrate','after':after},'lab':{'scope':'isolated-postgresql-only','revisions_preserved':27064,'rollback_subset':{'revoked':2}}}
            for name,value in payloads.items():(p/name).write_text(json.dumps(value),encoding='utf8')
            digest=lambda name:hashlib.sha256((p/name).read_bytes()).hexdigest()
            review={'reviewed_by':'fixture','reviewed_at':now,'confirmed':True,'baseline_sha256':digest('base'),'migration_sha256':digest('migration'),'lab_sha256':digest('lab')}
            (p/'review').write_text(json.dumps(review),encoding='utf8')
            args=['evidence','--baseline',str(p/'base'),'--migration-report',str(p/'migration'),'--lab-report',str(p/'lab'),'--review',str(p/'review'),'--destination',str(p/'out')]
            with patch.object(sys,'argv',args):evidence_main()
            self.assertEqual(backup_gate(p/'out/inventario_acotado.json',p/'out/atestacion_acotada.json'),hashlib.sha256((p/'out/inventario_acotado.json').read_bytes()).hexdigest())

if __name__=='__main__':unittest.main()
