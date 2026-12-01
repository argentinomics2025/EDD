-- Incremental, additive EC-022 storage. Legacy observations remain untouched.
create table ec022_privado.descargas_v2 (
 id bigint generated always as identity primary key,
 fuente_sha256 text not null check (fuente_sha256 ~ '^[0-9a-f]{64}$'),
 fuente_url text not null check (fuente_url ~ '^https://(api\.bcra\.gob\.ar|www\.bcra\.gob\.ar|www\.indec\.gob\.ar|sitioanterior\.indec\.gob\.ar|www\.argentina\.gob\.ar|infra\.datos\.gob\.ar)/'),
 recuperado timestamptz not null,
 archivo_manifiesto text not null check (archivo_manifiesto ~ '^[0-9a-f]{64}$'),
 archivo_ruta text not null check (archivo_ruta<>''),
 procedencia_sha256 text not null check (procedencia_sha256 ~ '^[0-9a-f]{64}$'),
 procedencia_version text not null check (procedencia_version='ec022-procedencia-v1'),
 unique(fuente_sha256,fuente_url,recuperado)
);
create table ec022_privado.revisiones_v2 (
 serie text not null references public.ec022_series(serie), periodo date not null,
 huella text not null check (huella ~ '^[0-9a-f]{64}$'),
 valor numeric not null check (valor not in ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)),
 fecha_publicacion date, descarga_primera bigint not null references ec022_privado.descargas_v2(id),
 primary key (serie,periodo,huella)
);
alter table ec022_privado.descargas_v2 enable row level security;
alter table ec022_privado.revisiones_v2 enable row level security;
revoke all on ec022_privado.descargas_v2,ec022_privado.revisiones_v2 from public,anon,authenticated,service_role,ec022_ingestor;
revoke all on sequence ec022_privado.descargas_v2_id_seq from public,anon,authenticated,service_role,ec022_ingestor;
grant usage on schema ec022_privado to ec022_escritor_funcion,ec022_ingestor;
grant select,insert on ec022_privado.descargas_v2,ec022_privado.revisiones_v2 to ec022_escritor_funcion;
grant usage,select on sequence ec022_privado.descargas_v2_id_seq to ec022_escritor_funcion;
create policy ec022_descargas_v2_writer on ec022_privado.descargas_v2 for all to ec022_escritor_funcion using (true) with check (true);
create policy ec022_revisiones_v2_writer on ec022_privado.revisiones_v2 for all to ec022_escritor_funcion using (true) with check (true);
create function public.ec022_ingestar_compacto(p_serie text,p_periodo date,p_huella text,p_valor numeric,p_publicacion date,
 p_fuente_sha256 text,p_url text,p_recuperado timestamptz,p_archivo_manifiesto text,p_archivo text,p_procedencia_sha256 text)
returns text language plpgsql security definer set search_path=pg_catalog as $$
declare d ec022_privado.descargas_v2%rowtype; r ec022_privado.revisiones_v2%rowtype; affected integer;
begin
 if p_serie !~ '^[A-Za-z0-9_]{1,80}$' or p_valor is null or p_periodo is null or
 p_huella is distinct from encode(sha256(convert_to('["'||p_serie||'","'||to_char(p_periodo,'YYYY-MM-DD')||'","'||trim_scale(p_valor)::text||'",'||coalesce('"'||to_char(p_publicacion,'YYYY-MM-DD')||'"','null')||']','UTF8')),'hex')
 then raise exception 'EC022_INVALID_SEMANTIC_HASH' using errcode='23514'; end if;
 perform pg_advisory_xact_lock(hashtextextended(p_fuente_sha256||':'||p_url||':'||p_recuperado::text,2));
 insert into ec022_privado.descargas_v2(fuente_sha256,fuente_url,recuperado,archivo_manifiesto,archivo_ruta,procedencia_sha256,procedencia_version)
 values(p_fuente_sha256,p_url,p_recuperado,p_archivo_manifiesto,p_archivo,p_procedencia_sha256,'ec022-procedencia-v1') on conflict (fuente_sha256,fuente_url,recuperado) do nothing;
 select * into strict d from ec022_privado.descargas_v2 where fuente_sha256=p_fuente_sha256 and fuente_url=p_url and recuperado=p_recuperado;
 if d.archivo_manifiesto is distinct from p_archivo_manifiesto or d.archivo_ruta is distinct from p_archivo or d.procedencia_sha256 is distinct from p_procedencia_sha256 then raise exception 'EC022_DOWNLOAD_CONFLICT' using errcode='23505'; end if;
 perform pg_advisory_xact_lock(hashtextextended(p_serie||':'||p_periodo::text,3));
 insert into ec022_privado.revisiones_v2(serie,periodo,huella,valor,fecha_publicacion,descarga_primera)
 values(p_serie,p_periodo,p_huella,p_valor,p_publicacion,d.id) on conflict do nothing;
 get diagnostics affected = row_count;
 select * into strict r from ec022_privado.revisiones_v2 where serie=p_serie and periodo=p_periodo and huella=p_huella;
 if r.valor is distinct from p_valor or r.fecha_publicacion is distinct from p_publicacion then raise exception 'EC022_SEMANTIC_CONFLICT' using errcode='23505'; end if;
 if affected=1 then return 'inserted'; else return 'no_change'; end if;
