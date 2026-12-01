"""Exercise published official observations through local REST and revoke them."""
import json
import os
import re
from decimal import Decimal
from urllib.parse import urlencode,urlsplit
from urllib.request import Request,urlopen
import psycopg
from psycopg.conninfo import conninfo_to_dict
from scripts.ec022_cargar_laboratorio import api_batches


def fixture_provenance(series,source,frequency,unit,currency,base,definition,kind,scope,legacy,period,digest,value,url):
    """Accept only complete signatures emitted by the recorded test generators."""
    historical=(series=='test' or bool(re.fullmatch(r'ec022_test_[0-9a-f]{12}',series)))
    if legacy and historical:
        return (source==series and frequency=='monthly' and unit=='index' and currency is None
                and base==series and definition==series and kind is None and scope is None
                and str(period)=='2020-01-01' and url=='https://example.test'
                and ((digest=='a'*64 and value==Decimal('100')) or (digest=='b'*64 and value==Decimal('101'))))
    compact=(series=='ec022_synthetic_test' and definition=='Solo prueba transaccional') or (bool(re.fullmatch(r'ec022_test_[0-9a-f]{16}',series)) and definition=='Prueba sintetica de concurrencia')
    return (not legacy and compact and source=='test' and frequency=='diaria' and unit=='indice'
            and currency is None and base is None and kind=='nivel' and scope=='general'
            and str(period)=='1900-01-01' and value==Decimal('1') and url=='https://api.bcra.gob.ar/test')


