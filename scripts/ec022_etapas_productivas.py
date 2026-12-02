"""Bounded migration and provisioning stages; production is opt-in only.

Preflight inventory is produced separately by ec022_inventario_productivo.
Passwords are read from environment, never written to files or printed.
"""
import argparse
import hashlib
import json
import os
from datetime import datetime,timezone
from pathlib import Path
import psycopg
from psycopg import sql
from scripts.ec022_catalogo import load_catalog
from scripts.ec022_seleccion_productiva import COUNTS,validate
from scripts.ec022_ingesta_selectiva import MIGRATIONS,guard,recent
from scripts.ec022_inventario_productivo import capture,compare,target

ROOT=Path(__file__).resolve().parent.parent
HASHES=('e3a79af452b83887878ab0d27df354021abe00f138fbe6b500613950bd2a1d1e',
        'd7bdff3deb667bb66a3762ff78ae88ff58684aa86075b2cd653eda550186b238',
        '6dfbcaba72339026bd5fb189995f5adad972a69045df4b30277a4b2d687d40d9',
        '2142738f0cbc8bba89b595c426be904757fc0ef9084965bf5e9adc7826b91dc2',
        'fb80b3cbb2fd460a741b9065590f14ef788b74168be29a100f51dcf2bd491412')

def migration_files():
    result=[]
    for name,expected in zip(MIGRATIONS,HASHES):
        data=(ROOT/'docs'/'ec022'/'migraciones_lab'/name).read_bytes()
        if hashlib.sha256(data).hexdigest()!=expected:raise ValueError('Migration hash mismatch')
        result.append((name,data.decode('utf8')))
    return result

def require_authorization(apply):
    if not apply or os.environ.get('EC022_PRODUCTIVO_HABILITADO')!='1':
        raise PermissionError('Production is disabled; explicit authorization required')

def same_before(baseline,current):
    keys=('project_ref','executor_role','executor_attributes','ec022_counts','public_schema_acl','memberships','migration_history','ec021')
    if any(json.dumps(baseline.get(k),sort_keys=True)!=json.dumps(current.get(k),sort_keys=True) for k in keys):raise ValueError('Preflight inventory changed')
    if any(current['ec022_counts'].values()):raise ValueError('Pre-existing EC-022 state; stop')

def migrate(conn,baseline,metrics,files):
    with conn.transaction():
        with conn.cursor() as q:
            q.execute("select pg_advisory_xact_lock(hashtext('ec022_deployment'))")
            current=capture(conn,read_only=False);same_before(baseline,current)
            guard(metrics,current['database_bytes'])
            if current['migration_history'] and current['migration_history'][-1]>=MIGRATIONS[0][:14]:raise ValueError('Migration history requires review')
            for name,source in files:
                q.execute(source,prepare=False)
                q.execute('insert into supabase_migrations.schema_migrations(version,name,statements) values (%s,%s,%s)',(name[:14],name[15:-4],[source]))
            after=capture(conn,read_only=False)
            comparison=compare(baseline,after)
    return after,comparison

def provision(conn,metrics,ingest_password,publish_password):
    if min(len(ingest_password),len(publish_password))<24 or ingest_password==publish_password:raise ValueError('Exclusive passwords must be distinct and at least 24 characters')
    catalog=[x for x in load_catalog() if x['serie'] in COUNTS]
    if len(catalog)!=12:raise ValueError('Unexpected catalog scope')
    with conn.transaction(),conn.cursor() as q:
        q.execute("select pg_advisory_xact_lock(hashtext('ec022_deployment'))")
        q.execute('select pg_database_size(current_database())');guard(metrics,q.fetchone()[0])
        q.execute("select count(*) from pg_roles where rolname in ('ec022_ingest_login','ec022_publish_login')")
        if q.fetchone()[0]:raise ValueError('Exclusive identities already exist; inspect before proceeding')
        q.execute('select count(*) from public.ec022_series')
        if q.fetchone()[0]:raise ValueError('Existing catalog requires review')
        cols=('serie','fuente','frecuencia','unidad','moneda','base','definicion','tipo','ambito')
        for item in catalog:
            q.execute('insert into public.ec022_series(serie,fuente,frecuencia,unidad,moneda,base,definicion,tipo,ambito) values (%s,%s,%s,%s,%s,%s,%s,%s,%s)',tuple(item[k] for k in cols))
        for role,password,parent in (('ec022_ingest_login',ingest_password,'ec022_ingestor'),('ec022_publish_login',publish_password,'ec022_validador')):
            encrypted=conn.pgconn.encrypt_password(password.encode(),role.encode(),b'scram-sha-256').decode()
            q.execute(sql.SQL('create role {} login noinherit nosuperuser nocreatedb nocreaterole nobypassrls password {}').format(sql.Identifier(role),sql.Literal(encrypted)))
            q.execute(sql.SQL('grant {} to {} with inherit false, set true').format(sql.Identifier(parent),sql.Identifier(role)))
    return {'catalog_series':len(catalog),'identities_created':2}

def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=('migrate','provision'));p.add_argument('--capacity',required=True);p.add_argument('--selection',required=True);p.add_argument('--archive',required=True);p.add_argument('--provenance',required=True);p.add_argument('--baseline',required=True);p.add_argument('--baseline-sha256',required=True);p.add_argument('--output',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args()
    require_authorization(a.apply)
    output=Path(a.output)
    if output.exists():raise ValueError('Refusing to overwrite evidence')
    raw=Path(a.baseline).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=a.baseline_sha256:raise ValueError('Baseline hash mismatch')
    baseline=json.loads(raw);recent(baseline['captured_at'],datetime.now(timezone.utc),15)
    metrics=json.loads(Path(a.capacity).read_text(encoding='utf8'))
    validate(a.selection,a.archive,a.provenance);files=migration_files()
    dsn=os.environ.get('EC022_ADMIN_DSN','');target(dsn)
    with psycopg.connect(dsn,autocommit=True) as conn:
        if a.stage=='migrate':
            after,comparison=migrate(conn,baseline,metrics,files)
            result={'stage':'migrate','after':after,'comparison':comparison,'independent_review':False}
        else:
            post=capture(conn);comparison=compare(baseline,post)
            result={'stage':'provision','result':provision(conn,metrics,os.environ.get('EC022_INGEST_PASSWORD',''),os.environ.get('EC022_PUBLISH_PASSWORD','')),'comparison_before_provision':comparison,'independent_review':False}
    encoded=(json.dumps(result,sort_keys=True,ensure_ascii=False,indent=2,default=str)+'\n').encode('utf8')
    with output.open('xb') as f:f.write(encoded)
    print(json.dumps({'stage':a.stage,'output':str(output),'sha256':hashlib.sha256(encoded).hexdigest()}))

if __name__=='__main__':main()
