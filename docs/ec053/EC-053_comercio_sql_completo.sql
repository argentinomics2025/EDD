-- EC-053 | Comercio exterior: todo el SQL en un solo archivo.
-- Ejecutar UNA vez, a mano, en el SQL Editor de argentinomics-db (id fvyzacodrrmlxgzhneyt).
-- Qué hace:
--   1) Crea dos tablas nuevas: comex_socios_mes y comex_rubros_mes (lectura pública).
--   2) Le da al rol compartido ec021_agro_fob_writer (el mismo de Agro, Energía y Actividad)
--      solo SELECT e INSERT sobre esas dos tablas, y lo necesario para que el robot del total
--      mensual (EC-021) lea y agregue un mes en datos_comex y su registro de auditoría.
-- Qué NO hace: no modifica ni borra datos, no da UPDATE ni DELETE, no toca tablas del
--   Laboratorio de Precios ni ninguna tabla existente (solo agrega permisos y políticas).
-- Las condiciones de las políticas de datos_comex y de auditoría son las mismas que ya
--   tiene el rol ec021_comex_writer (solo meses desde octubre 2026, ya cerrados, fuente INDEC).

begin;

-- 1) Tablas nuevas -----------------------------------------------------------------------
create table if not exists public.comex_socios_mes (
  periodo      date    not null,
  pais         text    not null,
  expo_usd_m   numeric,
  expo_var_ia  numeric,
  impo_usd_m   numeric,
  impo_var_ia  numeric,
  saldo_usd_m  numeric,
  primary key (periodo, pais)
);
create table if not exists public.comex_rubros_mes (
  periodo           date not null,
  flujo             text not null check (flujo in ('expo', 'impo')),
  rubro             text not null,
  subrubro          text not null default '',
  valor_usd_m       numeric,
  valor_prev_usd_m  numeric,
  var_ia            numeric,
  acum_usd_m        numeric,
  acum_prev_usd_m   numeric,
  acum_var_ia       numeric,
  primary key (periodo, flujo, rubro, subrubro)
);
alter table public.comex_socios_mes enable row level security;
alter table public.comex_rubros_mes enable row level security;

create policy "lectura publica" on public.comex_socios_mes for select to anon, authenticated using (true);
create policy "lectura publica" on public.comex_rubros_mes for select to anon, authenticated using (true);
grant select on public.comex_socios_mes, public.comex_rubros_mes to anon, authenticated;

-- 2) Permisos mínimos del rol compartido ---------------------------------------------------
-- 2a) Tablas nuevas: leer e insertar.
grant select, insert on public.comex_socios_mes, public.comex_rubros_mes to ec021_agro_fob_writer;
create policy "robot lee" on public.comex_socios_mes for select to ec021_agro_fob_writer using (true);
create policy "robot lee" on public.comex_rubros_mes for select to ec021_agro_fob_writer using (true);
create policy "robot inserta" on public.comex_socios_mes for insert to ec021_agro_fob_writer with check (true);
create policy "robot inserta" on public.comex_rubros_mes for insert to ec021_agro_fob_writer with check (true);

-- 2b) Total mensual (EC-021): leer e insertar el mes nuevo en datos_comex y su auditoría.
grant usage on schema ec021_audit to ec021_agro_fob_writer;
grant select, insert on public.datos_comex to ec021_agro_fob_writer;
grant select, insert on ec021_audit.comex_source_editions to ec021_agro_fob_writer;

create policy ec053_shared_select on public.datos_comex
  for select to ec021_agro_fob_writer using (true);
create policy ec053_shared_insert on public.datos_comex
  for insert to ec021_agro_fob_writer
  with check (fecha >= date '2026-10-01'
              and extract(day from fecha) = 1
              and fecha < (date_trunc('month', current_date))::date);
create policy ec053_shared_log_select on ec021_audit.comex_source_editions
  for select to ec021_agro_fob_writer using (true);
create policy ec053_shared_log_insert on ec021_audit.comex_source_editions
  for insert to ec021_agro_fob_writer
  with check (period >= date '2026-10-01'
              and period < (date_trunc('month', current_date))::date
              and source_url like 'https://www.indec.gob.ar/%');

commit;

-- REVERSIÓN (correr solo si hace falta deshacer todo; las dos tablas nuevas se borran con sus datos):
-- begin;
-- drop policy if exists ec053_shared_log_insert on ec021_audit.comex_source_editions;
-- drop policy if exists ec053_shared_log_select on ec021_audit.comex_source_editions;
-- drop policy if exists ec053_shared_insert on public.datos_comex;
-- drop policy if exists ec053_shared_select on public.datos_comex;
-- revoke select, insert on ec021_audit.comex_source_editions from ec021_agro_fob_writer;
-- revoke select, insert on public.datos_comex from ec021_agro_fob_writer;
-- revoke usage on schema ec021_audit from ec021_agro_fob_writer;
-- drop table if exists public.comex_rubros_mes;
-- drop table if exists public.comex_socios_mes;
-- commit;
