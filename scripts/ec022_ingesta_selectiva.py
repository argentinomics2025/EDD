"""Guarded EC-022 selective ingestion. Disabled until explicit authorization.

Credentials are read only from EC022_DATABASE_URL and never printed. No
migrations, role grants, approvals, deletes or scheduler activation occur here.
Each committed batch is independently resumable; a failed batch rolls back.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from collections import Counter
from datetime import datetime,timezone,timedelta
from pathlib import Path
import psycopg
from scripts.ec022_conexion import validate_target
from scripts.ec022_seleccion_productiva import COUNTS,EXPECTED_SELECTION,validate
from scripts.ec022_catalogo import load_catalog

PROJECT='fvyzacodrrmlxgzhneyt'
WRITER='ec022_ingest_login'
FUNCTION='public.ec022_ingestar_compacto(text,date,text,numeric,date,text,text,timestamptz,text,text,text)'
MIGRATIONS=('20261127232951_ec022_lab_candidate.sql','20261127235222_ec022_acl_correction.sql',
            '20261128000341_ec022_service_role_fix.sql','20261201140915_ec022_procedencia_compacta.sql',
            '20261201154340_ec022_no_publicar_fixtures.sql')


def digest_file(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        while chunk:=f.read(1024*1024):h.update(chunk)
    return h.hexdigest()


def verify_managed_memberships(before,after,allow_logins=False):
    """Allow the four observed grants, plus two LOGIN grants only when requested."""
    if not isinstance(before,list) or not isinstance(after,list):raise ValueError('Membership inventory invalid')
    canonical=lambda rows:Counter(json.dumps(row,sort_keys=True,separators=(',',':')) for row in rows)
    old=canonical(before);new=canonical(after)
    if old-new:raise ValueError('Preexisting memberships changed or removed')
    added=new-old
    allowed=canonical([['postgres',name,'supabase_admin',True,False,False] for name in
        ('ec022_escritor_funcion','ec022_ingestor','ec022_lector_aprobaciones','ec022_validador')])
    login_grants=canonical([['postgres',name,'supabase_admin',True,False,False] for name in ('ec022_ingest_login','ec022_publish_login')])
    if added and added!=allowed and not (allow_logins and added==allowed+login_grants):raise ValueError('Unexpected added memberships')
    if added==allowed+login_grants:return 'managed_admin_grants_with_logins'
    return 'managed_admin_grants' if added else 'unchanged'


def recent(value,now,minutes):
    t=datetime.fromisoformat(value.replace('Z','+00:00'))
    if t.tzinfo is None or t>now or now-t>timedelta(minutes=minutes):raise ValueError('Measurement missing, future or stale')


def guard(metrics,live_db_bytes,now=None,rollback=False):
    now=now or datetime.now(timezone.utc)
    if metrics.get('project_ref')!=PROJECT:raise ValueError('Capacity project mismatch')
    recent(metrics['measured_at'],now,15)
    if metrics.get('github_actions_billing_limit_usd')!=0 or metrics.get('github_billing_block') is not True or metrics.get('incremental_cost_usd')!=0:raise ValueError('Budget not verified at zero')
    fields=('dashboard_db_bytes','db_baseline_bytes','db_quota_bytes','egress_bytes','egress_quota_bytes','batch_estimate_bytes','shared_growth_90d_bytes','egress_growth_to_cycle_end_bytes')
    if any(type(metrics.get(k)) is not int or metrics[k]<0 for k in fields):raise ValueError('Invalid capacity data')
    if metrics['db_quota_bytes']!=500_000_000 or metrics['egress_quota_bytes']!=5_000_000_000:raise ValueError('Unexpected quota; revalidate')
    db=metrics['dashboard_db_bytes']+max(0,live_db_bytes-metrics['db_baseline_bytes']);batch=max(2_000_000,metrics['batch_estimate_bytes']);egress=metrics['egress_bytes']
    projected=db+metrics['shared_growth_90d_bytes']; projected_egress=egress+metrics['egress_growth_to_cycle_end_bytes']
    if rollback:
        if db+batch>500_000_000 or egress>=5_000_000_000:raise ValueError('Capacity insufficient for safe rollback')
    elif db>=425_000_000 or projected+batch+50_000_000>500_000_000 or egress>=4_500_000_000 or projected_egress>=4_500_000_000:raise ValueError('Capacity stop threshold reached')
    return {'db_conservative_bytes':db,'db_projected_90d_bytes':projected,'egress_bytes':egress,'egress_projected_bytes':projected_egress,'warning':db>=400_000_000 or projected>=425_000_000 or egress>=4_000_000_000 or projected_egress>=4_000_000_000}


def backup_gate(backup,attestation,now=None,rollback=False):
    now=now or datetime.now(timezone.utc);a=json.loads(Path(attestation).read_text(encoding='utf8'))
    if a.get('backup_scope')=='ec022_scoped':
        return scoped_recovery_gate(backup,a,now,rollback)
    if a.get('project_ref')!=PROJECT or a.get('backup_scope')!='full_database' or a.get('restored_independently') is not True or a.get('verified_schema_roles_and_data') is not True:raise ValueError('Independent full production backup recovery not attested')
    if rollback:
        t=datetime.fromisoformat(a['verified_at'].replace('Z','+00:00'))
        if t.tzinfo is None or t>now:raise ValueError('Recovery verification time is invalid')
    else:recent(a['verified_at'],now,24*60)
    if digest_file(backup)!=a.get('backup_sha256'):raise ValueError('Backup hash mismatch')
    if digest_file(a['restore_report'])!=a.get('restore_report_sha256'):raise ValueError('Recovery report hash mismatch')
    binary=shutil.which('pg_restore') or ('C:/Program Files/PostgreSQL/17/bin/pg_restore.exe' if os.name=='nt' else 'pg_restore')
    r=subprocess.run([binary,'--list',str(backup)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
    if r.returncode:raise ValueError('Backup archive unreadable')
    return a['backup_sha256']


def scoped_recovery_gate(inventory_path,a,now,rollback=False):
    """Check signed-off, hash-bound evidence; this cannot prove its assertions.

    The inventory is the pre-change artifact; the report records post-migration
    checks and an isolated rollback rehearsal. No production objects are read or
    modified here. An independent operator must review the underlying evidence.
    """
    if a.get('project_ref')!=PROJECT or a.get('version')!=1:
        raise ValueError('Scoped evidence project or version mismatch')
    if rollback:
        t=datetime.fromisoformat(a['verified_at'].replace('Z','+00:00'))
        if t.tzinfo is None or t>now:raise ValueError('Recovery verification time is invalid')
    else:recent(a['verified_at'],now,24*60)
    inv_hash=digest_file(inventory_path)
    if inv_hash!=a.get('inventory_sha256'):raise ValueError('Inventory hash mismatch')
    report_path=a['restore_report']
    if digest_file(report_path)!=a.get('restore_report_sha256'):raise ValueError('Recovery report hash mismatch')
    inventory=json.loads(Path(inventory_path).read_text(encoding='utf8'))
    report=json.loads(Path(report_path).read_text(encoding='utf8'))
    if inventory.get('project_ref')!=PROJECT or inventory.get('version')!=1:
        raise ValueError('Inventory project or version mismatch')
    if not rollback:recent(inventory['captured_at'],now,24*60)
    else:
        captured=datetime.fromisoformat(inventory['captured_at'].replace('Z','+00:00'))
        if captured.tzinfo is None or captured>now:raise ValueError('Inventory time is invalid')
    if any(type(inventory.get(k)) is not int or inventory[k]!=0 for k in
           ('ec022_schemas','ec022_relations','ec022_functions','ec022_roles')):
        raise ValueError('Preexisting EC-022 objects require full recovery')
    fingerprint=inventory.get('shared_state_sha256','')
    if not isinstance(fingerprint,str) or not re.fullmatch('[0-9a-f]{64}',fingerprint):
        raise ValueError('Shared state fingerprint missing')
    if inventory.get('covers')!=['public_schema_acl','executor_memberships','ec021_definitions_acl','migration_history']:
        raise ValueError('Incomplete inventory coverage')
    state=inventory.get('shared_state')
    if not isinstance(state,dict) or set(state)!=set(inventory['covers']) or any(not state[k] for k in inventory['covers']):raise ValueError('Shared state inventory incomplete')
    encoded=json.dumps(state,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode('utf8')
    if hashlib.sha256(encoded).hexdigest()!=fingerprint:raise ValueError('Shared inventory fingerprint mismatch')
    if report.get('project_ref')!=PROJECT or report.get('inventory_sha256')!=inv_hash or report.get('shared_state_before_sha256')!=fingerprint:
        raise ValueError('Shared state differs or report is not bound to inventory')
    after=report.get('shared_state_after')
    if not isinstance(after,dict) or set(after)!=set(state):raise ValueError('Post-migration inventory incomplete')
    if any(after[k]!=state[k] for k in state if k not in ('migration_history','public_schema_acl','executor_memberships')):
        raise ValueError('Shared permissions or EC-021 definitions changed')
    verify_managed_memberships(state['executor_memberships'],after['executor_memberships'])
    before_acl=state['public_schema_acl'];after_acl=after['public_schema_acl']
    if not isinstance(before_acl,dict) or set(before_acl)!={'owner','entries'} or not isinstance(after_acl,dict) or set(after_acl)!={'owner','entries'} or before_acl['owner']!=after_acl['owner']:
        raise ValueError('Public schema ACL inventory invalid')
    if not isinstance(before_acl['entries'],list) or not isinstance(after_acl['entries'],list):raise ValueError('Public schema ACL inventory invalid')
    executor=inventory.get('executor_role')
    if not isinstance(executor,str) or not executor or not isinstance(before_acl['owner'],str) or not before_acl['owner']:raise ValueError('Executor or owner missing')
    additions=[];prior=[]
    for entry in after_acl['entries']:
        if not isinstance(entry,dict) or set(entry)!={'grantee','grantor','privilege_type','is_grantable'}:raise ValueError('Public schema ACL entry invalid')
        (additions if entry['grantee'] in ('ec022_escritor_funcion','ec022_lector_aprobaciones') else prior).append(entry)
    normalize=lambda entries:sorted(json.dumps(e,sort_keys=True,separators=(',',':')) for e in entries)
    if normalize(prior)!=normalize(before_acl['entries']):raise ValueError('Existing public schema privileges changed')
    if len(additions)!=2 or {e['grantee'] for e in additions}!={'ec022_escritor_funcion','ec022_lector_aprobaciones'} or any(e['privilege_type']!='USAGE' or e['is_grantable'] is not False or e['grantor'] not in (before_acl['owner'],executor) for e in additions):raise ValueError('Unexpected new public schema privileges')
    history=state['migration_history'];versions=[m[:14] for m in MIGRATIONS]
    if not isinstance(history,list) or not all(isinstance(v,str) for v in history) or set(history)&set(versions) or after['migration_history']!=history+versions:
        raise ValueError('Unexpected migration history change')
    checks=('new_objects_only','migrations_transactional','temporary_permissions_restored',
            'isolated_rollback_rehearsed','history_preserved','ec021_unchanged','independent_review')
    if any(report.get(k) is not True for k in checks):raise ValueError('Incomplete scoped recovery checks')
    root=Path(__file__).resolve().parent.parent/'docs'/'ec022'/'migraciones_lab'
    expected=[{'name':name,'sha256':digest_file(root/name)} for name in MIGRATIONS]
    if report.get('migrations')!=expected:raise ValueError('Migration chain differs from reviewed evidence')
    return inv_hash


def check_identity(conn):
    with conn.cursor() as q:
        q.execute("""select session_user,r.rolcanlogin,r.rolsuper,r.rolbypassrls,r.rolcreaterole,r.rolcreatedb,
          pg_has_role(session_user,'ec022_ingestor','SET'),pg_has_role(session_user,'ec022_validador','MEMBER'),
          pg_has_role(session_user,'ec022_escritor_funcion','MEMBER'),
          has_table_privilege(session_user,(select c.oid from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='ec022_privado' and c.relname='revisiones_v2'),'insert'),
          has_table_privilege(session_user,(select c.oid from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='ec022_privado' and c.relname='revisiones_v2'),'update'),
          has_table_privilege(session_user,(select c.oid from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='ec022_privado' and c.relname='revisiones_v2'),'delete')
          from pg_roles r where r.rolname=session_user""")
        if q.fetchone()!=(WRITER,True,False,False,False,False,True,False,False,False,False,False):raise PermissionError('Writer identity is not exclusive')
        q.execute("""select pg_has_role(session_user,'service_role','MEMBER'),
          has_schema_privilege(session_user,'public','CREATE'),
          has_schema_privilege(session_user,'ec022_privado','CREATE'),
          exists(select 1 from pg_class c join pg_namespace n on n.oid=c.relnamespace
            where n.nspname not in ('pg_catalog','information_schema') and n.nspname not like 'pg_toast%' and n.nspname not like 'pg_temp_%' and c.relkind in ('r','p')
              and has_schema_privilege(session_user,n.oid,'USAGE')
              and (has_table_privilege(session_user,c.oid,'INSERT') or has_table_privilege(session_user,c.oid,'UPDATE')
                or has_table_privilege(session_user,c.oid,'DELETE') or has_table_privilege(session_user,c.oid,'TRUNCATE')))""")
        if q.fetchone()!=(False,False,False,False):raise PermissionError('Writer has inherited or direct write privileges')
        q.execute("select array_agg(rolname order by rolname) from pg_roles where rolname not in (session_user,'ec022_ingestor') and pg_has_role(session_user,oid,'MEMBER')")
        if q.fetchone()[0]:raise PermissionError('Writer has unrelated role memberships')
    # No inherited writer grant is required: the exclusive login only SETs the
    # NOLOGIN role temporarily, inside a transaction.
    with conn.transaction(),conn.cursor() as q:
        q.execute('set local role ec022_ingestor')
        q.execute("select has_function_privilege(current_user,%s,'execute')",(FUNCTION,))
        if not q.fetchone()[0]:raise PermissionError('Scoped writer function unavailable')
        cols=('serie','fuente','frecuencia','unidad','moneda','base','definicion','tipo','ambito')
        expected={x['serie']:tuple(x[k] for k in cols) for x in load_catalog() if x['serie'] in COUNTS}
        q.execute('select serie,fuente,frecuencia,unidad,moneda,base,definicion,tipo,ambito from public.ec022_series where serie=any(%s)',(list(COUNTS),))
        actual={row[0]:row for row in q.fetchall()}
        if actual!=expected:raise ValueError('Production catalog missing or mismatched')


def batch_results(q,sql,params):
    """One pipelined round trip per group, preserving input/result order."""
    params=list(params)
    if not params:return []
    q.executemany(sql,params,returning=True)
    result=[]
    for i in range(len(params)):
        result.append(q.fetchone())
        if i+1<len(params) and not q.nextset():raise ValueError('Missing batch result')
    if q.nextset():raise ValueError('Unexpected extra batch result')
    return result


def run(conn,rows,metrics_path):
    check_identity(conn);stats={'inserted':0,'no_change':0}
    for start in range(0,len(rows),100):
        # Read a newly supplied monitoring snapshot at each boundary; EC-021 can
        # grow concurrently, therefore the guard uses a 50 MB shared reserve.
        metrics=json.loads(Path(metrics_path).read_text(encoding='utf8'))
        with conn.transaction(),conn.cursor() as q:
            q.execute('select pg_database_size(current_database())');live=q.fetchone()[0]
            status=guard(metrics,live)
            if status['warning']:print('EC022_CAPACITY_WARNING',json.dumps(status),flush=True)
            q.execute('set local role ec022_ingestor')
            for result_row in batch_results(q,'select public.ec022_ingestar_compacto(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',rows[start:start+100]):
                if result_row is None or result_row[0] not in stats:raise ValueError('Unexpected writer result')
                stats[result_row[0]]+=1
        if (start//100+1)%20==0:print('EC022_INGEST_PROGRESS',json.dumps({'processed':min(start+100,len(rows)),**stats}),flush=True)
    return stats


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--selection',required=True);p.add_argument('--archive',required=True);p.add_argument('--provenance',required=True);p.add_argument('--capacity',required=True);p.add_argument('--backup',required=True);p.add_argument('--backup-attestation',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args()
    rows,counts=validate(a.selection,a.archive,a.provenance)
    if not a.apply:
        print(json.dumps({'mode':'offline','selection_sha256':EXPECTED_SELECTION,'series':len(counts),'revisions':sum(counts.values()),'source_appearances':len(rows),'writes':False}));return
    if os.environ.get('EC022_PRODUCTIVO_HABILITADO')!='1':raise SystemExit('Production execution is disabled')
    backup_gate(a.backup,a.backup_attestation)
    dsn=os.environ.get('EC022_DATABASE_URL','');validate_target(dsn,WRITER)
    try:
        with psycopg.connect(dsn,autocommit=True) as conn:result=run(conn,rows,a.capacity)
    except Exception as e:raise SystemExit('Batch stopped; current transaction rolled back. Prior committed batches are retained. '+type(e).__name__) from None
    print(json.dumps(result))

if __name__=='__main__':main()
