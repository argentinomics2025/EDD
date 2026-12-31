-- Candidate EC-022 read contract. Validate in isolated Supabase before rollout.
create view public.ec022_lectura_v1 with (security_invoker=true) as
select o.serie, o.periodo, o.valor::text as valor,
       s.fuente, s.frecuencia, s.unidad, s.moneda, s.base,
       s.definicion, s.tipo, s.ambito,
       o.fuente_url, o.fuente_sha256, o.recuperado, o.fecha_publicacion
from public.ec022_observaciones o
join public.ec022_series s on s.serie=o.serie;
revoke all on public.ec022_lectura_v1 from public, anon, authenticated;
grant select on public.ec022_lectura_v1 to anon, authenticated;
