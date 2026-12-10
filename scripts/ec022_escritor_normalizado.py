"""Import verified archived source editions into the EC-022 local laboratory."""
import argparse
import hashlib
import json
import os
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict
from scripts.ec022_archivar_fuentes import SOURCES
from scripts.ec022_archivo_cas import verify
from scripts.ec022_cargar_laboratorio import api_batches
from scripts.ec022_catalogo import load_catalog,validate_series
from scripts.ec022_normalizar_candidatos import observation_key
from scripts.ec022_manifiestos_compactos import build,verify_batch
from scripts.ec022_prepare_archivos import manifest as derive_file
from scripts.ec022_writer_draft import prepare


def collect(file_dirs,api_dirs):
    batches=[]; manifests=[]
    for folder in map(Path,file_dirs):
        for kind,(filename,url) in SOURCES.items():
            raw=(folder/filename).read_bytes()
            data=json.loads((folder/(kind+'.manifest.json')).read_text(encoding='utf8'))
            if data['source_url']!=url or derive_file(kind,raw,data['retrieved_at'])!=data:raise ValueError('Invalid official source manifest')
            batches.append(prepare(data,raw));manifests.append(data)
    for folder in api_dirs:
        rows,items=api_batches(folder);batches.extend(rows);manifests.extend(items)
    catalog=load_catalog();validate_series(catalog,manifests)
    return catalog,batches


def sources(archive,manifest):
    verify(archive,manifest)
    data=json.loads((Path(archive)/'manifests'/(manifest+'.json')).read_bytes())
    files={}
    for item in data['entries']:files.setdefault(item['sha256'],item['path'])
    return files


def ingest(conn,catalog,batches,files,manifest,manifests):
    cols=('serie','fuente','frecuencia','unidad','moneda','base','definicion','tipo','ambito')
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute("select current_user,pg_has_role(current_user,'ec022_ingestor','SET'),pg_has_role(current_user,'ec022_ingestor','MEMBER WITH ADMIN OPTION'),exists(select 1 from pg_auth_members m where m.roleid='ec022_ingestor'::regrole and m.member=(select oid from pg_roles where rolname=current_user) and m.grantor=(select oid from pg_roles where rolname=current_user))")
            user,can_set,can_admin,self_edge=cur.fetchone()
            if user!='postgres' or (not can_set and not can_admin):raise PermissionError('Unexpected lab role')
            for entry in catalog:
                values=tuple(entry[k] for k in cols)
                cur.execute('insert into public.ec022_series (serie,fuente,frecuencia,unidad,moneda,base,definicion,tipo,ambito) values (%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict (serie) do nothing',values)
                cur.execute('select serie,fuente,frecuencia,unidad,moneda,base,definicion,tipo,ambito from public.ec022_series where serie=%s',(entry['serie'],))
                if cur.fetchone()!=values:raise ValueError('Conflicting series metadata')
    stats={'inserted':0,'no_change':0}
    for batch,(provenance,path) in zip(batches,manifests,strict=True):
        verify_batch(path,batch,manifest,files[batch[0][2]])
        for start in range(0,len(batch),100):
            with conn.transaction():
                with conn.cursor() as cur:
                    if not can_set:cur.execute('grant ec022_ingestor to current_user with set true'+('' if self_edge else ', inherit false'))
                    cur.execute('set local role ec022_ingestor')
                    for serie,period,raw_sha,value,url,retrieved,published in batch[start:start+100]:
                        if raw_sha not in files:raise ValueError('Missing archived bytes')
                        sem=observation_key(serie,period,value,published)
                        cur.execute('select public.ec022_ingestar_compacto(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',(serie,period,sem,value,published,raw_sha,url,retrieved,manifest,files[raw_sha],provenance))
                        result=cur.fetchone()[0]
                        if result not in stats:raise ValueError('Unexpected result')
                        stats[result]+=1
                    cur.execute('reset role')
                    if not can_set:cur.execute('revoke set option for ec022_ingestor from current_user' if self_edge else 'revoke ec022_ingestor from current_user')
    return stats


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive',type=Path);p.add_argument('manifest');p.add_argument('file_old',type=Path);p.add_argument('file_new',type=Path);p.add_argument('api_old',type=Path);p.add_argument('api_new',type=Path);p.add_argument('--provenance',type=Path,required=True);p.add_argument('--apply',action='store_true')
    args=p.parse_args();files=sources(args.archive,args.manifest);catalog,batches=collect([args.file_old,args.file_new],[args.api_old,args.api_new])
    manifests=build(args.provenance,batches,files,args.manifest)
    for batch,(sha,path) in zip(batches,manifests,strict=True):verify_batch(path,batch,args.manifest,files[batch[0][2]])
    if not args.apply:print(json.dumps({'source_observations':sum(map(len,batches)),'archived_objects':len(files),'manifests':len(manifests),'writes':False}));return
    if os.environ.get('EC022_COMPACTO_CONTROLES_APROBADOS')!='1':raise SystemExit('Local Supabase security and recovery controls have not been verified')
    dsn=os.environ.get('EC022_TEST_DSN','');parts=conninfo_to_dict(dsn)
    if os.environ.get('EC022_LAB_PROJECT')!='ec022lab08f2e7bbd3db' or parts.get('host') not in ('localhost','127.0.0.1','::1') or not parts.get('port') or parts.get('dbname')!='postgres' or parts.get('user')!='postgres':raise SystemExit('Unexpected laboratory identity')
    try:
        with psycopg.connect(dsn,autocommit=True) as conn:result=ingest(conn,catalog,batches,files,args.manifest,manifests)
    except Exception as exc:raise SystemExit('Import failed; current batch rolled back, earlier batches may be committed: '+type(exc).__name__) from None
    print(json.dumps(result))
if __name__=='__main__':main()
