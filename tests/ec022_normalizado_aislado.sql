\set ON_ERROR_STOP on
begin;
do $$ begin
 if has_function_privilege('anon','public.ec022_ingestar_revision(text,date,text,numeric,date,text,text,timestamptz,text,text)','execute')
 or has_function_privilege('authenticated','public.ec022_ingestar_revision(text,date,text,numeric,date,text,text,timestamptz,text,text)','execute')
 or has_function_privilege('service_role','public.ec022_ingestar_revision(text,date,text,numeric,date,text,text,timestamptz,text,text)','execute')
 or has_table_privilege('ec022_ingestor','ec022_privado.revisiones','insert') then raise exception 'EC022 unsafe privileges'; end if;
end $$;
do $$ begin
 if not pg_has_role(current_user,'ec022_ingestor','SET') then
   if not pg_has_role(current_user,'ec022_ingestor','MEMBER WITH ADMIN OPTION') then raise exception 'SET ROLE unavailable'; end if;
   grant ec022_ingestor to current_user with set true, inherit false;
 end if;
end $$;
set local role ec022_ingestor;
do $$ declare x text; h1 text:=encode(sha256(convert_to('["bcra_uva","1900-01-01","1",null]','UTF8')),'hex'); h2 text:=encode(sha256(convert_to('["bcra_uva","1900-01-01","2",null]','UTF8')),'hex'); begin
 x:=public.ec022_ingestar_revision('bcra_uva','1900-01-01',h1,1,null,repeat('1',64),'https://api.bcra.gob.ar/1','2026-01-01Z',repeat('f',64),'uno');
 if x<>'inserted' then raise exception 'Expected inserted'; end if;
 x:=public.ec022_ingestar_revision('bcra_uva','1900-01-01',h1,1.00,null,repeat('1',64),'https://api.bcra.gob.ar/1','2026-01-01Z',repeat('f',64),'uno');
 if x<>'no_change' then raise exception 'Expected no_change'; end if;
 x:=public.ec022_ingestar_revision('bcra_uva','1900-01-01',h2,2,null,repeat('2',64),'https://api.bcra.gob.ar/2','2026-01-02Z',repeat('f',64),'dos');
 if x<>'inserted' then raise exception 'Expected revision'; end if;
 x:=public.ec022_ingestar_revision('bcra_uva','1900-01-01',h1,1,null,repeat('3',64),'https://api.bcra.gob.ar/3','2026-01-03Z',repeat('f',64),'tres');
 if x<>'no_change' then raise exception 'Expected reversal of value'; end if;
 begin
  perform public.ec022_ingestar_revision('bcra_uva','1900-01-01',h1,3,null,repeat('4',64),'https://api.bcra.gob.ar/4','2026-01-04Z',repeat('f',64),'cuatro');
  raise exception 'Missing semantic conflict';
 exception when check_violation then null; end;
end $$;
reset role;
do $$ begin
 if (select count(*) from ec022_privado.revisiones where serie='bcra_uva' and periodo='1900-01-01')<>2 then raise exception 'Wrong revision count'; end if;
 if (select count(*) from ec022_privado.procedencias where serie='bcra_uva' and periodo='1900-01-01')<>3 then raise exception 'Wrong provenance count'; end if;
 if exists(select 1 from ec022_privado.descargas where fuente_sha256=repeat('4',64)) then raise exception 'Conflict did not roll back'; end if;
end $$;
rollback;
