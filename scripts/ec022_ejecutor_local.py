"""EC-022 full-flow rehearsal. Refuses all non-local targets.

No production deployment capability. PostgreSQL lab role credentials are
ephemeral; production review and approval are deliberately outside this tool.
"""
import argparse
import hashlib
import json
import os
from datetime import datetime,timezone
from pathlib import Path
import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from scripts.ec022_catalogo import load_catalog
from scripts.ec022_seleccion_productiva import COUNTS,validate
from scripts.ec022_ingesta_selectiva import MIGRATIONS,PROJECT,check_identity,run
from scripts.ec022_publicacion_selectiva import check_identity as check_validator,publish,unique_revisions
from scripts.ec022_ejecucion_integral import reconcile

ROOT=Path(__file__).resolve().parent.parent

def assert_lab(dsn):
    p=conninfo_to_dict(dsn)
    if p.get('host')!='127.0.0.1' or p.get('hostaddr') not in (None,'127.0.0.1') or p.get('service') or p.get('dbname')!='ec022_rehearsal' or p.get('user')!='postgres' or p.get('port')!='56491':
        raise ValueError('Refusing non-isolated EC-022 lab')

def snapshot(conn):
    with conn.cursor() as q:
        q.execute("""select (select coalesce(json_agg(json_build_array(a.grantee,a.grantor,a.privilege_type,a.is_grantable) order by a.grantee,a.grantor,a.privilege_type)::text,'[]')
              from aclexplode(n.nspacl) a where a.grantee not in (select oid from pg_roles where rolname in ('ec022_lector_aprobaciones','ec022_escritor_funcion'))),
            (select relacl::text from pg_class where oid='public.ec021_fixture'::regclass),
            (select string_agg(id::text||':'||value,',' order by id) from public.ec021_fixture),
            (select count(*) from pg_auth_members m join pg_roles r on r.oid=m.roleid
              join pg_roles u on u.oid=m.member where u.rolname='postgres' and r.rolname like 'ec022%')
            from pg_namespace n where n.nspname='public'""")
        return q.fetchone()

def setup(conn):
    with conn.transaction(),conn.cursor() as q:
        q.execute("select count(*) from pg_roles where rolname like 'ec022%'")
        if q.fetchone()[0]:raise ValueError('EC-022 roles already exist; use fresh lab')
        q.execute("select to_regnamespace('ec022_privado'),to_regclass('public.ec022_series')")
        if q.fetchone()!=(None,None):raise ValueError('Existing EC-022 objects')
        before=snapshot(conn)
        for name in MIGRATIONS:
            q.execute((ROOT/'docs'/'ec022'/'migraciones_lab'/name).read_text(encoding='utf8'),prepare=False)
            q.execute('insert into supabase_migrations.schema_migrations(version) values (%s)',(name[:14],))
        cols=('serie','fuente','frecuencia','unidad','moneda','base','definicion','tipo','ambito')
        selected=[item for item in load_catalog() if item['serie'] in COUNTS]
        if len(selected)!=12:raise ValueError('Catalog scope mismatch')
        for item in selected:
            q.execute('insert into public.ec022_series(serie,fuente,frecuencia,unidad,moneda,base,definicion,tipo,ambito) values (%s,%s,%s,%s,%s,%s,%s,%s,%s)',tuple(item[k] for k in cols))
        q.execute('create role ec022_ingest_login login noinherit nosuperuser nocreatedb nocreaterole nobypassrls')
        q.execute('create role ec022_publish_login login noinherit nosuperuser nocreatedb nocreaterole nobypassrls')
        q.execute('grant ec022_ingestor to ec022_ingest_login with inherit false, set true')
        q.execute('grant ec022_validador to ec022_publish_login with inherit false, set true')
        after=snapshot(conn)
        if before!=after:raise ValueError('Shared ACL, EC021 fixture or temporary memberships changed')
        q.execute("""select count(*) from pg_namespace n, lateral aclexplode(n.nspacl) a
           join pg_roles r on r.oid=a.grantee where n.nspname='public' and r.rolname in
           ('ec022_lector_aprobaciones','ec022_escritor_funcion') and a.privilege_type='USAGE' and not a.is_grantable""")
        if q.fetchone()[0]!=2:raise ValueError('Expected scoped public grants missing')
        q.execute("""select count(*) from pg_namespace n, lateral aclexplode(n.nspacl) a join pg_roles r on r.oid=a.grantee
           where n.nspname='public' and r.rolname in ('ec022_lector_aprobaciones','ec022_escritor_funcion')
           and (a.privilege_type<>'USAGE' or a.is_grantable)""")
        if q.fetchone()[0]:raise ValueError('Unexpected public grants')
    return {'fixture_before':before,'fixture_after':after}

