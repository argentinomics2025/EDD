-- EC-070 | Construcción: tablas de empleo y permisos, todo el SQL en un solo archivo.
-- Ejecutar UNA vez, a mano, en el SQL Editor de argentinomics-db (id fvyzacodrrmlxgzhneyt).
-- Qué hace:
--   1) Crea dos tablas nuevas y chicas: construccion_empleo y construccion_permisos (lectura pública).
--      Con los datos desde enero de 2025 pesan unos pocos KB.
--   2) Le da al rol compartido ec021_agro_fob_writer (el de Agro, Energía, Actividad y Comercio)
--      solo SELECT e INSERT sobre esas dos tablas.
-- Qué NO hace: no modifica ni borra datos, no da UPDATE ni DELETE, no toca tablas existentes
--   (ni del Laboratorio de Precios) y no cambia el robot del ISAC ni su rol.
-- Reversión: drop table public.construccion_empleo, public.construccion_permisos;
--   La página sigue andando sin ellas (usa el archivo guardado).

begin;

create table if not exists public.construccion_empleo (
  fecha           date primary key,
  puestos         numeric not null check (puestos > 0),
  var_interanual  numeric
);
create table if not exists public.construccion_permisos (
  fecha           date primary key,
  m2              numeric not null check (m2 > 0),
  var_interanual  numeric,
  permisos        numeric
);
alter table public.construccion_empleo enable row level security;
alter table public.construccion_permisos enable row level security;

create policy "lectura publica" on public.construccion_empleo for select to anon, authenticated using (true);
create policy "lectura publica" on public.construccion_permisos for select to anon, authenticated using (true);
grant select on public.construccion_empleo, public.construccion_permisos to anon, authenticated;

grant select, insert on public.construccion_empleo, public.construccion_permisos to ec021_agro_fob_writer;
create policy "robot lee" on public.construccion_empleo for select to ec021_agro_fob_writer using (true);
create policy "robot lee" on public.construccion_permisos for select to ec021_agro_fob_writer using (true);
create policy "robot inserta" on public.construccion_empleo for insert to ec021_agro_fob_writer with check (true);
create policy "robot inserta" on public.construccion_permisos for insert to ec021_agro_fob_writer with check (true);

commit;

-- Verificación (solo lectura), después de correr lo anterior:
--   select has_table_privilege('ec021_agro_fob_writer','public.construccion_empleo','UPDATE') as update_empleo,   -- debe dar false
--          has_table_privilege('ec021_agro_fob_writer','public.construccion_permisos','DELETE') as delete_permisos; -- debe dar false
