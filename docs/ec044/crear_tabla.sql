-- EC-044 | Tabla de precios diarios de granos. NO se ejecuta sola: la corre Tomy en Supabase.
-- Crea una tabla nueva y le da al usuario del robot permiso para leer y agregar, sin modificar ni borrar.
begin;

create table public.agro_precios_diarios (
  fecha date primary key check (extract(isodow from fecha) < 6),
  soja_ars integer not null, maiz_ars integer not null, trigo_ars integer not null,
  girasol_ars integer not null, sorgo_ars integer not null, cebada_ars integer not null,
  soja_usd smallint not null, maiz_usd smallint not null, trigo_usd smallint not null,
  girasol_usd smallint not null, sorgo_usd smallint not null, cebada_usd smallint not null,
  circular integer not null check (circular > 0),
  cargado_en timestamptz not null default now(),
  check (least(soja_ars, maiz_ars, trigo_ars, girasol_ars, sorgo_ars, cebada_ars) >= 10000),
  check (greatest(soja_ars, maiz_ars, trigo_ars, girasol_ars, sorgo_ars, cebada_ars) <= 100000000),
  check (least(soja_usd, maiz_usd, trigo_usd, girasol_usd, sorgo_usd, cebada_usd) >= 20),
  check (greatest(soja_usd, maiz_usd, trigo_usd, girasol_usd, sorgo_usd, cebada_usd) <= 10000)
);
comment on table public.agro_precios_diarios is
  'EC-044. Por tonelada. _ars: FAS teórico; _usd: FOB oficial. Secretaría de Agricultura. Una fila por día hábil.';

alter table public.agro_precios_diarios enable row level security;
revoke all on public.agro_precios_diarios from anon, authenticated;
grant select on public.agro_precios_diarios to anon, authenticated;
grant select, insert on public.agro_precios_diarios to ec021_agro_fob_writer;

create policy agro_precios_lectura on public.agro_precios_diarios
  for select to anon, authenticated, ec021_agro_fob_writer using (true);
create policy agro_precios_carga on public.agro_precios_diarios
  for insert to ec021_agro_fob_writer
  with check (fecha <= (now() at time zone 'America/Argentina/Buenos_Aires')::date);

commit;

-- Reversión (borra los precios guardados, exportarlos antes):
-- drop table public.agro_precios_diarios;
