#requires -Version 7.0
param([Parameter(Mandatory=$true)][string]$RepoPath)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path -LiteralPath $RepoPath).Path
$work=Split-Path $repo -Parent
$id='ec022lab08f2e7bbd3db'
$lab=Join-Path $work $id
$config=Join-Path $lab 'supabase/config.jsonc'
$candidate=Join-Path $repo 'docs/ec022/contrato_lectura_candidato.sql'
$migrations=Join-Path $lab 'supabase/migrations'
if (!(Test-Path -LiteralPath $config) -or (Get-Content -LiteralPath $config -Raw) -notmatch '"project_id"\s*:\s*"ec022lab08f2e7bbd3db"') { throw 'Identidad del laboratorio incorrecta.' }
if (Test-Path -LiteralPath (Join-Path $lab 'supabase/.temp/project-ref')) { throw 'Laboratorio vinculado a remoto: cancelado.' }
foreach ($item in @('docker','npx.cmd','python','git')) { if (!(Get-Command $item -ErrorAction SilentlyContinue)) { throw "Falta $item" } }
$psql='C:/Program Files/PostgreSQL/17/bin/psql.exe'
$dump='C:/Program Files/PostgreSQL/17/bin/pg_dump.exe'
$restore='C:/Program Files/PostgreSQL/17/bin/pg_restore.exe'
foreach ($item in @($psql,$dump,$restore,$candidate)) { if (!(Test-Path -LiteralPath $item)) { throw "Falta $item" } }
$old=@{}; foreach ($name in @('SUPABASE_EXPERIMENTAL_STACK','PGPASSWORD','PGOPTIONS','EC022_LAB_PROJECT','EC022_TEST_DSN','PYTHONPATH')) { $old[$name]=[Environment]::GetEnvironmentVariable($name,'Process') }
function CheckExit([string]$message) { if ($LASTEXITCODE -ne 0) { throw $message } }
function LocalUri([string]$value) {
  $u=[uri]$value
  if ($u.Host -notin @('localhost','127.0.0.1','::1') -or $u.Port -le 0 -or $u.AbsolutePath.TrimStart('/') -ne 'postgres') { throw 'Base no local o inesperada.' }
  $parts=$u.UserInfo.Split(':',2)
  if ($parts.Count -ne 2 -or [uri]::UnescapeDataString($parts[0]) -ne 'postgres') { throw 'Identidad de base inesperada.' }
  return $u
}
function SetDb([uri]$u) { $env:PGPASSWORD=[uri]::UnescapeDataString($u.UserInfo.Split(':',2)[1]); return @('-X','-h',$u.Host,'-p',"$($u.Port)",'-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1') }
try {
  $env:SUPABASE_EXPERIMENTAL_STACK='1'
  & docker version --format '{{.Server.Version}}'; CheckExit 'Docker no disponible.'
  $statusText=(& npx.cmd --yes supabase@3.4.0 stack status --workdir $lab --stack $id --output-format json | Out-String); CheckExit 'Laboratorio existente no disponible.'
  $status=$statusText | ConvertFrom-Json
  $uri=LocalUri ([string]$status.env.DB_URL)
  $base=SetDb $uri
  $expected=@(Get-ChildItem -LiteralPath (Join-Path $repo 'docs/ec022/migraciones_lab') -Filter '*.sql' | Sort-Object Name)
  if ($expected.Count -ne 3) { throw 'Se esperaban tres migraciones originales.' }
  foreach ($file in $expected) {
    $local=Join-Path $migrations $file.Name
    if (!(Test-Path -LiteralPath $local) -or (Get-FileHash -LiteralPath $local).Hash -ne (Get-FileHash -LiteralPath $file.FullName).Hash) { throw "Migración local distinta: $($file.Name)" }
    $version=$file.Name.Substring(0,14)
    $count=(& $psql @base -t -A -c "select count(*) from supabase_migrations.schema_migrations where version='$version'" | Out-String).Trim(); CheckExit 'No se pudo leer el historial.'
    if ($count -ne '1') { throw "Migración anterior no aplicada: $version" }
  }
  $all=@(Get-ChildItem -LiteralPath $migrations -Filter '*.sql')
  $unknown=@($all | Where-Object { $_.Name -notin $expected.Name -and $_.Name -notmatch '^\d{14}_ec022_read_v1\.sql$' })
  if ($unknown.Count) { throw 'Hay migraciones locales inesperadas; no se aplica ninguna.' }
  $env:EC022_LAB_PROJECT=$id; $env:EC022_TEST_DSN=[string]$status.env.DB_URL
  if (Test-Path (Join-Path $work 'deps')) { $env:PYTHONPATH=Join-Path $work 'deps' }
  $argsLoad=@('-m','scripts.ec022_cargar_laboratorio',(Join-Path $work 'ec022_fuentes_respaldadas_v1'),(Join-Path $work 'ec022_bcra_respuestas_v1'),'--update-files',(Join-Path $work 'ec022_fuentes_20261201'),'--update-api',(Join-Path $work 'ec022_bcra_20261201'))
  Push-Location $repo
  try { & python @argsLoad; CheckExit 'Validación de fuentes falló.'; & python @argsLoad --apply; CheckExit 'Carga falló; lotes previos pueden estar confirmados. Reanudar es idempotente.' } finally { Pop-Location }
  $reads=@(Get-ChildItem -LiteralPath $migrations -Filter '*_ec022_read_v1.sql')
  if ($reads.Count -gt 1) { throw 'Migración de lectura duplicada.' }
  if ($reads.Count -eq 0) {
    & npx.cmd --yes supabase@3.4.0 migration new ec022_read_v1 --workdir $lab; CheckExit 'No se pudo crear migración de lectura.'
    $reads=@(Get-ChildItem -LiteralPath $migrations -Filter '*_ec022_read_v1.sql')
    if ($reads.Count -ne 1) { throw 'Archivo de migración inesperado.' }
    Copy-Item -LiteralPath $candidate -Destination $reads[0].FullName
  }
  if ((Get-FileHash $reads[0].FullName).Hash -ne (Get-FileHash $candidate).Hash) { throw 'Contenido de migración de lectura distinto.' }
  $version=$reads[0].Name.Substring(0,14)
  $count=(& $psql @base -t -A -c "select count(*) from supabase_migrations.schema_migrations where version='$version'" | Out-String).Trim(); CheckExit 'No se pudo leer historial de vista.'
  if ($count -eq '0') { & npx.cmd --yes supabase@3.4.0 migration up --workdir $lab --stack $id; CheckExit 'Falló migración local de lectura.' } elseif ($count -ne '1') { throw 'Historial de vista inconsistente.' }
  $api=[uri][string]$status.env.API_URL
  if ($api.Scheme -ne 'http' -or $api.Host -notin @('localhost','127.0.0.1','::1')) { throw 'API no local.' }
  $key=[string]$status.env.ANON_KEY; if (!$key) { throw 'Falta clave pública local.' }
  $headers=@{apikey=$key;Authorization="Bearer $key"}
  $rows=Invoke-RestMethod -Uri "$($api.AbsoluteUri.TrimEnd('/'))/rest/v1/ec022_lectura_v1?select=serie,periodo,valor&limit=1" -Headers $headers -MaximumRedirection 0
  foreach ($row in @($rows)) { if ($null -ne $row -and $row.valor -isnot [string]) { throw 'El contrato REST debe representar el valor como texto.' } }
  Write-Host 'Contrato REST responde. Los candidatos permanecen pendientes de aprobación.'
  $backup=Join-Path $lab ('ec022_backup_'+[datetime]::UtcNow.ToString('yyyyMMddTHHmmssZ')+'.dump')
  if (Test-Path -LiteralPath $backup) { throw 'El respaldo ya existe.' }
  & $dump -h $uri.Host -p $uri.Port -U postgres -d postgres --format=custom --data-only -t public.ec022_series -t public.ec022_observaciones -t public.ec022_aprobaciones --file $backup; CheckExit 'Falló el respaldo.'
  & $restore --list $backup | Out-Null; CheckExit 'El respaldo no es legible.'
  Write-Host "Respaldo local: $backup SHA256=$((Get-FileHash $backup).Hash)"
  Write-Host 'PENDIENTE: restaurar este respaldo en un Supabase independiente y comparar contenidos. No se ha validado recuperación.'
  Write-Host "Migración generada para revisión: $($reads[0].FullName)"
} finally { foreach ($name in $old.Keys) { [Environment]::SetEnvironmentVariable($name,$old[$name],'Process') } }
