"""Concurrent isolated-lab test; synthetic fixture remains unpublished."""
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import psycopg
from psycopg.conninfo import conninfo_to_dict
from scripts.ec022_normalizar_candidatos import observation_key

def main():
    dsn=os.environ.get('EC022_TEST_DSN','');d=conninfo_to_dict(dsn)
    if os.environ.get('EC022_LAB_PROJECT')!='ec022lab08f2e7bbd3db' or d.get('host') not in ('localhost','127.0.0.1','::1') or d.get('user')!='postgres' or d.get('dbname')!='postgres' or not d.get('port'):raise SystemExit('Unexpected lab')
    name='ec022_test_'+uuid.uuid4().hex[:16];period=date(1900,1,1);sem=observation_key(name,period,'1',None)
    with psycopg.connect(dsn,autocommit=True) as admin:
        with admin.cursor() as q:
            q.execute("select pg_has_role(current_user,'ec022_ingestor','SET'),pg_has_role(current_user,'ec022_ingestor','MEMBER WITH ADMIN OPTION'),exists(select 1 from pg_auth_members m where m.roleid='ec022_ingestor'::regrole and m.member=(select oid from pg_roles where rolname=current_user) and m.grantor=(select oid from pg_roles where rolname=current_user))")
            can_set,can_admin,edge=q.fetchone()
            if not can_set and not can_admin:raise PermissionError('No test-role admin option')
            if not can_set:q.execute('grant ec022_ingestor to current_user with set true'+('' if edge else ', inherit false'))
        try:
            with admin.cursor() as q:q.execute("insert into public.ec022_series(serie,fuente,frecuencia,unidad,definicion,tipo,ambito) values (%s,'test','diaria','indice','Prueba sintetica de concurrencia','nivel','general')",(name,))
            def one(_):
                with psycopg.connect(dsn) as conn,conn.cursor() as q:
                    q.execute('set local role ec022_ingestor')
                    q.execute('select public.ec022_ingestar_compacto(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',(name,period,sem,1,None,'a'*64,'https://api.bcra.gob.ar/test','2026-01-01Z','b'*64,'test', 'c'*64))
                    return q.fetchone()[0]
            with ThreadPoolExecutor(max_workers=8) as pool:results=list(pool.map(one,range(8)))
            if results.count('inserted')!=1 or results.count('no_change')!=7:raise ValueError('Concurrent insert was not idempotent')
            print('Concurrency: 1 inserted, 7 no_change; synthetic fixture remains unpublished.')
        finally:
            if not can_set:
                with admin.cursor() as q:q.execute('revoke set option for ec022_ingestor from current_user' if edge else 'revoke ec022_ingestor from current_user')

if __name__=='__main__':main()
