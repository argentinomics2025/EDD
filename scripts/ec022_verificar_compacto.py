"""Compare every archived appearance and semantic revision with the lab DB."""
import argparse
import json
import os
import psycopg
from psycopg.conninfo import conninfo_to_dict
from scripts.ec022_escritor_normalizado import collect,sources
from scripts.ec022_manifiestos_compactos import build,verify_batch
from scripts.ec022_normalizar_candidatos import observation_key


def main():
    p=argparse.ArgumentParser();p.add_argument('archive');p.add_argument('manifest');p.add_argument('file_old');p.add_argument('file_new');p.add_argument('api_old');p.add_argument('api_new');p.add_argument('--provenance',required=True);a=p.parse_args()
    files=sources(a.archive,a.manifest);_,batches=collect([a.file_old,a.file_new],[a.api_old,a.api_new]);manifests=build(a.provenance,batches,files,a.manifest)
    expected={};downloads={};occurrences=0
    for batch,(sha,path) in zip(batches,manifests,strict=True):
        verify_batch(path,batch,a.manifest,files[batch[0][2]])
        for serie,period,raw,value,url,at,published in batch:
            h=observation_key(serie,period,value,published);key=(serie,period,h);content=(value,published)
            if key in expected and expected[key]!=content:raise ValueError('Semantic collision')
            expected[key]=content;downloads[(raw,url,at)]=(a.manifest,files[raw],sha,'ec022-procedencia-v1');occurrences+=1
    if (occurrences,len(expected),len(downloads))!=(59572,29405,48):raise ValueError('Unexpected candidate coverage')
    dsn=os.environ.get('EC022_TEST_DSN','');parts=conninfo_to_dict(dsn)
    if os.environ.get('EC022_LAB_PROJECT')!='ec022lab08f2e7bbd3db' or parts.get('host') not in ('127.0.0.1','localhost','::1') or parts.get('dbname')!='postgres' or parts.get('user')!='postgres' or not parts.get('port'):raise SystemExit('Unexpected laboratory identity')
    with psycopg.connect(dsn) as conn,conn.cursor() as q:
        q.execute('select serie,periodo,huella,valor,fecha_publicacion from ec022_privado.revisiones_v2')
        actual={(s,p,h):(v,f) for s,p,h,v,f in q.fetchall()}
        q.execute('select fuente_sha256,fuente_url,recuperado,archivo_manifiesto,archivo_ruta,procedencia_sha256,procedencia_version from ec022_privado.descargas_v2')
        actual_downloads={(h,u,t):(m,r,p,v) for h,u,t,m,r,p,v in q.fetchall()}
    if any(actual.get(k)!=v for k,v in expected.items()) or any(actual_downloads.get(k)!=v for k,v in downloads.items()):raise SystemExit('Stored values or source provenance differ')
    print(json.dumps({'verified_appearances':occurrences,'verified_revisions':len(expected),'verified_downloads':len(downloads),'additional_preserved_revisions':len(set(actual)-set(expected))}))


if __name__=='__main__':main()
