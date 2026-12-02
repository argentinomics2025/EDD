"""Read-only, single-snapshot EC-022 preflight for the authorized project.

This program cannot apply migrations or write to the database. Credentials are
accepted only through EC022_ADMIN_DSN. Output is metadata, never table data.
"""
import argparse
import hashlib
import json
import os
from datetime import datetime,timezone
from pathlib import Path
import psycopg
from psycopg.conninfo import conninfo_to_dict
from scripts.ec022_ingesta_selectiva import PROJECT,MIGRATIONS


def target(dsn):
    p=conninfo_to_dict(dsn)
    if (p.get('host')!=f'db.{PROJECT}.supabase.co' or p.get('dbname')!='postgres'
        or p.get('user')!='postgres' or p.get('sslmode')!='verify-full'
        or p.get('hostaddr') or p.get('service') or p.get('port','5432')!='5432'):
        raise ValueError('Unexpected production database endpoint or identity')


def capture(conn,read_only=True):
    """Capture a consistent catalog-only snapshot; never inspect row contents."""
    with conn.transaction(),conn.cursor() as q:
        if read_only:q.execute('set transaction isolation level repeatable read read only')
        q.execute("select current_database(),session_user,current_user,clock_timestamp(),pg_database_size(current_database())")
        database,session,user,captured,size=q.fetchone()
        if (database,session,user)!=('postgres','postgres','postgres'):raise ValueError('Unexpected live database identity')
        q.execute("select rolcanlogin,rolcreaterole,rolsuper,rolbypassrls from pg_roles where rolname=current_user")
        identity=q.fetchone()
        if identity is None or not identity[0] or not identity[1]:raise ValueError('Migration executor unavailable')
        q.execute("""select (select count(*) from pg_namespace where nspname='ec022_privado'),
            (select count(*) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='ec022_privado' or (n.nspname='public' and left(c.relname,6)='ec022_')),
            (select count(*) from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='ec022_privado' or (n.nspname='public' and left(p.proname,6)='ec022_')),
            (select count(*) from pg_roles where left(rolname,6)='ec022_')""")
        counts=q.fetchone()
        q.execute("""select pg_get_userbyid(n.nspowner),coalesce(json_agg(json_build_object(
            'grantee',case when a.grantee=0 then 'PUBLIC' else pg_get_userbyid(a.grantee) end,
            'grantor',pg_get_userbyid(a.grantor),'privilege_type',a.privilege_type,'is_grantable',a.is_grantable)
            order by a.grantee,a.grantor,a.privilege_type) filter(where a.privilege_type is not null),'[]'::json)
            from pg_namespace n left join lateral aclexplode(coalesce(n.nspacl,acldefault('n',n.nspowner))) a on true
            where n.nspname='public' group by n.nspowner""")
        owner,entries=q.fetchone()
        q.execute("""select m.rolname,r.rolname,pg_get_userbyid(a.grantor),a.admin_option,a.inherit_option,a.set_option
            from pg_auth_members a join pg_roles m on m.oid=a.member join pg_roles r on r.oid=a.roleid
            where m.rolname='postgres' or m.rolname like 'ec021%' or r.rolname like 'ec021%' order by 1,2,3""")
        memberships=q.fetchall()
        q.execute('select version from supabase_migrations.schema_migrations order by version')
        history=[row[0] for row in q.fetchall()]
        q.execute("""select n.nspname,c.relname,c.relkind,pg_get_userbyid(c.relowner),c.relacl::text,c.relrowsecurity,c.relforcerowsecurity
            from pg_class c join pg_namespace n on n.oid=c.relnamespace
            where n.nspname='ec021_audit' or (n.nspname='public' and (c.relacl::text like '%%ec021%%'
               or c.relname in ('agro_fob_oficial','construccion_actividad','construccion_insumos','datos_comex','energia_referencias_mensuales','historial_bcra','historial_cotizaciones')))
            order by 1,2""")
        relations=q.fetchall()
        q.execute("""select schemaname,tablename,policyname,permissive,roles::text,cmd,qual,with_check from pg_policies
            where schemaname='ec021_audit' or (schemaname='public' and tablename in
            ('agro_fob_oficial','construccion_actividad','construccion_insumos','datos_comex','energia_referencias_mensuales','historial_bcra','historial_cotizaciones')) order by 1,2,3""")
        policies=q.fetchall()
        q.execute("""select n.nspname,p.proname,pg_get_function_identity_arguments(p.oid),pg_get_userbyid(p.proowner),p.proacl::text,md5(pg_get_functiondef(p.oid))
            from pg_proc p join pg_namespace n on n.oid=p.pronamespace where p.prokind in ('f','p')
            and (n.nspname='ec021_audit' or (n.nspname='public' and (p.proname like 'ec021%' or p.proacl::text like '%%ec021%%'))) order by 1,2,3""")
        functions=q.fetchall()
        q.execute("""select table_schema,table_name,ordinal_position,column_name,data_type,is_nullable,column_default
            from information_schema.columns where table_schema='ec021_audit' or (table_schema='public' and table_name in
            ('agro_fob_oficial','construccion_actividad','construccion_insumos','datos_comex','energia_referencias_mensuales','historial_bcra','historial_cotizaciones')) order by 1,2,3""")
        columns=q.fetchall()
        q.execute("""select schemaname,tablename,indexname,indexdef from pg_indexes where schemaname='ec021_audit' or
            (schemaname='public' and tablename in ('agro_fob_oficial','construccion_actividad','construccion_insumos','datos_comex','energia_referencias_mensuales','historial_bcra','historial_cotizaciones')) order by 1,2,3""")
        indexes=q.fetchall()
        q.execute("""select n.nspname,c.relname,k.conname,pg_get_constraintdef(k.oid) from pg_constraint k join pg_class c on c.oid=k.conrelid join pg_namespace n on n.oid=c.relnamespace
            where n.nspname='ec021_audit' or (n.nspname='public' and c.relname in ('agro_fob_oficial','construccion_actividad','construccion_insumos','datos_comex','energia_referencias_mensuales','historial_bcra','historial_cotizaciones')) order by 1,2,3""")
        constraints=q.fetchall()
        q.execute("""select n.nspname,c.relname,t.tgname,pg_get_triggerdef(t.oid) from pg_trigger t join pg_class c on c.oid=t.tgrelid join pg_namespace n on n.oid=c.relnamespace
            where not t.tgisinternal and (n.nspname='ec021_audit' or (n.nspname='public' and c.relname in ('agro_fob_oficial','construccion_actividad','construccion_insumos','datos_comex','energia_referencias_mensuales','historial_bcra','historial_cotizaciones'))) order by 1,2,3""")
        triggers=q.fetchall()
        if not relations or not memberships or not history:raise ValueError('Incomplete shared inventory')
        return {'project_ref':PROJECT,'captured_at':captured.isoformat(),'executor_role':user,'database_bytes':size,
            'executor_attributes':identity,'ec022_counts':dict(zip(('schemas','relations','functions','roles'),counts)),
            'public_schema_acl':{'owner':owner,'entries':entries},'memberships':memberships,'migration_history':history,
            'ec021':{'relations':relations,'policies':policies,'functions':functions,'columns':columns,'indexes':indexes,'constraints':constraints,'triggers':triggers}}


