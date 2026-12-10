"""Prepare explicitly approved EC-022 publication, disabled by default.

Uses a distinct validator LOGIN and the existing NOLOGIN role. Does not grant
roles, change schemas, delete history or activate a scheduler. Each batch is
atomic; previously committed events are retained on failure.
"""
import argparse
import json
import os
import re
from pathlib import Path
import psycopg
from scripts.ec022_conexion import validate_target
from scripts.ec022_ingesta_selectiva import PROJECT,backup_gate,guard,batch_results
from scripts.ec022_seleccion_productiva import validate

VALIDATOR='ec022_publish_login'


def unique_revisions(rows):
    revisions={}
    for s,p,h,v,pub,*_ in rows:
        key=(s,p,h);value=(v,pub)
        if key in revisions and revisions[key]!=value:raise ValueError('Conflicting selected revision')
        revisions[key]=value
    if len(revisions)!=27064:raise ValueError('Unexpected revision count')
    return [(s,p,h,*revisions[(s,p,h)]) for s,p,h in sorted(revisions)]


def check_identity(conn):
    with conn.cursor() as q:
        q.execute("""select session_user,r.rolcanlogin,r.rolsuper,r.rolbypassrls,r.rolcreaterole,r.rolcreatedb,
          pg_has_role(session_user,'ec022_validador','SET'),pg_has_role(session_user,'ec022_ingestor','MEMBER'),
          pg_has_role(session_user,'ec022_escritor_funcion','MEMBER'),pg_has_role(session_user,'service_role','MEMBER'),
          has_schema_privilege(session_user,'public','CREATE'),has_schema_privilege(session_user,'ec022_privado','CREATE'),
          exists(select 1 from pg_class c join pg_namespace n on n.oid=c.relnamespace
            where n.nspname not in ('pg_catalog','information_schema') and n.nspname not like 'pg_toast%' and n.nspname not like 'pg_temp_%' and c.relkind in ('r','p')
              and has_schema_privilege(session_user,n.oid,'USAGE')
              and (has_table_privilege(session_user,c.oid,'INSERT') or has_table_privilege(session_user,c.oid,'UPDATE') or has_table_privilege(session_user,c.oid,'DELETE') or has_table_privilege(session_user,c.oid,'TRUNCATE')))
          from pg_roles r where r.rolname=session_user""")
        if q.fetchone()!=(VALIDATOR,True,False,False,False,False,True,False,False,False,False,False,False):raise PermissionError('Validator identity is not exclusive')
        q.execute("select array_agg(rolname order by rolname) from pg_roles where rolname not in (session_user,'ec022_validador') and pg_has_role(session_user,oid,'MEMBER')")
        if q.fetchone()[0]:raise PermissionError('Validator has unrelated role memberships')


def publish(conn,revisions,metrics_path,run_id,rollback=False):
    if not re.fullmatch(r'[0-9a-f]{32}',run_id):raise ValueError('A stable 32-digit lowercase hexadecimal run id is required')
    check_identity(conn);stats={'approved':0,'no_change':0}
    stats['revoked']=0
    reason='EC022:'+run_id
    for start in range(0,len(revisions),100):
        metrics=json.loads(Path(metrics_path).read_text(encoding='utf8'))
        with conn.transaction(),conn.cursor() as q:
            q.execute('select pg_database_size(current_database())');status=guard(metrics,q.fetchone()[0],rollback=rollback)
            if status['warning']:print('EC022_CAPACITY_WARNING',json.dumps(status),flush=True)
            q.execute('set local role ec022_validador')
            batch=revisions[start:start+100]
            if len({(r[0],r[1]) for r in batch})!=len(batch):
                raise ValueError('Multiple revisions for a period in publication batch')
            batch_results(q,"select pg_advisory_xact_lock(hashtextextended(%s || ':' || %s::date::text,0))",[(s,p) for s,p,*_ in batch])
            stored=batch_results(q,'select valor,fecha_publicacion from ec022_privado.revisiones_v2 where serie=%s and periodo=%s and huella=%s',[(s,p,h) for s,p,h,*_ in batch])
            lasts=batch_results(q,'select accion,huella,motivo from ec022_privado.aprobaciones_v2 where serie=%s and periodo=%s order by evento desc limit 1',[(s,p) for s,p,*_ in batch])
            events=[]
            for (serie,period,huella,value,pub),actual,last in zip(batch,stored,lasts):
                if actual!=(value,pub):raise ValueError('Stored revision missing or contradictory')
                if rollback:
                    if last==('aprobar',huella,reason):
                        events.append((serie,period,None,'revocar','EC022-rollback:'+run_id));stats['revoked']+=1
                    else:stats['no_change']+=1
                    continue
                if last and last[0]=='aprobar' and last[1]==huella:stats['no_change']+=1;continue
                if last and last[0]=='aprobar':raise ValueError('A different revision is already approved')
                events.append((serie,period,huella,'aprobar',reason));stats['approved']+=1
            if events:q.executemany('insert into ec022_privado.aprobaciones_v2(serie,periodo,huella,accion,motivo) values (%s,%s,%s,%s,%s)',events)
        if (start//100+1)%20==0:print('EC022_PUBLICATION_PROGRESS',json.dumps({'processed':min(start+100,len(revisions)),**stats}),flush=True)
    return stats


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--selection',required=True);p.add_argument('--archive',required=True);p.add_argument('--provenance',required=True);p.add_argument('--capacity',required=True);p.add_argument('--backup',required=True);p.add_argument('--backup-attestation',required=True);p.add_argument('--run-id');p.add_argument('--rollback',action='store_true');p.add_argument('--apply',action='store_true');a=p.parse_args()
    rows,_=validate(a.selection,a.archive,a.provenance);revisions=unique_revisions(rows)
    if not a.apply:print(json.dumps({'mode':'offline','revisions':len(revisions),'writes':False}));return
    if os.environ.get('EC022_PRODUCTIVO_HABILITADO')!='1':raise SystemExit('Production execution is disabled')
    if not a.run_id or not re.fullmatch(r'[0-9a-f]{32}',a.run_id):raise SystemExit('A stable 32-digit hexadecimal run id is required')
    backup_gate(a.backup,a.backup_attestation,rollback=a.rollback)
    dsn=os.environ.get('EC022_VALIDATOR_DSN','');validate_target(dsn,VALIDATOR)
    try:
        with psycopg.connect(dsn,autocommit=True) as conn:result=publish(conn,revisions,a.capacity,a.run_id,a.rollback)
    except Exception as e:raise SystemExit('Publication stopped; current batch rolled back. Prior committed events are retained. '+type(e).__name__) from None
    print(json.dumps(result))

if __name__=='__main__':main()
