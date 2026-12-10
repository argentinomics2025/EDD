#requires -Version 7.0
# Authentication check only. Does not create roles or write to the database.
$ErrorActionPreference='Stop'
$psql='C:/Program Files/PostgreSQL/17/bin/psql.exe'
if (!(Test-Path -LiteralPath $psql)) { throw 'No se encontró psql de PostgreSQL 17.' }
$names=@('PGHOST','PGHOSTADDR','PGPORT','PGDATABASE','PGUSER','PGPASSWORD','PGSSLMODE','PGSSLROOTCERT','PGCONNECT_TIMEOUT','PGOPTIONS','PGSERVICE','PGSSLCERT','PGSSLKEY')
$previous=@{}
foreach ($name in $names) { $previous[$name]=[Environment]::GetEnvironmentVariable($name,'Process') }
$secret=$null; $pointer=[IntPtr]::Zero; $password=$null
try {
    $secret=Read-Host 'Contraseña PostgreSQL de argentinomics-db (no se muestra)' -AsSecureString
    if ($secret.Length -eq 0) { throw 'La contraseña no puede estar vacía.' }
    $pointer=[Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
    $password=[Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    $env:PGHOST='aws-1-us-east-2.pooler.supabase.com'
    $env:PGPORT='5432'; $env:PGDATABASE='postgres'; $env:PGUSER='postgres.fvyzacodrrmlxgzhneyt'
    $env:PGSSLMODE='verify-full'; $env:PGSSLROOTCERT='system'; $env:PGCONNECT_TIMEOUT='10'
    $env:PGOPTIONS='-c default_transaction_read_only=on'; $env:PGPASSWORD=$password
    foreach ($name in @('PGHOSTADDR','PGSERVICE','PGSSLCERT','PGSSLKEY')) { [Environment]::SetEnvironmentVariable($name,$null,'Process') }
    $query="select case when current_database()='postgres' and current_user='postgres' and session_user='postgres' and current_setting('transaction_read_only')='on' then 'CONTROL_OK' else 'CONTROL_NO_CUMPLIDO' end;"
    $result=@(& $psql -X -w -v ON_ERROR_STOP=1 -t -A -c $query)
    if ($LASTEXITCODE -ne 0 -or $result.Count -ne 1 -or $result[0].Trim() -cne 'CONTROL_OK') {
        throw 'La autenticación, TLS o la identidad no superaron el control.'
    }
    Write-Host 'CONTROL_OK: sesión autenticada, identidad postgres y transacción de solo lectura.'
} finally {
    foreach ($name in $names) { [Environment]::SetEnvironmentVariable($name,$previous[$name],'Process') }
    $password=$null
    if ($pointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
    if ($secret) { $secret.Dispose() }
}