def compare(before,after):
    """Compare observed metadata; does not attest independent human review."""
    if before.get('project_ref')!=PROJECT or after.get('project_ref')!=PROJECT:
        raise ValueError('Project mismatch')
    if before.get('executor_role')!='postgres' or after.get('executor_role')!='postgres':
        raise ValueError('Executor mismatch')
    if before.get('ec022_counts')!={'schemas':0,'relations':0,'functions':0,'roles':0}:
        raise ValueError('Preexisting EC-022 objects require full recovery')
    if any(json.dumps(before.get(k),sort_keys=True)!=json.dumps(after.get(k),sort_keys=True) for k in ('ec021','memberships')):
        raise ValueError('EC-021 metadata or memberships changed')
    if after.get('migration_history')!=before.get('migration_history',[])+[name[:14] for name in MIGRATIONS]:
        raise ValueError('Migration history differs')
    old=before['public_schema_acl'];new=after['public_schema_acl']
    if old['owner']!=new['owner']:raise ValueError('Public schema owner changed')
    expected_roles={'ec022_lector_aprobaciones','ec022_escritor_funcion'}
    existing=[x for x in new['entries'] if x['grantee'] not in expected_roles]
    additions=[x for x in new['entries'] if x['grantee'] in expected_roles]
    canonical=lambda xs:sorted(json.dumps(x,sort_keys=True) for x in xs)
    if canonical(existing)!=canonical(old['entries']):raise ValueError('Existing public grants changed')
    if len(additions)!=2 or {x['grantee'] for x in additions}!=expected_roles or any(x['privilege_type']!='USAGE' or x['is_grantable'] is not False or x['grantor'] not in (old['owner'],'postgres') for x in additions):
        raise ValueError('Unexpected new public grants')
    return {'ec021_metadata_unchanged':True,'memberships_restored':True,'public_acl_verified':True,'migration_history_verified':True,'independent_review':False}


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--compare-before');a=p.parse_args()
    dsn=os.environ.get('EC022_ADMIN_DSN','');target(dsn)
    out=Path(a.output)
    if out.exists():raise SystemExit('Refusing to overwrite inventory')
    with psycopg.connect(dsn,autocommit=True) as conn:inventory=capture(conn)
    if a.compare_before:
        before=json.loads(Path(a.compare_before).read_text(encoding='utf8'))
        inventory={'snapshot':inventory,'comparison':compare(before,inventory),'baseline_sha256':hashlib.sha256(Path(a.compare_before).read_bytes()).hexdigest()}
    encoded=(json.dumps(inventory,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode('utf8')
    with out.open('xb') as f:f.write(encoded)
    print(json.dumps({'inventory':str(out),'sha256':hashlib.sha256(encoded).hexdigest(),'database_writes':False}))

if __name__=='__main__':main()