end $$;
revoke all on function public.ec022_ingestar_compacto(text,date,text,numeric,date,text,text,timestamptz,text,text,text) from public,anon,authenticated,service_role;
grant execute on function public.ec022_ingestar_compacto(text,date,text,numeric,date,text,text,timestamptz,text,text,text) to ec022_ingestor;
grant create on schema public to ec022_escritor_funcion;
grant ec022_escritor_funcion to current_user with set true, inherit false;
alter function public.ec022_ingestar_compacto(text,date,text,numeric,date,text,text,timestamptz,text,text,text) owner to ec022_escritor_funcion;
revoke ec022_escritor_funcion from current_user;
revoke create on schema public from ec022_escritor_funcion;

-- The publication history is separate from source provenance. Approvals are
-- never created by the ingestor and remain hidden from public roles.
create table ec022_privado.aprobaciones_v2 (
 evento bigint generated always as identity primary key,
 serie text not null, periodo date not null, huella text,
 accion text not null check (accion in ('aprobar','revocar')),
 motivo text not null, registrado timestamptz not null default now(),
 check ((accion='aprobar')=(huella is not null)),
 foreign key (serie,periodo,huella) references ec022_privado.revisiones_v2(serie,periodo,huella)
);
create index ec022_aprobaciones_v2_lookup on ec022_privado.aprobaciones_v2(serie,periodo,evento desc);
alter table ec022_privado.aprobaciones_v2 enable row level security;
revoke all on ec022_privado.aprobaciones_v2 from public,anon,authenticated,service_role,ec022_ingestor;
revoke all on sequence ec022_privado.aprobaciones_v2_evento_seq from public,anon,authenticated,service_role,ec022_ingestor;
grant usage on schema ec022_privado to ec022_validador,ec022_lector_aprobaciones;
grant select,insert on ec022_privado.aprobaciones_v2 to ec022_validador;
grant select on ec022_privado.aprobaciones_v2 to ec022_lector_aprobaciones;
grant usage,select on sequence ec022_privado.aprobaciones_v2_evento_seq to ec022_validador;
create policy ec022_aprobaciones_v2_operator on ec022_privado.aprobaciones_v2 for select to ec022_validador,ec022_lector_aprobaciones using (true);
create policy ec022_aprobaciones_v2_insert on ec022_privado.aprobaciones_v2 for insert to ec022_validador with check (true);
create function ec022_privado.ordenar_aprobacion_v2() returns trigger language plpgsql security invoker set search_path=pg_catalog as $$
begin
 perform pg_advisory_xact_lock(hashtextextended(new.serie||':'||new.periodo::text,0));
 new.evento:=nextval('ec022_privado.aprobaciones_v2_evento_seq'::regclass);
 return new;
end $$;
revoke all on function ec022_privado.ordenar_aprobacion_v2() from public,anon,authenticated,service_role;
grant execute on function ec022_privado.ordenar_aprobacion_v2() to ec022_validador;
create trigger ec022_aprobacion_v2_orden before insert on ec022_privado.aprobaciones_v2 for each row execute function ec022_privado.ordenar_aprobacion_v2();
grant usage,create on schema ec022_privado to ec022_lector_aprobaciones;
create function ec022_privado.es_publicada_v2(p_serie text,p_periodo date,p_huella text) returns boolean language sql stable security definer set search_path=pg_catalog as $$
 select coalesce((select a.accion='aprobar' and a.huella=p_huella from ec022_privado.aprobaciones_v2 a where a.serie=p_serie and a.periodo=p_periodo order by a.evento desc limit 1),false)
$$;
revoke all on function ec022_privado.es_publicada_v2(text,date,text) from public,anon,authenticated,service_role;
grant execute on function ec022_privado.es_publicada_v2(text,date,text) to anon,authenticated;
grant ec022_lector_aprobaciones to current_user with set true, inherit false;
alter function ec022_privado.es_publicada_v2(text,date,text) owner to ec022_lector_aprobaciones;
revoke ec022_lector_aprobaciones from current_user;
revoke create on schema ec022_privado from ec022_lector_aprobaciones;
grant usage on schema ec022_privado to anon,authenticated;
grant select on ec022_privado.revisiones_v2 to anon,authenticated,ec022_validador;
create policy ec022_revisiones_v2_publicas on ec022_privado.revisiones_v2 for select to anon,authenticated using (ec022_privado.es_publicada_v2(serie,periodo,huella));
create policy ec022_revisiones_v2_validador on ec022_privado.revisiones_v2 for select to ec022_validador using (true);
create view public.ec022_lectura_v2 with (security_invoker=true) as
 select r.serie,r.periodo,r.valor::text as valor,r.huella,r.fecha_publicacion,
 s.fuente,s.frecuencia,s.unidad,s.moneda,s.base,s.definicion,s.tipo,s.ambito
 from ec022_privado.revisiones_v2 r join public.ec022_series s on s.serie=r.serie;
revoke all on public.ec022_lectura_v2 from public,anon,authenticated,service_role;
grant select on public.ec022_lectura_v2 to anon,authenticated;
