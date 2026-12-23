-- EC-051 | Tabla de actividad económica (EMAE, sectores y PBI). NO se ejecuta sola: la corre Tomy en Supabase.
-- Crea una tabla y una vista nuevas, y le da al usuario del robot permiso para leer y agregar, sin modificar ni borrar.
-- No toca emae_historial, emae_sectores ni pbi_argentina.
begin;

create table public.actividad_oficial (
  serie text not null check (serie ~ '^(emae(_sa|_[a-o])?|(pbi|consumo|publico|inversion|exportaciones|importaciones)(_sa)?)$'),
  periodo date not null check (extract(day from periodo) = 1),
  publicado date not null check (publicado > periodo),
  valor numeric(14,4) not null check (valor > 0),
  cargado_en timestamptz not null default now(),
  primary key (serie, periodo, publicado)
);
comment on table public.actividad_oficial is
  'EC-051. INDEC. EMAE: índice 2004=100 por mes; emae_a a emae_o son los sectores. PBI y componentes: millones de pesos de 2004 por trimestre (periodo = primer mes). _sa: sin estacionalidad. Una corrección agrega otra fila: vale la de "publicado" más nuevo.';

alter table public.actividad_oficial enable row level security;
revoke all on public.actividad_oficial from anon, authenticated;
grant select on public.actividad_oficial to anon, authenticated;
grant select, insert on public.actividad_oficial to ec021_agro_fob_writer;

create policy actividad_lectura on public.actividad_oficial
  for select to anon, authenticated, ec021_agro_fob_writer using (true);
create policy actividad_carga on public.actividad_oficial
  for insert to ec021_agro_fob_writer
  with check (publicado <= (now() at time zone 'America/Argentina/Buenos_Aires')::date + 1);

-- Lo que lee el sitio: la última versión de cada dato.
create view public.actividad_vigente with (security_invoker = true) as
  select distinct on (serie, periodo) serie, periodo, publicado, valor
  from public.actividad_oficial
  order by serie, periodo, publicado desc;
revoke all on public.actividad_vigente from anon, authenticated;
grant select on public.actividad_vigente to anon, authenticated;

commit;

-- Reversión: los Excel del INDEC permiten volver a cargar la última versión de todo.
-- drop view public.actividad_vigente;
-- drop table public.actividad_oficial;
