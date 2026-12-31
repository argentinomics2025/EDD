-- Additive protection: retain every fixture and approval event, but never expose
-- known synthetic identifiers or series explicitly marked as test via RLS.
create policy ec022_excluir_fixtures_publicas on public.ec022_observaciones
 as restrictive for select to anon,authenticated using (
  serie not in ('test','ec022_synthetic_test')
  and serie not like 'ec022\_test\_%' escape '\'
  and not exists(select 1 from public.ec022_series s where s.serie=ec022_observaciones.serie and lower(trim(s.fuente))='test')
 );
create policy ec022_excluir_fixtures_publicas_v2 on ec022_privado.revisiones_v2
 as restrictive for select to anon,authenticated using (
  serie not in ('test','ec022_synthetic_test')
  and serie not like 'ec022\_test\_%' escape '\'
  and not exists(select 1 from public.ec022_series s where s.serie=revisiones_v2.serie and lower(trim(s.fuente))='test')
 );
