import unittest
import hashlib
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone
from scripts.ec022_ingesta_selectiva import guard,backup_gate,PROJECT
from scripts.ec022_seleccion_productiva import COUNTS

class SelectiveGuardTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,1,12,tzinfo=timezone.utc)
        self.metrics={'project_ref':PROJECT,'measured_at':'2026-12-01T11:59:00Z','github_actions_billing_limit_usd':0,'github_billing_block':True,'incremental_cost_usd':0,'dashboard_db_bytes':364_000_000,'db_baseline_bytes':349_000_000,'db_quota_bytes':500_000_000,'egress_bytes':539_000_000,'egress_quota_bytes':5_000_000_000,'batch_estimate_bytes':1_000_000,'shared_growth_90d_bytes':0,'egress_growth_to_cycle_end_bytes':0}
    def test_shared_growth_and_warning(self):
        r=guard(self.metrics,385_000_000,self.now)
        self.assertEqual(r['db_conservative_bytes'],400_000_000);self.assertTrue(r['warning'])
        with self.assertRaises(ValueError):guard(self.metrics,410_000_000,self.now)
    def test_egress_budget_and_staleness_block(self):
        for update in ({'egress_bytes':4_500_000_000},{'egress_growth_to_cycle_end_bytes':4_000_000_000},{'shared_growth_90d_bytes':100_000_000},{'github_billing_block':False},{'incremental_cost_usd':1},{'measured_at':'2026-12-01T11:00:00Z'},{'project_ref':'other'},{'db_quota_bytes':600_000_000}):
            m=self.metrics|update
            with self.subTest(update=update),self.assertRaises(ValueError):guard(m,349_000_000,self.now)
    def test_exact_allowed_scope(self):
        self.assertEqual((len(COUNTS),sum(COUNTS.values())),(12,27064))
        for name in ('ripte_nominal','bcra_monto_otorgado_hipotecario','bcra_hipotecarios_uva_monto_miles_ars','bcra_saldo_hipotecario_total','bcra_saldo_hipotecario_vivienda'):self.assertNotIn(name,COUNTS)
    def test_rollback_allows_safety_actions_after_ordinary_stop(self):
        m=self.metrics|{'dashboard_db_bytes':425_000_000,'db_baseline_bytes':349_000_000}
        with self.assertRaises(ValueError):guard(m,349_000_000,self.now)
        self.assertTrue(guard(m,349_000_000,self.now,rollback=True)['warning'])
        m['dashboard_db_bytes']=499_000_000
        with self.assertRaises(ValueError):guard(m,349_000_000,self.now,rollback=True)
    def test_backup_requires_matching_full_recovery_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);backup=p/'backup.dump';backup.write_bytes(b'archive');report=p/'report.json';report.write_bytes(b'restored')
            a={'project_ref':PROJECT,'backup_scope':'full_database','restored_independently':True,'verified_schema_roles_and_data':True,'verified_at':'2026-12-01T11:59:00Z','backup_sha256':hashlib.sha256(b'archive').hexdigest(),'restore_report':str(report),'restore_report_sha256':hashlib.sha256(b'restored').hexdigest()};att=p/'attestation.json';att.write_text(json.dumps(a))
            with patch('scripts.ec022_ingesta_selectiva.subprocess.run') as proc:
                proc.return_value.returncode=0;self.assertEqual(backup_gate(backup,att,self.now),a['backup_sha256'])
                report.write_bytes(b'changed')
                with self.assertRaises(ValueError):backup_gate(backup,att,self.now)
