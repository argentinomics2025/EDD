-- EC-096 | Permite guardar industria, desempleo y puestos de trabajo por sector en actividad_oficial.
-- NO se ejecuta sola: la corre Tomy en Supabase, ANTES de publicar la versión nueva del robot.
-- Solo cambia la lista de nombres que la tabla acepta. No modifica ni borra datos.
begin;

alter table public.actividad_oficial drop constraint actividad_oficial_serie_check;
alter table public.actividad_oficial add constraint actividad_oficial_serie_check
  check (serie ~ '^(emae(_sa|_[a-o])?|(pbi|consumo|publico|inversion|exportaciones|importaciones)(_sa)?|ipi(_sa)?|desocupacion|puestos_[a-p])$');
comment on table public.actividad_oficial is
  'EC-051 y EC-096. INDEC. EMAE: índice 2004=100 por mes; emae_a a emae_o son los sectores. PBI y componentes: millones de pesos de 2004 por trimestre (periodo = primer mes). ipi: industria, índice 2004=100 por mes. desocupacion: % de la población activa en 31 aglomerados, por trimestre. puestos_a a puestos_p: miles de puestos de trabajo por sector y trimestre. _sa: sin estacionalidad. Una corrección agrega otra fila: vale la de "publicado" más nuevo.';

commit;

-- Reversión: primero volver al robot anterior. Después, borrar las filas nuevas y reponer la lista anterior.
-- delete from public.actividad_oficial where serie ~ '^(ipi|desocupacion|puestos_)';
-- alter table public.actividad_oficial drop constraint actividad_oficial_serie_check;
-- alter table public.actividad_oficial add constraint actividad_oficial_serie_check
--   check (serie ~ '^(emae(_sa|_[a-o])?|(pbi|consumo|publico|inversion|exportaciones|importaciones)(_sa)?)$');
