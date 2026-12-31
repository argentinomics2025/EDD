-- Read-only measurement of EC-022 relations and versioned observations.
\set ON_ERROR_STOP on
select current_database(), current_setting('server_version') as server_version,
       pg_database_size(current_database()) as database_bytes;
select c.relname, pg_relation_size(c.oid) as heap_bytes,
       pg_indexes_size(c.oid) as index_bytes,
       pg_total_relation_size(c.oid) as total_bytes
from pg_class c join pg_namespace n on n.oid=c.relnamespace
where n.nspname='public' and c.relname in
  ('ec022_series','ec022_observaciones','ec022_aprobaciones')
order by c.relname;
select count(*) as editions, count(distinct (serie,periodo)) as distinct_periods,
       count(*)-count(distinct (serie,periodo)) as additional_editions
from public.ec022_observaciones;
select serie, count(*) as editions, count(distinct periodo) as periods,
       min(periodo) as first_period, max(periodo) as last_period
from public.ec022_observaciones group by serie order by serie;
select count(*) as approval_events from public.ec022_aprobaciones;
