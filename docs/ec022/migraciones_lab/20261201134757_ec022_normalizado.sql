-- NOT APPROVED FOR APPLICATION: measured provenance growth exceeds budget.
-- EC-022: additive migration. Preserve all prior observations and approvals.
-- The archive manifest and file must be verified before calling the writer.
do $$ begin raise exception 'EC022_CAPACITY_BLOCK: redesign provenance before applying'; end $$;
create table ec022_privado.descargas (
 id bigint generated always as identity primary key,
 fuente_sha256 text not null check (fuente_sha256 ~ '^[0-9a-f]{64}$'),
 fuente_url text not null check (fuente_url ~ '^https://(api\.bcra\.gob\.ar|www\.bcra\.gob\.ar|www\.indec\.gob\.ar|sitioanterior\.indec\.gob\.ar|www\.argentina\.gob\.ar|infra\.datos\.gob\.ar)/'),
 recuperado timestamptz not null,
 manifiesto_sha256 text not null check (manifiesto_sha256 ~ '^[0-9a-f]{64}$'),
 archivo text not null check (archivo <> ''),
 unique (fuente_sha256,fuente_url,recuperado)
);
create table ec022_privado.revisiones (
 serie text not null references public.ec022_series(serie), periodo date not null,
 huella text not null check (huella ~ '^[0-9a-f]{64}$'),
 valor numeric not null check (valor not in ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)),
 fecha_publicacion date,
 primary key (serie,periodo,huella)
);
create table ec022_privado.procedencias (
 descarga_id bigint not null references ec022_privado.descargas(id),
 serie text not null, periodo date not null, huella text not null,
 primary key (descarga_id,serie,periodo),
 foreign key (serie,periodo,huella) references ec022_privado.revisiones(serie,periodo,huella)
);
create index ec022_procedencias_revision on ec022_privado.procedencias(serie,periodo,huella);
alter table ec022_privado.descargas enable row level security;
alter table ec022_privado.revisiones enable row level security;
alter table ec022_privado.procedencias enable row level security;
revoke all on ec022_privado.descargas,ec022_privado.revisiones,ec022_privado.procedencias from public,anon,authenticated,service_role,ec022_ingestor;
revoke all on sequence ec022_privado.descargas_id_seq from public,anon,authenticated,service_role,ec022_ingestor;
grant usage on schema ec022_privado to ec022_escritor_funcion,ec022_ingestor;
grant select,insert on ec022_privado.descargas,ec022_privado.revisiones,ec022_privado.procedencias to ec022_escritor_funcion;
grant usage,select on sequence ec022_privado.descargas_id_seq to ec022_escritor_funcion;
create policy ec022_descargas_escritor on ec022_privado.descargas for all to ec022_escritor_funcion using (true) with check (true);
create policy ec022_revisiones_escritor on ec022_privado.revisiones for all to ec022_escritor_funcion using (true) with check (true);
create policy ec022_procedencias_escritor on ec022_privado.procedencias for all to ec022_escritor_funcion using (true) with check (true);
create function public.ec022_ingestar_revision(p_serie text,p_periodo date,p_huella text,p_valor numeric,p_publicacion date,
 p_fuente_sha256 text,p_url text,p_recuperado timestamptz,p_manifiesto text,p_archivo text)
returns text language plpgsql security definer set search_path=pg_catalog as $$
declare d ec022_privado.descargas%rowtype; r ec022_privado.revisiones%rowtype; existing text; inserted boolean; affected integer;
begin
 if p_serie !~ '^[A-Za-z0-9_]{1,80}$' or p_valor is null or p_periodo is null or
    p_huella is distinct from encode(sha256(convert_to(
      '["'||p_serie||'","'||to_char(p_periodo,'YYYY-MM-DD')||'","'||trim_scale(p_valor)::text||'",'||
      coalesce('"'||to_char(p_publicacion,'YYYY-MM-DD')||'"','null')||']','UTF8')),'hex')
 then raise exception 'EC022_INVALID_SEMANTIC_HASH' using errcode='23514'; end if;
 -- Lock order is download then period, preventing duplicate writes and deadlocks.
 perform pg_advisory_xact_lock(hashtextextended(p_fuente_sha256||':'||p_url||':'||p_recuperado::text,2));
 insert into ec022_privado.descargas(fuente_sha256,fuente_url,recuperado,manifiesto_sha256,archivo)
 values(p_fuente_sha256,p_url,p_recuperado,p_manifiesto,p_archivo) on conflict (fuente_sha256,fuente_url,recuperado) do nothing;
 select * into strict d from ec022_privado.descargas where fuente_sha256=p_fuente_sha256 and fuente_url=p_url and recuperado=p_recuperado;
 if d.manifiesto_sha256 is distinct from p_manifiesto or d.archivo is distinct from p_archivo then raise exception 'EC022_DOWNLOAD_CONFLICT' using errcode='23505'; end if;
 perform pg_advisory_xact_lock(hashtextextended(p_serie||':'||p_periodo::text,3));
 insert into ec022_privado.revisiones(serie,periodo,huella,valor,fecha_publicacion)
 values(p_serie,p_periodo,p_huella,p_valor,p_publicacion) on conflict do nothing;
 get diagnostics affected = row_count;
 inserted := affected = 1;
 select * into strict r from ec022_privado.revisiones where serie=p_serie and periodo=p_periodo and huella=p_huella;
 if r.valor is distinct from p_valor or r.fecha_publicacion is distinct from p_publicacion then raise exception 'EC022_SEMANTIC_CONFLICT' using errcode='23505'; end if;
 insert into ec022_privado.procedencias(descarga_id,serie,periodo,huella) values(d.id,p_serie,p_periodo,p_huella) on conflict do nothing;
 select huella into strict existing from ec022_privado.procedencias where descarga_id=d.id and serie=p_serie and periodo=p_periodo;
 if existing is distinct from p_huella then raise exception 'EC022_SOURCE_CONFLICT' using errcode='23505'; end if;
 if inserted then return 'inserted'; else return 'no_change'; end if;
end $$;
revoke all on function public.ec022_ingestar_revision(text,date,text,numeric,date,text,text,timestamptz,text,text) from public,anon,authenticated,service_role;
grant execute on function public.ec022_ingestar_revision(text,date,text,numeric,date,text,text,timestamptz,text,text) to ec022_ingestor;
grant create on schema public to ec022_escritor_funcion;
grant ec022_escritor_funcion to current_user with set true, inherit false;
alter function public.ec022_ingestar_revision(text,date,text,numeric,date,text,text,timestamptz,text,text) owner to ec022_escritor_funcion;
revoke ec022_escritor_funcion from current_user;
revoke create on schema public from ec022_escritor_funcion;
