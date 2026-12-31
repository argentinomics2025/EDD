#requires -Version 7.0
# EC-022 local stack only. Does not link, reset, stop or address remote projects.
param([Parameter(Mandatory=$true)][string]$RepoPath)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path -LiteralPath $RepoPath).Path
$work=Split-Path $repo -Parent
$id='ec022lab08f2e7bbd3db';$lab=Join-Path $work $id
$config=Join-Path $lab 'supabase/config.jsonc';$migrations=Join-Path $lab 'supabase/migrations'
$migrationName='20261201140915_ec022_procedencia_compacta.sql'
$candidate=Join-Path $repo ('docs/ec022/migraciones_lab/'+$migrationName)
$psql='C:/Program Files/PostgreSQL/17/bin/psql.exe';$dump='C:/Program Files/PostgreSQL/17/bin/pg_dump.exe';$restore='C:/Program Files/PostgreSQL/17/bin/pg_restore.exe'
foreach($path in @($config,$candidate,$psql,$dump,$restore)){if(!(Test-Path -LiteralPath $path)){throw "Falta $path"}}
if((Get-Content -LiteralPath $config -Raw) -notmatch '"project_id"\s*:\s*"ec022lab08f2e7bbd3db"'){throw 'Identidad incorrecta'}
if(Test-Path -LiteralPath (Join-Path $lab 'supabase/.temp/project-ref')){throw 'Laboratorio vinculado: cancelado'}
foreach($cmd in @('docker','npx.cmd','python')){if(!(Get-Command $cmd -ErrorAction SilentlyContinue)){throw "Falta $cmd"}}
$names=@('SUPABASE_EXPERIMENTAL_STACK','PGPASSWORD','EC022_LAB_PROJECT','EC022_TEST_DSN','EC022_BACKUP_DIR','EC022_COMPACTO_CONTROLES_APROBADOS','PYTHONPATH')
$old=@{};foreach($name in $names){$old[$name]=[Environment]::GetEnvironmentVariable($name,'Process')}
function Check([string]$message){if($LASTEXITCODE -ne 0){throw $message}}
try{
 $env:SUPABASE_EXPERIMENTAL_STACK='1'; & docker version --format '{{.Server.Version}}'; Check 'Docker no disponible'
 $raw=(& npx.cmd --yes supabase@3.4.0 stack status --workdir $lab --stack $id --output-format json | Out-String);Check 'Laboratorio no disponible'
 $status=$raw|ConvertFrom-Json;$uri=[uri][string]$status.env.DB_URL
 if($uri.Host -notin @('localhost','127.0.0.1','::1') -or $uri.Port -le 0 -or $uri.AbsolutePath.TrimStart('/') -ne 'postgres'){throw 'Base no local'}
 $info=$uri.UserInfo.Split(':',2);if($info.Count -ne 2 -or [uri]::UnescapeDataString($info[0]) -ne 'postgres'){throw 'Rol inesperado'}
 $env:PGPASSWORD=[uri]::UnescapeDataString($info[1]);$env:EC022_TEST_DSN=[string]$status.env.DB_URL;$env:EC022_LAB_PROJECT=$id
 $base=@('-X','-h',$uri.Host,'-p',"$($uri.Port)",'-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1')
 if(Test-Path (Join-Path $work 'deps')){$env:PYTHONPATH=Join-Path $work 'deps'}
 $previous=@('20261127232951_ec022_lab_candidate.sql','20261127235222_ec022_acl_correction.sql','20261128000341_ec022_service_role_fix.sql')
 foreach($name in $previous){
  $expected=Join-Path $repo ('docs/ec022/migraciones_lab/'+$name);$actual=Join-Path $migrations $name
  if(!(Test-Path $actual) -or (Get-FileHash $actual).Hash -ne (Get-FileHash $expected).Hash){throw "Migracion anterior distinta: $name"}
  $version=$name.Substring(0,14);$count=(& $psql @base -t -A -c "select count(*) from supabase_migrations.schema_migrations where version='$version'"|Out-String).Trim();Check 'No se pudo consultar historial'
  if($count -ne '1'){throw "Migracion anterior no registrada: $version"}
 }
 $unknown=@(Get-ChildItem $migrations -Filter '*.sql' | Where-Object { $_.Name -notin ($previous+@($migrationName)) })
 if($unknown.Count){throw 'Hay migraciones inesperadas; no se aplico ninguna'}
 $backupDir=Join-Path $lab 'ec022_backups';New-Item -ItemType Directory -Path $backupDir -Force|Out-Null
 $backup=Join-Path $backupDir ('ec022_esquema_'+[guid]::NewGuid().ToString('N')+'.dump')
 & $dump -h $uri.Host -p $uri.Port -U postgres -d postgres --format=custom --schema=public --schema=ec022_privado --file $backup;Check 'Fallo respaldo previo'
 & $restore --list $backup | Out-Null;Check 'Respaldo ilegible'
 Write-Host "Respaldo previo: $backup SHA256=$((Get-FileHash $backup).Hash)"
 $local=Join-Path $migrations $migrationName
 if(Test-Path $local){if((Get-FileHash $local).Hash -ne (Get-FileHash $candidate).Hash){throw 'Migracion compacta distinta'}}else{Copy-Item -LiteralPath $candidate -Destination $local}
 $count=(& $psql @base -t -A -c "select count(*) from supabase_migrations.schema_migrations where version='20261201140915'"|Out-String).Trim();Check 'No se pudo consultar historial compacto'
 if($count -eq '0'){& npx.cmd --yes supabase@3.4.0 migration up --workdir $lab --stack $id;Check 'Fallo migracion compacta'}elseif($count -ne '1'){throw 'Historial compacto inesperado'}
 Push-Location $repo
 try{
  & python -m unittest discover -s tests -p 'test_ec022*.py';Check 'Fallo prueba unitaria'
  & $psql @base -f tests/ec022_compacto_aislado.sql;Check 'Fallo RLS o rollback'
  & python -m tests.ec022_compacto_concurrencia;Check 'Fallo concurrencia'
  $hash='a7c2f7cb6e984f1738f04dd42d1c488b851b82d104a611e73eea987eff5d245f'
  $arguments=@((Join-Path $work 'ec022_archive_cas'),$hash,(Join-Path $work 'ec022_fuentes_respaldadas_v1'),(Join-Path $work 'ec022_fuentes_20261201'),(Join-Path $work 'ec022_bcra_respuestas_v1'),(Join-Path $work 'ec022_bcra_20261201'),'--provenance',(Join-Path $work 'ec022_manifiestos_compactos_estables'))
  & python -m scripts.ec022_escritor_normalizado @arguments;Check 'Fallo validacion de fuentes'
  $env:EC022_COMPACTO_CONTROLES_APROBADOS='1'
  & python -m scripts.ec022_escritor_normalizado @arguments --apply;Check 'Fallo carga: lotes anteriores pueden estar confirmados'
  $replay=(& python -m scripts.ec022_escritor_normalizado @arguments --apply | Out-String);Check 'Fallo repeticion idempotente'
  $replayResult=$replay|ConvertFrom-Json
  if($replayResult.inserted -ne 0 -or $replayResult.no_change -ne 59572){throw 'La repeticion no fue estrictamente idempotente'}
  Write-Host 'Repeticion: 0 inserciones y 59572 sin cambios.'
  & python -m scripts.ec022_verificar_compacto @arguments;Check 'Fallo contraste con fuentes'
  $env:EC022_BACKUP_DIR=$backupDir;& python -m scripts.ec022_respaldo_temporal;Check 'Fallo restauracion temporal de datos'
  & $psql @base -c "notify pgrst, 'reload schema'";Check 'Fallo recarga de API'
  $api=[uri][string]$status.env.API_URL;if($api.Scheme -ne 'http' -or $api.Host -notin @('localhost','127.0.0.1','::1')){throw 'API no local'}
  $key=[string]$status.env.ANON_KEY;if(!$key){throw 'Falta clave publica local'}
  $headers=@{apikey=$key;Authorization="Bearer $key"};$rows=Invoke-RestMethod -Uri "$($api.AbsoluteUri.TrimEnd('/'))/rest/v1/ec022_lectura_v2?select=serie,periodo,valor&limit=1" -Headers $headers -MaximumRedirection 0
  foreach($row in @($rows)){if($null -ne $row -and $row.valor -isnot [string]){throw 'Valor REST no es texto'}}
  & $psql @base -c "select relname,pg_total_relation_size(oid) as bytes from pg_class where oid in ('ec022_privado.descargas_v2'::regclass,'ec022_privado.revisiones_v2'::regclass,'ec022_privado.aprobaciones_v2'::regclass) order by relname";Check 'Fallo medicion de capacidad'
  & $psql @base -c 'select pg_database_size(current_database()) as database_bytes';Check 'Fallo medicion de base'
  $drive=[System.IO.DriveInfo]::new([System.IO.Path]::GetPathRoot($lab));Write-Host "Espacio libre local (bytes): $($drive.AvailableFreeSpace)"
  Write-Host 'Restauracion probada solo en tablas temporales; falta restauracion completa de esquema en entorno independiente y copia externa.'
 }finally{Pop-Location}
}finally{foreach($name in $old.Keys){[Environment]::SetEnvironmentVariable($name,$old[$name],'Process')}}
