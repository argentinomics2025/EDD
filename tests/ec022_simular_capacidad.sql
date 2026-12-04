-- PostgreSQL isolated cluster only. Models future storage in temporary tables.
-- Inputs are existing real observations; simulated future values are not official.
\set ON_ERROR_STOP on
begin;
create temporary table d (id bigint generated always as identity primary key, hash text not null, url text not null, recuperado timestamptz not null, unique(hash,url,recuperado));
create temporary table o (serie text not null, periodo date not null, huella text not null, valor numeric not null, publicacion date, descarga bigint not null, primary key(serie,periodo,huella));
create temporary table a (evento bigint generated always as identity primary key, serie text not null, periodo date not null, huella text, accion text not null, motivo text not null, registrado timestamptz not null default now());
create index on a (serie,periodo,evento desc);
insert into d(hash,url,recuperado) select distinct fuente_sha256,fuente_url,recuperado from public.ec022_observaciones;
insert into o(serie,periodo,huella,valor,publicacion,descarga)
select distinct on (x.serie,x.periodo,x.valor,x.fecha_publicacion)
 x.serie,x.periodo,repeat(md5(x.serie||x.periodo::text||x.valor::text||coalesce(x.fecha_publicacion::text,'')),2),x.valor,x.fecha_publicacion,d.id
from public.ec022_observaciones x join d on d.hash=x.fuente_sha256 and d.url=x.fuente_url and d.recuperado=x.recuperado
order by x.serie,x.periodo,x.valor,x.fecha_publicacion,x.recuperado,d.id;
insert into a(serie,periodo,huella,accion,motivo)
select distinct on (serie,periodo) serie,periodo,huella,'aprobar','Verificacion de fuente oficial' from o order by serie,periodo,huella;
create temporary table measurements(months int, downloads bigint, revisions bigint, approvals bigint, download_bytes bigint, revision_bytes bigint, approval_bytes bigint);
create function pg_temp.measure(n int) returns void language sql as $$
insert into measurements select n,(select count(*) from d),(select count(*) from o),(select count(*) from a),pg_total_relation_size('d'),pg_total_relation_size('o'),pg_total_relation_size('a');
$$;
create function pg_temp.grow(first_day int,last_day int) returns void language plpgsql as $$
begin
 -- Fourteen download records each day; hashes/URLs and timestamps mimic raw-page metadata.
 insert into d(hash,url,recuperado)
 select md5('download'||i||':'||j)||md5('raw'||i||':'||j),
 'https://api.bcra.gob.ar/estadisticas/v4.0/Monetarias/30?Desde=2002-02-02&Hasta=2026-12-01&Limit=1000&Offset='||(j*1000),
 '2026-12-01 12:00:00+00'::timestamptz + i*interval '1 day'+j*interval '1 second'
 from generate_series(first_day,last_day) i cross join generate_series(1,14) j;
 -- Two daily series, twenty monthly observations and ten monthly revised values.
 insert into o(serie,periodo,huella,valor,publicacion,descarga)
 select 'sim_daily_'||j, '2026-12-01'::date+i,repeat(md5(i::text||':'||j),2),i+j,null,(select min(id) from d)
 from generate_series(first_day,last_day) i cross join generate_series(1,2) j;
 insert into o(serie,periodo,huella,valor,publicacion,descarga)
 select 'sim_month_'||(case when j>20 then j-20 else j end),'2026-12-01'::date+i,repeat(md5(i::text||':'||j),2),i+j,null,(select min(id) from d)
 from generate_series(first_day,last_day) i cross join generate_series(1,30) j where i%30=0;
 insert into a(serie,periodo,huella,accion,motivo)
 select serie,periodo,huella,'aprobar','Verificacion de fuente oficial' from o where serie like 'sim_%' and periodo > '2026-12-01'::date+first_day-1 and periodo <= '2026-12-01'::date+last_day;
end $$;
select pg_temp.measure(0);
select pg_temp.grow(1,365);
select pg_temp.measure(12);
select pg_temp.grow(366,1095);
select pg_temp.measure(36);
select *,download_bytes+revision_bytes+approval_bytes as total_bytes from measurements order by months;
rollback;
