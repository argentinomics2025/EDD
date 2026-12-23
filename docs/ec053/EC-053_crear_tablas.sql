-- EC-053 | Tablas de socios y rubros del ICA. Solo creación; no modifica tablas existentes.
-- Ejecutar a mano en el SQL Editor de argentinomics-db.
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
grant select, insert on public.comex_socios_mes, public.comex_rubros_mes to ec021_comex_writer;
create policy "robot inserta" on public.comex_socios_mes for insert to ec021_comex_writer with check (true);
create policy "robot inserta" on public.comex_rubros_mes for insert to ec021_comex_writer with check (true);
create policy "robot lee" on public.comex_socios_mes for select to ec021_comex_writer using (true);
create policy "robot lee" on public.comex_rubros_mes for select to ec021_comex_writer using (true);
