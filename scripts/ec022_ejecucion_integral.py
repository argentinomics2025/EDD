"""Run a pre-authorized, bounded EC-022 ingestion and publication.

Never provisions roles, changes schemas, makes backups, deploys or schedules.
All artifacts, exclusive identities, migrated schema and restored production
backup must already exist. Disabled by default; prior batches remain immutable.
"""
import argparse
import base64
import json
import os
import re
from decimal import Decimal
from urllib.parse import urlencode,urlsplit
from urllib.request import Request,urlopen
import psycopg
from psycopg.conninfo import conninfo_to_dict
from scripts.ec022_ingesta_selectiva import PROJECT,WRITER,backup_gate,check_identity as check_writer,run
from scripts.ec022_publicacion_selectiva import VALIDATOR,check_identity as check_validator,publish,unique_revisions
from scripts.ec022_catalogo import load_catalog
from scripts.ec022_seleccion_productiva import COUNTS,validate

EXCLUDED=('ripte_nominal','bcra_monto_otorgado_hipotecario','bcra_hipotecarios_uva_monto_miles_ars','bcra_saldo_hipotecario_total','bcra_saldo_hipotecario_vivienda')


def public_key(key):
    if key.startswith('sb_publishable_'):return True
    try:
        parts=key.split('.')
        if len(parts)!=3:return False
        payload=parts[1]+'='*((4-len(parts[1])%4)%4)
        return json.loads(base64.urlsafe_b64decode(payload)).get('role')=='anon'
    except (ValueError,UnicodeDecodeError,AttributeError,TypeError):return False


def target(dsn,role):
    p=conninfo_to_dict(dsn)
    if p.get('host')!=f'db.{PROJECT}.supabase.co' or p.get('dbname')!='postgres' or p.get('user')!=role or p.get('sslmode')!='verify-full' or p.get('hostaddr') or p.get('service') or p.get('port','5432')!='5432':raise ValueError('Unexpected endpoint or identity')


def reconcile(conn,revisions):
    with conn.transaction(),conn.cursor() as q:
        q.execute('set local role ec022_validador')
        for serie,period,huella,value,pub in revisions:
            q.execute('select valor,fecha_publicacion from ec022_privado.revisiones_v2 where serie=%s and periodo=%s and huella=%s',(serie,period,huella))
            if q.fetchone()!=(value,pub):raise ValueError('Stored revision does not match selection')


def verify_rest(base,key,revisions):
    u=urlsplit(base)
    if u.scheme!='https' or u.hostname!=PROJECT+'.supabase.co' or u.username or u.password or u.port not in (None,443) or u.path not in ('','/') or not public_key(key):raise ValueError('Unexpected REST endpoint or non-public API key')
    latest={}
    for row in revisions:
        if row[0] not in latest or row[1]>latest[row[0]][1]:latest[row[0]]=row
    def get(filters):
        request=Request(base.rstrip('/')+'/rest/v1/ec022_lectura_v2?'+urlencode(filters),headers={'apikey':key,'Authorization':'Bearer '+key})
        with urlopen(request,timeout=20) as response:return json.load(response)
    if set(latest)!=set(COUNTS):raise ValueError('Missing selected series')
    catalog={item['serie']:item for item in load_catalog() if item['serie'] in COUNTS}
    for serie,period,huella,value,_ in latest.values():
        rows=get({'select':'serie,periodo,valor,huella,unidad,frecuencia,moneda,base,tipo,ambito','serie':'eq.'+serie,'periodo':'eq.'+str(period)})
        if len(rows)!=1 or rows[0].get('serie')!=serie or rows[0].get('periodo')!=str(period) or rows[0].get('huella')!=huella or not isinstance(rows[0].get('valor'),str) or Decimal(rows[0]['valor'])!=value or any(rows[0].get(k)!=catalog[serie][k] for k in ('unidad','frecuencia','moneda','base','tipo','ambito')):raise ValueError('Public REST mismatch')
    for serie in EXCLUDED:
        if get({'select':'serie','serie':'eq.'+serie,'limit':'1'}):raise ValueError('Excluded series is public')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('selection','archive','provenance','capacity','backup','backup-attestation','run-id'):p.add_argument('--'+name,required=True)
    p.add_argument('--apply',action='store_true');a=p.parse_args()
    if not re.fullmatch(r'[0-9a-f]{32}',a.run_id):raise SystemExit('Stable run id must be 32 lowercase hexadecimal characters')
    rows,counts=validate(a.selection,a.archive,a.provenance);revisions=unique_revisions(rows)
    if not a.apply:print(json.dumps({'mode':'offline','series':len(counts),'revisions':len(revisions),'source_appearances':len(rows),'writes':False}));return
    if os.environ.get('EC022_PRODUCTIVO_HABILITADO')!='1':raise SystemExit('Production execution is disabled')
    backup_gate(a.backup,a.backup_attestation)
    wd=os.environ.get('EC022_DATABASE_URL','');vd=os.environ.get('EC022_VALIDATOR_DSN','');base=os.environ.get('EC022_REST_URL','');key=os.environ.get('EC022_PUBLIC_KEY','')
    target(wd,WRITER);target(vd,VALIDATOR)
    # Fail before the first write if the REST origin is not the expected project.
    u=urlsplit(base)
    if u.scheme!='https' or u.hostname!=PROJECT+'.supabase.co' or u.username or u.password or u.port not in (None,443) or u.path not in ('','/') or not public_key(key):raise SystemExit('Expected public REST origin and key are required')
    try:
        with psycopg.connect(wd,autocommit=True) as writer,psycopg.connect(vd,autocommit=True) as validator:
            check_writer(writer);check_validator(validator)
            ingested=run(writer,rows,a.capacity)
            reconcile(validator,revisions)
            try:
                approved=publish(validator,revisions,a.capacity,a.run_id)
                verify_rest(base,key,revisions)
            except Exception:
                # Only revoke this run's own latest events; other approvals and
                # all ingested observations remain preserved.
                try:print('EC022_ROLLBACK',json.dumps(publish(validator,revisions,a.capacity,a.run_id,True)),flush=True)
                except Exception:print('EC022_ROLLBACK_INCOMPLETE: manual intervention required',flush=True)
                raise
    except Exception as e:raise SystemExit('Execution stopped; current transaction rolled back and earlier batches remain. '+type(e).__name__) from None
    print(json.dumps({'ingestion':ingested,'publication':approved,'rest_series_verified':len(COUNTS),'excluded_series_checked':len(EXCLUDED),'run_id':a.run_id}))


if __name__=='__main__':main()
