#requires -Version 7.0
# Only the named existing lab and a new, uniquely named local recovery stack.
# No production connection, reset, deletion or changes to other stacks.
param([Parameter(Mandatory=$true)][string]$RepoPath,[string]$CopiaIndependiente='')
$ErrorActionPreference='Stop';$repo=(Resolve-Path -LiteralPath $RepoPath).Path;$work=Split-Path $repo -Parent
$id='ec022lab08f2e7bbd3db';$lab=Join-Path $work $id;$config=Join-Path $lab 'supabase/config.jsonc';$migrationDir=Join-Path $lab 'supabase/migrations'
$bins='C:/Program Files/PostgreSQL/17/bin';$psql=Join-Path $bins 'psql.exe';$dump=Join-Path $bins 'pg_dump.exe';$restore=Join-Path $bins 'pg_restore.exe'
foreach($p in @($config,$psql,$dump,$restore)){if(!(Test-Path -LiteralPath $p)){throw "Falta $p"}}
if((Get-Content -LiteralPath $config -Raw) -notmatch '"project_id"\s*:\s*"ec022lab08f2e7bbd3db"'){throw 'Identidad de laboratorio incorrecta'}
if(Test-Path (Join-Path $lab 'supabase/.temp/project-ref')){throw 'Laboratorio vinculado a remoto'}
foreach($cmd in @('docker','npx.cmd','python')){if(!(Get-Command $cmd -ErrorAction SilentlyContinue)){throw "Falta $cmd"}}
$vars=@('SUPABASE_EXPERIMENTAL_STACK','PGPASSWORD','PGOPTIONS','EC022_LAB_PROJECT','EC022_TEST_DSN','EC022_API_URL','EC022_ANON_KEY','EC022_BCRA_DIR','PYTHONPATH');$old=@{};foreach($k in $vars){$old[$k]=[Environment]::GetEnvironmentVariable($k,'Process')}
function Check([string]$msg){if($LASTEXITCODE -ne 0){throw $msg}}
function Db([string]$url){$u=[uri]$url;if($u.Host -notin @('localhost','127.0.0.1','::1') -or $u.Port -le 0 -or $u.AbsolutePath.TrimStart('/') -ne 'postgres'){throw 'Base no local'};$a=$u.UserInfo.Split(':',2);if($a.Count -ne 2 -or [uri]::UnescapeDataString($a[0]) -ne 'postgres'){throw 'Identidad de base inesperada'};return $u}
function SetPassword([uri]$u){$env:PGPASSWORD=[uri]::UnescapeDataString($u.UserInfo.Split(':',2)[1])}
function DbArgs([uri]$u){return @('-X','-h',$u.Host,'-p',"$($u.Port)",'-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1')}
try{
 $env:SUPABASE_EXPERIMENTAL_STACK='1';$env:PGOPTIONS='-c timezone=UTC'
 & docker version --format '{{.Server.Version}}';Check 'Docker no disponible'
 $statusText=(& npx.cmd --yes supabase@3.4.0 stack status --workdir $lab --stack $id --output-format json|Out-String);Check 'Laboratorio existente no disponible'
 $status=$statusText|ConvertFrom-Json;$source=Db ([string]$status.env.DB_URL);SetPassword $source;$srcArgs=DbArgs $source
 $api=[uri][string]$status.env.API_URL;if($api.Scheme -ne 'http' -or $api.Host -notin @('localhost','127.0.0.1','::1') -or !$status.env.ANON_KEY){throw 'API local inesperada'}
 $expected=@('20261127232951_ec022_lab_candidate.sql','20261127235222_ec022_acl_correction.sql','20261128000341_ec022_service_role_fix.sql','20261201140915_ec022_procedencia_compacta.sql')
 foreach($name in $expected){$original=Join-Path $repo ('docs/ec022/migraciones_lab/'+$name);$existing=Join-Path $migrationDir $name;if(!(Test-Path $existing) -or (Get-FileHash $existing).Hash -ne (Get-FileHash $original).Hash){throw "Migracion no coincide: $name"};$version=$name.Substring(0,14);$count=(& $psql @srcArgs -t -A -c "select count(*) from supabase_migrations.schema_migrations where version='$version'"|Out-String).Trim();Check 'Historial inaccesible';if($count -ne '1'){throw "Migracion no aplicada: $name"}}
 $fix='20261201154340_ec022_no_publicar_fixtures.sql';$fixSource=Join-Path $repo ('docs/ec022/migraciones_lab/'+$fix);$fixLocal=Join-Path $migrationDir $fix
 $unexpected=@(Get-ChildItem $migrationDir -Filter '*.sql'|Where-Object {$_.Name -notin ($expected+@($fix))});if($unexpected.Count){throw 'Migraciones locales inesperadas; no se aplico ninguna'}
 if(Test-Path $fixLocal){if((Get-FileHash $fixLocal).Hash -ne (Get-FileHash $fixSource).Hash){throw 'Migracion de fixtures distinta'}}else{Copy-Item -LiteralPath $fixSource -Destination $fixLocal}
 $fixCount=(& $psql @srcArgs -t -A -c "select count(*) from supabase_migrations.schema_migrations where version='20261201154340'"|Out-String).Trim();Check 'No se pudo verificar historial de fixtures'
 if($fixCount -eq '0'){& npx.cmd --yes supabase@3.4.0 migration up --workdir $lab --stack $id;Check 'Fallo proteccion incremental de fixtures'}elseif($fixCount -ne '1'){throw 'Historial de fixtures inesperado'}
 $expected+=@($fix)
 $env:EC022_LAB_PROJECT=$id;$env:EC022_TEST_DSN=[string]$status.env.DB_URL;$env:EC022_API_URL=[string]$status.env.API_URL;$env:EC022_ANON_KEY=[string]$status.env.ANON_KEY;$env:EC022_BCRA_DIR=Join-Path $work 'ec022_bcra_20261201'
 if(Test-Path (Join-Path $work 'deps')){$env:PYTHONPATH=Join-Path $work 'deps'}
 Push-Location $repo
 try{& python -m tests.ec022_rest_fuentes_reales;Check 'Fallo prueba REST: verificar revocaciones'}finally{Pop-Location}
 $backupDir=Join-Path $lab 'ec022_recuperacion';New-Item -ItemType Directory -Path $backupDir -Force|Out-Null
 $backup=Join-Path $backupDir ('datos_'+[guid]::NewGuid().ToString('N')+'.dump')
 $tables=@('public.ec022_series','public.ec022_observaciones','public.ec022_aprobaciones','ec022_privado.descargas_v2','ec022_privado.revisiones_v2','ec022_privado.aprobaciones_v2')
 $tableArgs=@();foreach($table in $tables){$tableArgs+=@('-t',$table)}
 & $dump -h $source.Host -p $source.Port -U postgres -d postgres --format=custom --data-only @tableArgs --file $backup;Check 'No se pudo respaldar datos locales'
 & $restore --list $backup|Out-Null;Check 'Respaldo no legible'
 $hash=(Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash;Write-Host "Respaldo local: $backup SHA256=$hash"
 $package=Join-Path $backupDir ('paquete_ec022_'+[guid]::NewGuid().ToString('N')+'.zip')
 $migrationPaths=@();foreach($name in $expected){$migrationPaths+=(Join-Path $repo ('docs/ec022/migraciones_lab/'+$name))}
 Push-Location $repo
 try{& python -m scripts.ec022_paquete_respaldo (Join-Path $work 'ec022_archive_cas') a7c2f7cb6e984f1738f04dd42d1c488b851b82d104a611e73eea987eff5d245f (Join-Path $work 'ec022_manifiestos_compactos_estables') $backup $package @migrationPaths;Check 'Fallo empaquetado y verificacion de respaldo'}finally{Pop-Location}
 Write-Host 'El paquete local no constituye respaldo independiente.'
 $sequences=(& $psql @srcArgs -t -A -c "select (select last_value||','||is_called from public.ec022_aprobaciones_evento_seq)||';'||(select last_value||','||is_called from ec022_privado.descargas_v2_id_seq)||';'||(select last_value||','||is_called from ec022_privado.aprobaciones_v2_evento_seq)"|Out-String).Trim();Check 'No se pudo leer secuencias'
 if($sequences -notmatch '^\d+,(true|false);\d+,(true|false);\d+,(true|false)$'){throw 'Secuencias inesperadas'}
 $checks="select json_build_array((select md5(coalesce(string_agg(md5(row_to_json(t)::text),'' order by serie),'')) from public.ec022_series t),(select md5(coalesce(string_agg(md5(row_to_json(t)::text),'' order by serie,periodo,fuente_sha256),'')) from public.ec022_observaciones t),(select md5(coalesce(string_agg(md5(row_to_json(t)::text),'' order by evento),'')) from public.ec022_aprobaciones t),(select md5(coalesce(string_agg(md5(row_to_json(t)::text),'' order by id),'')) from ec022_privado.descargas_v2 t),(select md5(coalesce(string_agg(md5(row_to_json(t)::text),'' order by serie,periodo,huella),'')) from ec022_privado.revisiones_v2 t),(select md5(coalesce(string_agg(md5(row_to_json(t)::text),'' order by evento),'')) from ec022_privado.aprobaciones_v2 t))::text;"
 $before=(& $psql @srcArgs -t -A -c $checks|Out-String).Trim();Check 'Fallo huella de origen'
 $recoveryId='ec022rec'+[guid]::NewGuid().ToString('N').Substring(0,12);$recovery=Join-Path $work $recoveryId
 if(Test-Path $recovery){throw 'Directorio de recuperacion ya existe'};New-Item -ItemType Directory -Path $recovery|Out-Null
 & npx.cmd --yes supabase@3.4.0 init --workdir $recovery;Check 'Fallo init local de recuperacion'
 if(Test-Path (Join-Path $recovery 'supabase/.temp/project-ref')){throw 'Recuperacion vinculada a remoto'}
 $targetMigration=Join-Path $recovery 'supabase/migrations';New-Item -ItemType Directory -Path $targetMigration -Force|Out-Null
 foreach($name in $expected){Copy-Item -LiteralPath (Join-Path $repo ('docs/ec022/migraciones_lab/'+$name)) -Destination (Join-Path $targetMigration $name)}
 $out=(& npx.cmd --yes supabase@3.4.0 stack start --workdir $recovery --stack $recoveryId --runtime docker --output-format json|Out-String);Check "No se pudo iniciar $recoveryId"
 $newStatus=$out|ConvertFrom-Json;$target=Db ([string]$newStatus.env.DB_URL)
 if($target.Port -eq $source.Port){throw 'Puerto de recuperacion coincide con laboratorio'}
 & npx.cmd --yes supabase@3.4.0 migration up --workdir $recovery --stack $recoveryId;Check 'Fallo aplicacion limpia de migraciones'
 SetPassword $target;$dstArgs=DbArgs $target
 & $psql @dstArgs -c 'alter table public.ec022_aprobaciones disable trigger ec022_aprobacion_orden; alter table ec022_privado.aprobaciones_v2 disable trigger ec022_aprobacion_v2_orden;';Check 'No se pudo preparar restauracion'
 try{& $restore -h $target.Host -p $target.Port -U postgres -d postgres --data-only --no-owner --no-privileges --exit-on-error $backup;Check 'Fallo restauracion en stack independiente'}finally{& $psql @dstArgs -c 'alter table public.ec022_aprobaciones enable trigger ec022_aprobacion_orden; alter table ec022_privado.aprobaciones_v2 enable trigger ec022_aprobacion_v2_orden;';Check 'No se pudieron restaurar triggers'}
 $seq=$sequences.Split(';');& $psql @dstArgs -c "select setval('public.ec022_aprobaciones_evento_seq',$($seq[0])),setval('ec022_privado.descargas_v2_id_seq',$($seq[1])),setval('ec022_privado.aprobaciones_v2_evento_seq',$($seq[2]))";Check 'Fallo restauracion de secuencias'
 $after=(& $psql @dstArgs -t -A -c $checks|Out-String).Trim();Check 'Fallo huella restaurada';if($before -ne $after){throw 'El respaldo restaurado difiere del original'}
 $security="select json_build_object('roles',(select json_agg(row_to_json(z) order by rolname) from (select rolname,rolsuper,rolcanlogin,rolbypassrls from pg_roles where rolname in ('ec022_ingestor','ec022_validador','ec022_lector_aprobaciones','ec022_escritor_funcion')) z),'rls',(select json_agg(row_to_json(z) order by name) from (select n.nspname||'.'||c.relname name,c.relrowsecurity from pg_class c join pg_namespace n on n.oid=c.relnamespace where (n.nspname,c.relname) in (('public','ec022_series'),('public','ec022_observaciones'),('public','ec022_aprobaciones'),('ec022_privado','descargas_v2'),('ec022_privado','revisiones_v2'),('ec022_privado','aprobaciones_v2'))) z),'writer_public',has_function_privilege('anon','public.ec022_ingestar_compacto(text,date,text,numeric,date,text,text,timestamptz,text,text,text)','execute'),'writer_service',has_function_privilege('service_role','public.ec022_ingestar_compacto(text,date,text,numeric,date,text,text,timestamptz,text,text,text)','execute'),'writer_ingestor',has_function_privilege('ec022_ingestor','public.ec022_ingestar_compacto(text,date,text,numeric,date,text,text,timestamptz,text,text,text)','execute'))::text;"
 $secTarget=(& $psql @dstArgs -t -A -c $security|Out-String).Trim();Check 'Fallo seguridad restaurada';SetPassword $source;$secSource=(& $psql @srcArgs -t -A -c $security|Out-String).Trim();Check 'Fallo seguridad de origen';if($secTarget -ne $secSource){throw 'Permisos o roles restaurados difieren'}
 $details="select json_build_object('policies',(select md5(coalesce(string_agg(schemaname||'.'||tablename||':'||policyname||':'||cmd||':'||roles::text||':'||coalesce(qual,'')||':'||coalesce(with_check,''),E'\n' order by schemaname,tablename,policyname),'')) from pg_policies where (schemaname='ec022_privado' and tablename in ('descargas_v2','revisiones_v2','aprobaciones_v2')) or (schemaname='public' and tablename in ('ec022_series','ec022_observaciones','ec022_aprobaciones'))),'functions',(select md5(coalesce(string_agg(n.nspname||'.'||p.proname||':'||pg_get_function_identity_arguments(p.oid)||':'||pg_get_userbyid(p.proowner)||':'||p.prosecdef::text||':'||pg_get_functiondef(p.oid),E'\n' order by n.nspname,p.proname,pg_get_function_identity_arguments(p.oid)),'')) from pg_proc p join pg_namespace n on n.oid=p.pronamespace where (n.nspname='public' and p.proname like 'ec022_%') or (n.nspname='ec022_privado' and p.proname in ('es_publicada','es_publicada_v2','ordenar_aprobacion_v2'))),'acl',(select md5(coalesce(string_agg(x.role_name||':'||x.tbl||':'||has_table_privilege(x.role_name,x.tbl,'select')||':'||has_table_privilege(x.role_name,x.tbl,'insert')||':'||has_table_privilege(x.role_name,x.tbl,'update')||':'||has_table_privilege(x.role_name,x.tbl,'delete'),E'\n' order by x.role_name,x.tbl),'')) from (select r.role_name,t.tbl from unnest(array['anon','authenticated','service_role','ec022_ingestor','ec022_validador','ec022_escritor_funcion']) r(role_name) cross join unnest(array['public.ec022_series','public.ec022_observaciones','public.ec022_aprobaciones','ec022_privado.descargas_v2','ec022_privado.revisiones_v2','ec022_privado.aprobaciones_v2']) t(tbl)) x))::text;"
 $detailSource=(& $psql @srcArgs -t -A -c $details|Out-String).Trim();Check 'Fallo lectura de politicas y ACL de origen';SetPassword $target;$detailTarget=(& $psql @dstArgs -t -A -c $details|Out-String).Trim();Check 'Fallo lectura de politicas y ACL restauradas';if($detailSource -ne $detailTarget){throw 'Definiciones de funciones, politicas o ACL difieren'}
 $schemaCheck="select json_build_object('columns',(select md5(coalesce(string_agg(table_schema||'.'||table_name||':'||ordinal_position||':'||column_name||':'||data_type||':'||coalesce(column_default,'')||':'||is_nullable||':'||is_identity,E'\n' order by table_schema,table_name,ordinal_position),'')) from information_schema.columns where (table_schema='public' and table_name in ('ec022_series','ec022_observaciones','ec022_aprobaciones')) or (table_schema='ec022_privado' and table_name in ('descargas_v2','revisiones_v2','aprobaciones_v2'))),'indexes',(select md5(coalesce(string_agg(schemaname||'.'||indexname||':'||indexdef,E'\n' order by schemaname,indexname),'')) from pg_indexes where (schemaname='public' and tablename in ('ec022_series','ec022_observaciones','ec022_aprobaciones')) or (schemaname='ec022_privado' and tablename in ('descargas_v2','revisiones_v2','aprobaciones_v2'))),'constraints',(select md5(coalesce(string_agg(n.nspname||'.'||t.relname||':'||c.conname||':'||pg_get_constraintdef(c.oid),E'\n' order by n.nspname,t.relname,c.conname),'')) from pg_constraint c join pg_class t on t.oid=c.conrelid join pg_namespace n on n.oid=t.relnamespace where (n.nspname='public' and t.relname in ('ec022_series','ec022_observaciones','ec022_aprobaciones')) or (n.nspname='ec022_privado' and t.relname in ('descargas_v2','revisiones_v2','aprobaciones_v2'))),'view',pg_get_viewdef('public.ec022_lectura_v2'::regclass,true))::text;"
 $schemaTarget=(& $psql @dstArgs -t -A -c $schemaCheck|Out-String).Trim();Check 'Fallo consulta de esquema restaurado';SetPassword $source;$schemaSource=(& $psql @srcArgs -t -A -c $schemaCheck|Out-String).Trim();Check 'Fallo consulta de esquema original';if($schemaSource -ne $schemaTarget){throw 'Esquema, indices, restricciones o vista difieren'}
 Write-Host "Recuperacion comparada: $recoveryId. No se detuvo ni elimino ningun stack."
 if($CopiaIndependiente){
  $dest=(Resolve-Path -LiteralPath $CopiaIndependiente).Path;$sourceDrive=[IO.Path]::GetPathRoot((Resolve-Path $work).Path);$destDrive=[IO.Path]::GetPathRoot($dest)
  if($sourceDrive -eq $destDrive){throw 'La copia no esta en un volumen independiente'}
  $free=[IO.DriveInfo]::new($destDrive).AvailableFreeSpace;$archive=Join-Path $work 'ec022_archive_cas';$proofs=Join-Path $work 'ec022_manifiestos_compactos_estables'
  $size=((Get-ChildItem $archive,$proofs -File -Recurse|Measure-Object Length -Sum).Sum)+(Get-Item $backup).Length
  if($free -lt ($size*1.2)){throw 'Capacidad insuficiente para copia y margen'}
  $copy=Join-Path $dest ('ec022_'+[guid]::NewGuid().ToString('N'));New-Item -ItemType Directory -Path $copy|Out-Null
  Copy-Item -LiteralPath $archive -Destination $copy -Recurse;Copy-Item -LiteralPath $proofs -Destination $copy -Recurse;Copy-Item -LiteralPath $backup -Destination $copy
  if((Get-FileHash (Join-Path $copy (Split-Path $backup -Leaf))).Hash -ne $hash){throw 'Copia de respaldo corrupta'}
  Push-Location $repo;try{& python -m scripts.ec022_archivo_cas verify (Join-Path $copy 'ec022_archive_cas') a7c2f7cb6e984f1738f04dd42d1c488b851b82d104a611e73eea987eff5d245f;Check 'Copia de fuentes corrupta'}finally{Pop-Location}
  foreach($f in Get-ChildItem $proofs -File){$c=Join-Path (Join-Path $copy 'ec022_manifiestos_compactos_estables') $f.Name;if(!(Test-Path $c) -or (Get-FileHash $f.FullName).Hash -ne (Get-FileHash $c).Hash){throw 'Copia de manifiestos corrupta'}}
  Write-Host "Copia independiente verificada: $copy"
 }else{Write-Host 'PENDIENTE: indicar volumen independiente existente para copia de fuentes.'}
}finally{foreach($k in $old.Keys){[Environment]::SetEnvironmentVariable($k,$old[$k],'Process')}}
