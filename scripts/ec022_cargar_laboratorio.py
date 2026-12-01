"""Prepare and load verified snapshots into the named disposable EC-022 lab.

No production target is accepted. Inserts are pending approval and preserve
editions. Each bounded transaction is idempotent and independently committed;
if a later batch fails, repeat the run to resume.
"""
import argparse
import hashlib
import json
import os
from decimal import Decimal
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
import psycopg
from psycopg.conninfo import conninfo_to_dict

from scripts.ec022_archivar_fuentes import SOURCES
from scripts.ec022_catalogo import load_catalog,validate_series
from scripts.ec022_prepare_archivos import manifest as derive_file
from scripts.ec022_writer_draft import prepare,write

API_BASE='/estadisticas/v4.0/Monetarias/'

def check_api(raw,batch):
    parsed=urlsplit(batch['source_url'])
    if parsed.scheme!='https' or parsed.hostname!='api.bcra.gob.ar' or parsed.path not in (API_BASE+'30',API_BASE+'31'):
        raise ValueError('Invalid BCRA API provenance')
    ident=int(parsed.path.rsplit('/',1)[-1]);name={30:'bcra_cer',31:'bcra_uva'}[ident]
    body=json.loads(raw,parse_float=Decimal)
    groups=body.get('results')
    if body.get('status') not in (200,'200') or not isinstance(groups,list) or len(groups)!=1 or groups[0].get('idVariable')!=ident:
        raise ValueError('Wrong BCRA page identity')
    expected=[{'series':name,'period':x['fecha'],'value':str(Decimal(str(x['valor'])))} for x in groups[0]['detalle']]
    if expected!=batch['observations']: raise ValueError('BCRA page differs from manifest')
    return prepare(batch,raw)

def api_batches(folder):
    folder=Path(folder)
    summary=json.loads((folder/'summary.json').read_text(encoding='utf8'))
    pages=sorted(folder.glob('*.manifest.json'))
    grouped={'bcra_cer':set(),'bcra_uva':set()};out=[];manifests=[]
    for name,ident in (('bcra_cer',30),('bcra_uva',31)):
        raw=(folder/(name+'_catalog.json')).read_bytes()
        meta=json.loads((folder/(name+'_catalog_meta.json')).read_text(encoding='utf8'))
        u=urlsplit(meta['source_url']);body=json.loads(raw)
        if u.scheme!='https' or u.hostname!='api.bcra.gob.ar' or u.path!='/estadisticas/v4.0/Monetarias' or hashlib.sha256(raw).hexdigest()!=meta['source_sha256']:
            raise ValueError('Invalid BCRA catalog provenance')
        if body.get('status') not in (200,'200') or len(body.get('results',[]))!=1 or body['results'][0].get('idVariable')!=ident:
            raise ValueError('Invalid BCRA catalog identity')
        if body['results'][0]['primerFechaInformada']!=summary[name]['first']:
            raise ValueError('BCRA first date mismatch')
    for p in pages:
        raw=p.with_name(p.name.replace('.manifest.json','.json')).read_bytes()
        data=json.loads(p.read_text(encoding='utf8'));rows=check_api(raw,data)
        for row in rows:
            if row[1] in grouped[row[0]]: raise ValueError('Duplicate BCRA period within edition')
            grouped[row[0]].add(row[1])
        out.append(rows);manifests.append(data)
    for name,dates in grouped.items():
        info=summary[name]
        if not dates or len(dates)!=info['count'] or min(dates).isoformat()!=info['first'] or max(dates).isoformat()!=info['last']:
            raise ValueError('BCRA coverage does not match archived summary')
        if (max(dates)-min(dates)).days+1!=len(dates): raise ValueError('BCRA daily coverage has gaps')
    return out,manifests

def load_batches(file_dir,api_dir,update_file_dir=None,update_api_dir=None):
    file_dir=Path(file_dir);api_dir=Path(api_dir)
    summary=json.loads((file_dir/'summary.json').read_text(encoding='utf8'))
    batches=[];manifests=[];keys={}
    for kind,(filename,url) in SOURCES.items():
        raw=(file_dir/filename).read_bytes()
        data=json.loads((file_dir/(kind+'.manifest.json')).read_text(encoding='utf8'))
        if not summary[kind]['same_as_prior'] or summary[kind]['sha256']!=hashlib.sha256(raw).hexdigest():
            raise ValueError('Source differs from the previously inspected edition: '+kind)
        if derive_file(kind,raw,data['retrieved_at'])!=data or data['source_url']!=url:
            raise ValueError('Manifest does not match official file parser: '+kind)
        rows=prepare(data,raw);batches.append(rows);manifests.append(data)
    file_count=sum(len(x) for x in batches)
    if file_count!=16824: raise ValueError('Unexpected candidate count for original files')
    api_rows,api_manifests=api_batches(api_dir)
    batches.extend(api_rows);manifests.extend(api_manifests)
    if sum(map(len,batches))-file_count!=12957: raise ValueError('Unexpected BCRA historical count')
    if update_file_dir:
        newer=Path(update_file_dir)
        new_summary=json.loads((newer/'summary.json').read_text(encoding='utf8'))
        for kind,(filename,url) in SOURCES.items():
            raw=(newer/filename).read_bytes();data=json.loads((newer/(kind+'.manifest.json')).read_text(encoding='utf8'))
            previous_hash=hashlib.sha256((file_dir/filename).read_bytes()).hexdigest()
            if new_summary[kind]['prior_sha256']!=previous_hash or new_summary[kind]['sha256']!=hashlib.sha256(raw).hexdigest():
                raise ValueError('Updated source provenance mismatch: '+kind)
            if derive_file(kind,raw,data['retrieved_at'])!=data or data['source_url']!=url:
                raise ValueError('Updated manifest mismatch: '+kind)
            if new_summary[kind]['sha256']!=previous_hash:
                batches.append(prepare(data,raw));manifests.append(data)
    if update_api_dir:
        api_rows,api_manifests=api_batches(update_api_dir)
        batches.extend(api_rows);manifests.extend(api_manifests)
    catalog=load_catalog();validate_series(catalog,manifests)
    for rows in batches:
        for row in rows:
            key=(row[0],row[1],row[2]);value=(row[3],row[4],row[6])
            if key in keys and keys[key]!=value: raise ValueError('Conflicting duplicate within candidate batch')
            keys[key]=value
    if len(keys)!=sum(map(len,batches)): raise ValueError('Duplicate source edition observation')
    return catalog,batches,keys

