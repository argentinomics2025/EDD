#requires -Version 7
$ErrorActionPreference='Stop'
$bin='C:/Program Files/PostgreSQL/17/bin'
$repo=Split-Path -Parent $PSScriptRoot
$base=Split-Path -Parent (Split-Path -Parent $repo)
$runId=[guid]::NewGuid().ToString('N')
$data=Join-Path $base ("work/ec022_rehearsal_$runId")
$previousPythonPath=[Environment]::GetEnvironmentVariable('PYTHONPATH','Process')
if(Test-Path -LiteralPath $data){throw 'El directorio de ensayo ya existe'}
& "$bin/initdb.exe" -D $data -U postgres --auth=trust --no-locale --encoding=UTF8
if($LASTEXITCODE -ne 0){throw 'No se pudo inicializar el laboratorio'}
try {
 & "$bin/pg_ctl.exe" -D $data -l (Join-Path $base "work/ec022_rehearsal_$runId.log") -o '-h 127.0.0.1 -p 56491' -w start
 if($LASTEXITCODE -ne 0){throw 'No se pudo iniciar el laboratorio'}
 & "$bin/createdb.exe" -h 127.0.0.1 -p 56491 -U postgres ec022_rehearsal
 if($LASTEXITCODE -ne 0){throw 'No se pudo crear la base de ensayo'}
 $setup="create role anon; create role authenticated; create role service_role; create schema supabase_migrations; create table supabase_migrations.schema_migrations(version text primary key); create table public.ec021_fixture(id integer primary key,value text); insert into public.ec021_fixture values(1,'preservar');"
 & "$bin/psql.exe" -h 127.0.0.1 -p 56491 -U postgres -d ec022_rehearsal -X -v ON_ERROR_STOP=1 -c $setup
 if($LASTEXITCODE -ne 0){throw 'No se pudo preparar el fixture'}
 $metrics=@{project_ref='fvyzacodrrmlxgzhneyt';measured_at=[DateTime]::UtcNow.ToString('o');github_actions_billing_limit_usd=0;github_billing_block=$true;incremental_cost_usd=0;dashboard_db_bytes=10000000;db_baseline_bytes=0;db_quota_bytes=500000000;egress_bytes=0;egress_quota_bytes=5000000000;batch_estimate_bytes=2000000;shared_growth_90d_bytes=0;egress_growth_to_cycle_end_bytes=0}
 $metricsFile=Join-Path $base "work/ec022_rehearsal_${runId}_metrics_sinteticas.json"
 $metrics|ConvertTo-Json|Set-Content -LiteralPath $metricsFile -Encoding utf8
 $env:PYTHONPATH=Join-Path $base 'work/deps'
 Push-Location $repo
 try {
  & python -m scripts.ec022_ejecutor_local --dsn 'host=127.0.0.1 port=56491 dbname=ec022_rehearsal user=postgres' --selection (Join-Path $base 'outputs/EC022_1_seleccion_propuesta.json') --archive (Join-Path $base 'work/ec022_archive_cas') --provenance (Join-Path $base 'work/ec022_manifiestos_compactos_estables') --metrics $metricsFile --report (Join-Path $base "outputs/EC022_ensayo_$runId.json")
  if($LASTEXITCODE -ne 0){throw 'Falló el ensayo integral'}
 } finally {Pop-Location}
} finally {
 & "$bin/pg_ctl.exe" -D $data -m fast -w stop
 [Environment]::SetEnvironmentVariable('PYTHONPATH',$previousPythonPath,'Process')
}