def main():
    dsn=os.environ.get('EC022_TEST_DSN','');d=conninfo_to_dict(dsn);api=os.environ.get('EC022_API_URL','');u=urlsplit(api);key=os.environ.get('EC022_ANON_KEY','')
    if os.environ.get('EC022_LAB_PROJECT')!='ec022lab08f2e7bbd3db' or d.get('host') not in ('localhost','127.0.0.1','::1') or d.get('dbname')!='postgres' or d.get('user')!='postgres' or not d.get('port') or u.scheme!='http' or u.hostname not in ('localhost','127.0.0.1','::1') or not key:raise SystemExit('Unexpected local lab identity')
    rows,_=api_batches(os.environ['EC022_BCRA_DIR']);candidates=[row for batch in rows for row in batch if (row[0],str(row[1])) in [('bcra_uva','2016-03-31'),('bcra_cer','2002-02-02')]]
    if len(candidates)!=2:raise ValueError('Official benchmark rows unavailable')
    def rest(params,table='ec022_lectura_v2'):
        request=Request(api.rstrip('/')+'/rest/v1/'+table+'?'+urlencode(params),headers={'apikey':key,'Authorization':'Bearer '+key})
        with urlopen(request,timeout=20) as response:return json.load(response)
    with psycopg.connect(dsn,autocommit=True) as conn:
        with conn.cursor() as q:
            q.execute("select pg_has_role(current_user,'ec022_validador','SET'),pg_has_role(current_user,'ec022_validador','MEMBER WITH ADMIN OPTION'),exists(select 1 from pg_auth_members m where m.roleid='ec022_validador'::regrole and m.member=(select oid from pg_roles where rolname=current_user) and m.grantor=(select oid from pg_roles where rolname=current_user))")
            can_set,can_admin,edge=q.fetchone()
            if not can_set and not can_admin:raise PermissionError('Validator SET unavailable')
        def decision(serie,period,huella,action,legacy=False,reason='Validacion REST local, datos oficiales'):
            with conn.transaction(),conn.cursor() as q:
                if not can_set:q.execute('grant ec022_validador to current_user with set true'+('' if edge else ', inherit false'))
                q.execute('set local role ec022_validador')
                if legacy:q.execute('insert into public.ec022_aprobaciones(serie,periodo,fuente_sha256,accion,motivo) values (%s,%s,%s,%s,%s)',(serie,period,huella,action,reason))
                else:q.execute('insert into ec022_privado.aprobaciones_v2(serie,periodo,huella,accion,motivo) values (%s,%s,%s,%s,%s)',(serie,period,huella,action,reason))
                q.execute('reset role')
                if not can_set:q.execute('revoke set option for ec022_validador from current_user' if edge else 'revoke ec022_validador from current_user')
        with conn.cursor() as q:
            q.execute("select r.rolname from pg_auth_members m join pg_roles r on r.oid=m.roleid where m.member=(select oid from pg_roles where rolname=current_user) and m.grantor=(select oid from pg_roles where rolname=current_user) and m.set_option and r.rolname in ('anon','ec022_ingestor','ec022_validador') order by r.rolname")
            leftover=q.fetchall()
            if leftover:raise PermissionError('Unexpected temporary SET grants: '+','.join(x[0] for x in leftover))
        print('Temporary self-granted SET permissions: none')
        # Resolve remnants of an interrupted prior test before inspecting fixtures.
        for serie,period,_,_,_,_,_ in candidates:
            with conn.cursor() as q:
                q.execute('select accion,motivo from ec022_privado.aprobaciones_v2 where serie=%s and periodo=%s order by evento desc limit 1',(serie,period));last=q.fetchone()
            if last==('aprobar','Validacion REST local, datos oficiales'):
                print('Revoking interrupted temporary approval:',serie,period,flush=True)
                decision(serie,period,None,'revocar')
            else:print('Prior temporary approval status:',serie,period,last[0] if last else 'none',flush=True)
        # List exact approved fixtures in each model, and revoke only series
        # positively marked as test. Never delete historical rows.
        fixture_names=set()
        for table,legacy in [('public.ec022_aprobaciones',True),('ec022_privado.aprobaciones_v2',False)]:
            with conn.cursor() as q:
                hash_column='fuente_sha256' if legacy else 'huella'
                q.execute("select distinct on (a.serie,a.periodo) a.serie,a.periodo,a.accion,s.fuente,a."+hash_column+",s.frecuencia,s.unidad,s.moneda,s.base,s.definicion,s.tipo,s.ambito from "+table+" a join public.ec022_series s on s.serie=a.serie where (lower(trim(s.fuente))='test' or a.serie in ('test','ec022_synthetic_test') or a.serie like 'ec022\\_test\\_%' escape '\\') order by a.serie,a.periodo,a.evento desc")
                fixtures=q.fetchall()
            for serie,period,action,source,sha,frequency,unit,currency,base,definition,kind,scope in fixtures:
                fixture_names.add(serie)
                if action=='aprobar':
                    with conn.cursor() as q:
                        if legacy:q.execute('select valor,fuente_url from public.ec022_observaciones where serie=%s and periodo=%s and fuente_sha256=%s',(serie,period,sha))
                        else:q.execute('select r.valor,d.fuente_url from ec022_privado.revisiones_v2 r join ec022_privado.descargas_v2 d on d.id=r.descarga_primera where r.serie=%s and r.periodo=%s and r.huella=%s',(serie,period,sha))
                        evidence=q.fetchone()
                    if not evidence or not fixture_provenance(serie,source,frequency,unit,currency,base,definition,kind,scope,legacy,period,sha,*evidence):raise ValueError('Reserved fixture metadata does not match a recorded generator: '+serie)
                    print('Revoking synthetic approval:',table,serie,period,sha,flush=True)
                    decision(serie,period,None,'revocar',legacy,'Retiro de fixture sintetico del REST local')
        published=[]
        try:
            with conn.cursor() as q:
                for serie,period,_,value,_,_,publication in candidates:
                    q.execute("select huella from ec022_privado.revisiones_v2 r where serie=%s and periodo=%s and valor=%s and fecha_publicacion is not distinct from %s and (select accion from ec022_privado.aprobaciones_v2 a where a.serie=r.serie and a.periodo=r.periodo order by evento desc limit 1) is distinct from 'aprobar'",(serie,period,value,publication))
                    matches=q.fetchall()
                    if len(matches)!=1:raise ValueError('Official benchmark is not uniquely pending; no approval changed')
                    published.append((serie,period,matches[0][0],value))
            for serie,period,h,_ in published:decision(serie,period,h,'aprobar')
            for serie,period,h,value in published:
                got=rest({'select':'serie,periodo,valor,unidad,huella','serie':'eq.'+serie,'periodo':'eq.'+str(period)})
                expected_unit='ARS/UVA' if serie=='bcra_uva' else 'indice'
                if len(got)!=1 or got[0]['huella']!=h or got[0]['periodo']!=str(period) or got[0]['unidad']!=expected_unit or not isinstance(got[0]['valor'],str) or Decimal(got[0]['valor'])!=value:raise ValueError('Official REST value mismatch')
            for table in ('ec022_lectura_v2','ec022_observaciones'):
                for predicate in ('like.ec022_test_*','eq.ec022_synthetic_test','eq.test'):
                    if rest({'select':'serie','serie':predicate,'limit':'1'},table):raise ValueError('Synthetic data publicly visible in '+table)
                for name in fixture_names:
                    if rest({'select':'serie','serie':'eq.'+name,'limit':'1'},table):raise ValueError('Synthetic data publicly visible in '+table+': '+name)
            with conn.cursor() as q:
                q.execute("select serie,periodo from ec022_privado.revisiones_v2 r where serie='bcra_uva' and not exists(select 1 from ec022_privado.aprobaciones_v2 a where a.serie=r.serie and a.periodo=r.periodo) limit 1");pending=q.fetchone()
            if not pending or rest({'select':'serie','serie':'eq.'+pending[0],'periodo':'eq.'+str(pending[1])}):raise ValueError('Pending data exposed or unavailable')
            print('REST: two official approved values, dates, units and pending/synthetic exclusion verified.')
        finally:
            for serie,period,h,_ in published:
                # Revoke only when this exact test approval committed.
                with conn.cursor() as q:
                    q.execute("select accion,huella,motivo from ec022_privado.aprobaciones_v2 where serie=%s and periodo=%s order by evento desc limit 1",(serie,period));last=q.fetchone()
                if last==('aprobar',h,'Validacion REST local, datos oficiales'):decision(serie,period,None,'revocar')
            with conn.cursor() as q:
                q.execute("select count(*) from pg_auth_members m join pg_roles r on r.oid=m.roleid where m.member=(select oid from pg_roles where rolname=current_user) and m.grantor=(select oid from pg_roles where rolname=current_user) and m.set_option and r.rolname in ('anon','ec022_ingestor','ec022_validador')")
                if q.fetchone()[0]:raise PermissionError('Temporary SET permissions remain')
                for serie,period,_,_ in published:
                    q.execute('select accion,motivo from ec022_privado.aprobaciones_v2 where serie=%s and periodo=%s order by evento desc limit 1',(serie,period));last=q.fetchone()
                    if last==('aprobar','Validacion REST local, datos oficiales'):raise RuntimeError('Temporary approval remains: '+serie)
                    print('Final approval status:',serie,period,last[0] if last else 'none',flush=True)
            print('Temporary self-granted SET permissions after test: none',flush=True)

if __name__=='__main__':main()