def load_lab(conn,catalog,batches,expected):
    cols=('serie','fuente','frecuencia','unidad','moneda','base','definicion','tipo','ambito')
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute("""select current_user,pg_has_role(current_user,'ec022_ingestor','SET'),
              pg_has_role(current_user,'ec022_ingestor','MEMBER WITH ADMIN OPTION'),
              exists(select 1 from pg_auth_members m where m.roleid='ec022_ingestor'::regrole
                and m.member=(select oid from pg_roles where rolname=current_user)
                and m.grantor=(select oid from pg_roles where rolname=current_user)),
              has_function_privilege('anon','public.ec022_ingestar_observacion(text,date,text,numeric,text,timestamptz,date)','execute'),
              has_function_privilege('authenticated','public.ec022_ingestar_observacion(text,date,text,numeric,text,timestamptz,date)','execute'),
              has_function_privilege('service_role','public.ec022_ingestar_observacion(text,date,text,numeric,text,timestamptz,date)','execute')""")
            user,can_set,can_admin,self_edge,*public_exec=cur.fetchone()
            if user!='postgres' or any(public_exec): raise PermissionError('Unexpected lab identity or writer exposure')
            if not can_set and not can_admin: raise PermissionError('Lab administrator cannot temporarily assume ingestor')
            for item in catalog:
                values=tuple(item[k] for k in cols)
                cur.execute('insert into public.ec022_series (serie,fuente,frecuencia,unidad,moneda,base,definicion,tipo,ambito) values (%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict (serie) do nothing',values)
                cur.execute('select serie,fuente,frecuencia,unidad,moneda,base,definicion,tipo,ambito from public.ec022_series where serie=%s',(item['serie'],))
                if cur.fetchone()!=values: raise ValueError('Existing catalog metadata differs: '+item['serie'])
    def assume(cur):
        if not can_set:
            cur.execute('grant ec022_ingestor to current_user with set true' + ('' if self_edge else ', inherit false'))
        cur.execute('set local role ec022_ingestor')
    def restore(cur):
        cur.execute('reset role')
        if not can_set:
            cur.execute('revoke set option for ec022_ingestor from current_user' if self_edge else 'revoke ec022_ingestor from current_user')
    totals={'inserted':0,'no_change':0}
    for rows in batches:
        for start in range(0,len(rows),200):
            with conn.transaction():
                with conn.cursor() as cur:
                    assume(cur)
                    result=write(conn,rows[start:start+200])
                    restore(cur)
            for k in totals:totals[k]+=result[k]
    with conn.transaction():
        with conn.cursor() as cur:
            assume(cur)
            cur.execute('select serie,periodo,fuente_sha256,valor,fuente_url,fecha_publicacion from public.ec022_observaciones where serie=any(%s)',([x['serie'] for x in catalog],))
            actual={(r[0],r[1],r[2]):(r[3],r[4],r[5]) for r in cur.fetchall()}
            for key,value in expected.items():
                if actual.get(key)!=value: raise ValueError('Stored observation differs from source candidate')
            restore(cur)
            return {**totals,'verified_candidates':len(expected),'additional_preserved_editions':len(set(actual)-set(expected))}

def main():
    if os.environ.get('EC022_LAB_PROJECT')!='ec022lab08f2e7bbd3db': raise SystemExit('Wrong or missing lab identity')
    dsn=os.environ.get('EC022_TEST_DSN','');parts=conninfo_to_dict(dsn)
    if parts.get('host') not in ('localhost','127.0.0.1','::1') or not parts.get('port') or parts.get('user')!='postgres' or parts.get('dbname')!='postgres':
        raise SystemExit('Refusing non-local or unexpected database')
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('file_dir',type=Path);p.add_argument('api_dir',type=Path)
    p.add_argument('--update-files',type=Path);p.add_argument('--update-api',type=Path);p.add_argument('--apply',action='store_true');a=p.parse_args()
    catalog,batches,expected=load_batches(a.file_dir,a.api_dir,a.update_files,a.update_api)
    if not a.apply:
        print(json.dumps({'catalog':len(catalog),'candidate_observations':len(expected),'writes':False}));return
    try:
        with psycopg.connect(dsn,autocommit=True) as conn: result=load_lab(conn,catalog,batches,expected)
    except Exception as exc:
        # Avoid printing connection strings or credentials.
        raise SystemExit(f'Lab load failed; the current batch rolled back, prior batches may be committed: {type(exc).__name__}') from None
    print(json.dumps(result))

if __name__=='__main__':main()
