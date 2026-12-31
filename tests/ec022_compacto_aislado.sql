\set ON_ERROR_STOP on
begin;
do $$ begin
 if has_function_privilege('service_role','public.ec022_ingestar_compacto(text,date,text,numeric,date,text,text,timestamptz,text,text,text)','execute')
 or has_function_privilege('anon','public.ec022_ingestar_compacto(text,date,text,numeric,date,text,text,timestamptz,text,text,text)','execute')
 or has_table_privilege('ec022_ingestor','ec022_privado.revisiones_v2','insert')
 or has_table_privilege('anon','ec022_privado.aprobaciones_v2','select') then raise exception 'Unsafe EC022 privileges'; end if;
end $$;
do $$ declare role_name text; begin
 foreach role_name in array array['ec022_validador','ec022_ingestor','anon'] loop
  if not pg_has_role(current_user,role_name,'SET') then execute format('grant %I to current_user with set true, inherit false',role_name); end if;
 end loop;
end $$;
insert into public.ec022_series(serie,fuente,frecuencia,unidad,definicion,tipo,ambito)
values('ec022_synthetic_test','test','diaria','indice','Solo prueba transaccional','nivel','general');
set local role ec022_ingestor;
select public.ec022_ingestar_compacto('ec022_synthetic_test','1900-01-01',encode(sha256(convert_to('["ec022_synthetic_test","1900-01-01","1",null]','UTF8')),'hex'),1,null,repeat('a',64),'https://api.bcra.gob.ar/test','2026-01-01Z',repeat('b',64),'test',repeat('c',64));
reset role;
set local role anon;
do $$ begin if (select count(*) from public.ec022_lectura_v2)<>0 then raise exception 'Unapproved observations exposed'; end if; end $$;
reset role;
set local role ec022_validador;
insert into ec022_privado.aprobaciones_v2(serie,periodo,huella,accion,motivo)
select serie,periodo,huella,'aprobar','local test' from ec022_privado.revisiones_v2 where serie='ec022_synthetic_test';
reset role;
set local role anon;
do $$ begin if (select count(*) from public.ec022_lectura_v2)<>1 then raise exception 'Approved observation missing'; end if; end $$;
reset role;
rollback;
