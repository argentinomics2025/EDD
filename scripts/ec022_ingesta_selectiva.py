"""Guarded EC-022 selective ingestion. Disabled until explicit authorization.

Credentials are read only from EC022_DATABASE_URL and never printed. No
migrations, role grants, approvals, deletes or scheduler activation occur here.
Each committed batch is independently resumable; a failed batch rolls back.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime,timezone,timedelta
from pathlib import Path
import psycopg
from psycopg.conninfo import conninfo_to_dict
from scripts.ec022_seleccion_productiva import COUNTS,EXPECTED_SELECTION,validate
from scripts.ec022_catalogo import load_catalog

PROJECT='fvyzacodrrmlxgzhneyt'
WRITER='ec022_ingest_login'
FUNCTION='public.ec022_ingestar_compacto(text,date,text,numeric,date,text,text,timestamptz,text,text,text)'


def digest_file(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        while chunk:=f.read(1024*1024):h.update(chunk)
    return h.hexdigest()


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
            for row in rows[start:start+100]:
                q.execute('select public.ec022_ingestar_compacto(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',row)
                result=q.fetchone()[0]
                if result not in stats:raise ValueError('Unexpected writer result')
                stats[result]+=1
    return stats


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--selection',required=True);p.add_argument('--archive',required=True);p.add_argument('--provenance',required=True);p.add_argument('--capacity',required=True);p.add_argument('--backup',required=True);p.add_argument('--backup-attestation',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args()
    rows,counts=validate(a.selection,a.archive,a.provenance)
    if not a.apply:
        print(json.dumps({'mode':'offline','selection_sha256':EXPECTED_SELECTION,'series':len(counts),'revisions':sum(counts.values()),'source_appearances':len(rows),'writes':False}));return
    if os.environ.get('EC022_PRODUCTIVO_HABILITADO')!='1':raise SystemExit('Production execution is disabled')
    backup_gate(a.backup,a.backup_attestation)
    dsn=os.environ.get('EC022_DATABASE_URL','');parts=conninfo_to_dict(dsn)
    if parts.get('host')!=f'db.{PROJECT}.supabase.co' or parts.get('dbname')!='postgres' or parts.get('user')!=WRITER or parts.get('sslmode')!='verify-full':raise SystemExit('Unexpected production endpoint or identity')
    try:
        with psycopg.connect(dsn,autocommit=True) as conn:result=run(conn,rows,a.capacity)
    except Exception as e:raise SystemExit('Batch stopped; current transaction rolled back. Prior committed batches are retained. '+type(e).__name__) from None
    print(json.dumps(result))

if __name__=='__main__':main()
