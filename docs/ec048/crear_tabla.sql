-- EC-048 | Tabla de producción mensual de petróleo y gas. NO se ejecuta sola: la corre Tomy en Supabase.
-- Crea una tabla nueva y le da al usuario del robot permiso para leer y agregar, sin modificar ni borrar.
begin;

create table public.energia_produccion_oficial (
  periodo date not null check (extract(day from periodo) = 1),
  publicado date not null check (publicado > periodo),
  petroleo_m3 integer not null check (petroleo_m3 between 1000000 and 15000000),
  petroleo_nc_m3 integer not null check (petroleo_nc_m3 > 0 and petroleo_nc_m3 <= petroleo_m3),
  gas_mm3 integer not null check (gas_mm3 between 2000000 and 15000000),
  gas_nc_mm3 integer not null check (gas_nc_mm3 > 0 and gas_nc_mm3 <= gas_mm3),
  cargado_en timestamptz not null default now(),
  primary key (periodo, publicado)
);
comment on table public.energia_produccion_oficial is
  'EC-048. SESCO, Secretaría de Energía. Petróleo en m3 y gas en miles de m3 por mes; _nc: parte no convencional. Una corrección agrega otra fila: vale la de "publicado" más nuevo.';

alter table public.energia_produccion_oficial enable row level security;
revoke all on public.energia_produccion_oficial from anon, authenticated;
grant select on public.energia_produccion_oficial to anon, authenticated;
grant select, insert on public.energia_produccion_oficial to ec021_agro_fob_writer;

create policy energia_produccion_lectura on public.energia_produccion_oficial
  for select to anon, authenticated, ec021_agro_fob_writer using (true);
create policy energia_produccion_carga on public.energia_produccion_oficial
  for insert to ec021_agro_fob_writer
  with check (publicado <= (now() at time zone 'America/Argentina/Buenos_Aires')::date + 1);

commit;

-- Reversión: el archivo oficial permite volver a cargar todo.
-- drop table public.energia_produccion_oficial;
