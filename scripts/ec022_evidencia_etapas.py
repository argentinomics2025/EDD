"""Build scoped gate artifacts from measured snapshots and reviewed evidence.

Never connects to a database. The review is documentary, not a cryptographic
attestation of a person's identity. No review is invented by this tool.
"""
import argparse
import hashlib
import json
from datetime import datetime,timezone
from pathlib import Path
from scripts.ec022_ingesta_selectiva import PROJECT,MIGRATIONS,digest_file,recent
from scripts.ec022_inventario_productivo import compare
from scripts.ec022_etapas_productivas import HASHES

def encode(obj):return (json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode('utf8')
def sha(raw):return hashlib.sha256(raw).hexdigest()

def main():
    p=argparse.ArgumentParser()
    for name in ('baseline','migration-report','lab-report','review','destination'):p.add_argument('--'+name,required=True)
    a=p.parse_args();base_raw=Path(a.baseline).read_bytes();migration_raw=Path(a.migration_report).read_bytes();lab_raw=Path(a.lab_report).read_bytes()
    base=json.loads(base_raw);migration=json.loads(migration_raw);lab=json.loads(lab_raw);review=json.loads(Path(a.review).read_bytes())
    if migration.get('stage')!='migrate' or not isinstance(migration.get('after'),dict):raise ValueError('Migration evidence missing')
    compare(base,migration['after'])
    if lab.get('scope')!='isolated-postgresql-only' or lab.get('revisions_preserved')!=27064 or lab.get('rollback_subset',{}).get('revoked')!=2:raise ValueError('Required isolated rollback evidence missing')
    now=datetime.now(timezone.utc);recent(base['captured_at'],now,24*60);recent(review['reviewed_at'],now,24*60)
    if (not isinstance(review.get('reviewed_by'),str) or not review['reviewed_by'].strip() or review.get('confirmed') is not True
        or review.get('baseline_sha256')!=sha(base_raw) or review.get('migration_sha256')!=sha(migration_raw) or review.get('lab_sha256')!=sha(lab_raw)):
        raise ValueError('Independent review does not bind all evidence')
    def state(snapshot):return {'public_schema_acl':snapshot['public_schema_acl'],'executor_memberships':snapshot['memberships'],'ec021_definitions_acl':snapshot['ec021'],'migration_history':snapshot['migration_history']}
    shared=state(base);after=state(migration['after']);digest=sha(json.dumps(shared,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
    counts=base['ec022_counts']
    inventory={'version':1,'project_ref':PROJECT,'captured_at':base['captured_at'],'executor_role':'postgres','covers':['public_schema_acl','executor_memberships','ec021_definitions_acl','migration_history'],'shared_state':shared,'shared_state_sha256':digest,'ec022_schemas':counts['schemas'],'ec022_relations':counts['relations'],'ec022_functions':counts['functions'],'ec022_roles':counts['roles']}
    inv_raw=encode(inventory);inv_hash=sha(inv_raw)
    report={'project_ref':PROJECT,'inventory_sha256':inv_hash,'shared_state_before_sha256':digest,'shared_state_after':after,'migrations':[{'name':n,'sha256':h} for n,h in zip(MIGRATIONS,HASHES)],'new_objects_only':True,'migrations_transactional':True,'temporary_permissions_restored':True,'isolated_rollback_rehearsed':True,'history_preserved':True,'ec021_unchanged':True,'independent_review':True,'review':review}
    report_raw=encode(report);dest=Path(a.destination).resolve();dest.mkdir(parents=True,exist_ok=True)
    paths=[dest/'inventario_acotado.json',dest/'informe_acotado.json',dest/'atestacion_acotada.json']
    if any(x.exists() for x in paths):raise ValueError('Evidence already exists; use a new directory')
    att={'version':1,'project_ref':PROJECT,'backup_scope':'ec022_scoped','verified_at':review['reviewed_at'],'inventory_sha256':inv_hash,'restore_report':str(paths[1]),'restore_report_sha256':sha(report_raw)}
    for path,raw in zip(paths,(inv_raw,report_raw,encode(att))):
        with path.open('xb') as f:f.write(raw)
    print(json.dumps({'inventory':str(paths[0]),'inventory_sha256':inv_hash,'attestation':str(paths[2]),'note':'Documentary human review; not an independently authenticated signature.'}))

if __name__=='__main__':main()