def main():
    p=argparse.ArgumentParser();p.add_argument('--dsn',required=True);p.add_argument('--selection',required=True);p.add_argument('--archive',required=True);p.add_argument('--provenance',required=True);p.add_argument('--metrics',required=True);p.add_argument('--report',required=True);a=p.parse_args()
    assert_lab(a.dsn)
    rows,counts=validate(a.selection,a.archive,a.provenance);revisions=unique_revisions(rows)
    with psycopg.connect(a.dsn,autocommit=True) as admin:
        with admin.cursor() as q:
            q.execute("select current_database(),session_user,current_user,host(inet_server_addr()),inet_server_port()")
            if q.fetchone()!=('ec022_rehearsal','postgres','postgres','127.0.0.1',56491):raise ValueError('Unexpected live database identity')
        evidence=setup(admin)
        wdsn=make_conninfo(a.dsn,user='ec022_ingest_login');vdsn=make_conninfo(a.dsn,user='ec022_publish_login')
        with psycopg.connect(wdsn,autocommit=True) as writer,psycopg.connect(vdsn,autocommit=True) as validator:
            check_identity(writer);check_validator(validator)
            ingestion=run(writer,rows,a.metrics)
            reconcile(validator,revisions)
            approval=publish(validator,revisions,a.metrics,'85da857df1db417c83f1f0f0348f7aa0')
            replay=run(writer,rows[:200],a.metrics)
            if replay['inserted']!=0 or replay['no_change']!=200:raise ValueError('Replay not idempotent')
            with admin.cursor() as q:
                q.execute('set role anon')
                q.execute('select count(distinct serie),count(*) from public.ec022_lectura_v2')
                public=q.fetchone();q.execute('reset role')
            if public!=(12,27064):raise ValueError('Local RLS publication mismatch')
            reversed_two=publish(validator,revisions[:2],a.metrics,'85da857df1db417c83f1f0f0348f7aa0',True)
            if reversed_two['revoked']!=2:raise ValueError('Scoped rollback failed')
            with admin.cursor() as q:
                q.execute('set role anon');q.execute('select count(*) from public.ec022_lectura_v2');visible_after=q.fetchone()[0];q.execute('reset role')
                q.execute('select count(*) from ec022_privado.revisiones_v2');preserved=q.fetchone()[0]
            if visible_after!=27062 or preserved!=27064:raise ValueError('Rollback changed history or visibility incorrectly')
    result={'time_utc':datetime.now(timezone.utc).isoformat(),'scope':'isolated-postgresql-only','counts':counts,'ingestion':ingestion,'replay_subset':replay,'publication':approval,'public_rows_before_rollback':public,'rollback_subset':reversed_two,'public_rows_after_rollback':visible_after,'revisions_preserved':preserved,'evidence':evidence,'production_ready':False}
    report=Path(a.report);report.write_text(json.dumps(result,default=str,indent=2),encoding='utf8')
    print(json.dumps({'result':result,'report_sha256':hashlib.sha256(report.read_bytes()).hexdigest()},default=str))

if __name__=='__main__':main()
