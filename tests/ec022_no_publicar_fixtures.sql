\set ON_ERROR_STOP on
-- Run in an isolated transaction after the first four migrations.
begin;
insert into public.ec022_series(serie,fuente,frecuencia,unidad,definicion,tipo,ambito) values
 ('ec022_synthetic_test','test','diaria','indice','fixture','nivel','general'),
 ('fixture_otra','test','diaria','indice','fixture','nivel','general') on conflict do nothing;
insert into public.ec022_observaciones(serie,periodo,fuente_sha256,valor,fuente_url,recuperado)
 values('ec022_synthetic_test','1900-01-01',repeat('a',64),123,'https://example.test','2026-01-01Z'),
       ('fixture_otra','1900-01-01',repeat('b',64),123,'https://example.test','2026-01-01Z');
insert into public.ec022_aprobaciones(serie,periodo,fuente_sha256,accion,motivo)
 values('ec022_synthetic_test','1900-01-01',repeat('a',64),'aprobar','fixture'),
       ('fixture_otra','1900-01-01',repeat('b',64),'aprobar','fixture');
insert into ec022_privado.descargas_v2(fuente_sha256,fuente_url,recuperado,archivo_manifiesto,archivo_ruta,procedencia_sha256,procedencia_version)
 values(repeat('c',64),'https://api.bcra.gob.ar/test','2026-01-01Z',repeat('d',64),'fixture',repeat('e',64),'ec022-procedencia-v1');
insert into ec022_privado.revisiones_v2(serie,periodo,huella,valor,descarga_primera)
 select 'ec022_synthetic_test','1900-01-01',repeat('f',64),123,id from ec022_privado.descargas_v2 where fuente_sha256=repeat('c',64);
insert into ec022_privado.aprobaciones_v2(serie,periodo,huella,accion,motivo)
 values('ec022_synthetic_test','1900-01-01',repeat('f',64),'aprobar','fixture');
insert into ec022_privado.aprobaciones_v2(serie,periodo,huella,accion,motivo)
 select serie,periodo,huella,'aprobar','official test' from ec022_privado.revisiones_v2 where serie='bcra_uva' and periodo='2016-03-31' limit 1;
set local role anon;
do $$ begin
 if exists(select 1 from public.ec022_observaciones where serie in ('ec022_synthetic_test','fixture_otra')) then raise exception 'Legacy fixture exposed'; end if;
 if exists(select 1 from public.ec022_lectura_v2 where serie='ec022_synthetic_test') then raise exception 'Compact fixture exposed'; end if;
 if not exists(select 1 from public.ec022_lectura_v2 where serie='bcra_uva' and periodo='2016-03-31') then raise exception 'Official approved observation blocked'; end if;
end $$;
rollback;
