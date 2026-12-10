# EC-022.1 — ejecución por etapas

**Estado:** preparación y ensayo local; no ejecutar las etapas de escritura sin la autorización final. Mantener PR #72 Draft y automatización desactivada. No usar `service_role` compartida ni imprimir credenciales. Estas instrucciones no sustituyen el registro de ventana, responsable ni revisión independiente.

## Prerrequisitos comunes

- Checkout de `EDD` con las modificaciones de las etapas, selección `outputs/EC022_1_seleccion_propuesta.json`, CAS y manifiestos recuperados. El ejemplo supone `work/EDD` bajo el directorio de trabajo de EC-022.
- Python con `psycopg`, TLS y conectividad al Session Pooler autorizado `aws-1-us-east-2.pooler.supabase.com`, base `postgres`, puerto 5432 y `sslmode=verify-full`; el host directo `db.fvyzacodrrmlxgzhneyt.supabase.co` también sigue permitido. En el Session Pooler el usuario administrador de conexión es `postgres.fvyzacodrrmlxgzhneyt`; `session_user` y `current_user` deben resultar `postgres`. `EC022_ADMIN_DSN` se proporciona por canal privado. No colocar contraseñas en comandos, archivos, logs o GitHub.
- Medición vigente en JSON `capacidad.json`, preparada con datos reales. Los campos exactos están en `docs/ec022/EC022_1_PROCEDIMIENTO_PRODUCTIVO_SELECTIVO.md`: incluye cuota y crecimiento compartido, egreso y presupuesto de Actions. La lectura no es telemetría automática: actualizarla durante la ejecución. Parar si falta, supera 15 minutos o el guardia rechaza capacidad.
- Confirmar que el respaldo y sus archivos estén protegidos y que la revisión independiente se documente. El inventario captura las tablas EC-021 identificadas por el módulo; no es un inventario exhaustivo de todas las dependencias o privilegios indirectos. Cualquier diferencia, objeto EC-022 previo, capacidad insuficiente o conflicto con EC-021 obliga a detenerse.

Desde PowerShell 7, situarse en `work/EDD`, configurar `PYTHONPATH` con la carpeta `work/deps` si corresponde y definir rutas mediante variables de sesión:

```powershell
$selection = '../../outputs/EC022_1_seleccion_propuesta.json'
$archive = '../ec022_archive_cas'
$provenance = '../ec022_manifiestos_compactos_estables'
$capacity = '../ec022_produccion/capacidad.json'
$baseline = '../ec022_produccion/inventario_previo.json'
$migration = '../ec022_produccion/migracion.json'
$runId = '85da857df1db417c83f1f0f0348f7aa0'
```

## 1. Preflight de solo lectura

La variable `EC022_ADMIN_DSN` debe estar ya cargada de forma privada. Esta etapa no escribe en la base:

```powershell
python -m scripts.ec022_inventario_productivo --output $baseline
if ($LASTEXITCODE -ne 0) { throw 'Preflight falló' }
$baselineHash = (Get-FileHash -LiteralPath $baseline -Algorithm SHA256).Hash.ToLowerInvariant()
```

**Aceptar:** proyecto, sesión y permisos esperados; cero objetos/roles EC-022 previos; historial compatible; estado EC-021 revisado; cupos y archivos actuales. **Detener:** cualquier discrepancia. El hash sirve para detectar alteraciones, no para certificar que la revisión ocurrió. El inventario expira para las siguientes etapas a los 15 minutos.

## 2. Migraciones transaccionales

Solo después de autorización final para modificar producción, habilitar la sesión:

```powershell
$env:EC022_PRODUCTIVO_HABILITADO = '1'
python -m scripts.ec022_etapas_productivas migrate --capacity $capacity --selection $selection --archive $archive --provenance $provenance --baseline $baseline --baseline-sha256 $baselineHash --output $migration --apply
if ($LASTEXITCODE -ne 0) { throw 'Migraciones detenidas: no continuar' }
```

La etapa verifica hashes de los cinco archivos, selección y capacidad; compara el inventario dentro de la transacción, aplica las cinco migraciones y su historial y vuelve a comparar antes del commit. **Aceptar:** salida correcta, comparación de EC-021 y ACL correcta y evidencia guardada. **Detener:** error, cambio inesperado o evidencia ausente; si falla la escritura del archivo de evidencia después del commit, inspeccionar el estado y el historial antes de reintentar. No borrar objetos ni suponer que hubo rollback.

## 3. Catálogo e identidades

Cargar en memoria privada `EC022_INGEST_PASSWORD` y `EC022_PUBLISH_PASSWORD`, distintas y de al menos 24 caracteres. Las contraseñas no se pasan como argumentos. El operador debe conservarlas mediante el mecanismo de secretos existente. Para el Session Pooler, preparar `EC022_DATABASE_URL` y `EC022_VALIDATOR_DSN` con los usuarios `ec022_ingest_login.fvyzacodrrmlxgzhneyt` y `ec022_publish_login.fvyzacodrrmlxgzhneyt` respectivamente y TLS `verify-full`, sin `hostaddr` ni servicio alternativo. En el host directo, usar los nombres de roles sin sufijo.

```powershell
python -m scripts.ec022_etapas_productivas provision --capacity $capacity --selection $selection --archive $archive --provenance $provenance --baseline $baseline --baseline-sha256 $baselineHash --output ../ec022_produccion/aprovisionamiento.json --apply
if ($LASTEXITCODE -ne 0) { throw 'Aprovisionamiento detenido: no continuar' }
```

**Aceptar:** 12 entradas y dos identidades, revisión de roles/RLS efectiva con el escritor. **Detener:** roles o catálogo ya existentes, falta de contraseñas, discrepancia de baseline o capacidad. No reintentar ciegamente una etapa parcialmente confirmada.

## 4. Revisión de evidencia y escritor

Una persona independiente revisa el inventario, el informe de migraciones y `outputs/EC022_resultado_ensayo_20261202.json`; prepara `revision.json` con `reviewed_by`, `reviewed_at` UTC, `confirmed: true` y los SHA-256 reales `baseline_sha256`, `migration_sha256`, `lab_sha256`. El formato es documental y no autentica criptográficamente la identidad del revisor. No crear esta revisión sin haberla realizado.

```powershell
python -m scripts.ec022_evidencia_etapas --baseline $baseline --migration-report $migration --lab-report ../../outputs/EC022_resultado_ensayo_20261202.json --review ../ec022_produccion/revision.json --destination ../ec022_produccion/evidencia_acotada
if ($LASTEXITCODE -ne 0) { throw 'Evidencia insuficiente: no ingerir' }
$inventory = '../ec022_produccion/evidencia_acotada/inventario_acotado.json'
$attestation = '../ec022_produccion/evidencia_acotada/atestacion_acotada.json'
```

Verificar además `EC022_REST_URL` y una `EC022_PUBLIC_KEY` publicable o anon. El siguiente comando ingiere, reconcilia, aprueba y consulta REST. Mantiene las cinco series observadas excluidas.

```powershell
python -m scripts.ec022_ejecucion_integral --selection $selection --archive $archive --provenance $provenance --capacity $capacity --backup $inventory --backup-attestation $attestation --run-id $runId --apply
if ($LASTEXITCODE -ne 0) { throw 'Ingesta o publicación detenida: verificar rollback' }
```

**Aceptar:** 12 series, 27.064 revisiones reconciliadas y REST correcto; cinco excluidas ausentes. **Detener:** cualquier diferencia, evidencia inválida, rechazo de roles, capacidad o REST. Las transacciones anteriores pueden haber sido confirmadas; el resultado debe inspeccionarse antes de reanudar con el mismo run-id.

## 5. Comparación posterior y recuperación

```powershell
python -m scripts.ec022_inventario_productivo --output ../ec022_produccion/inventario_posterior.json --compare-before $baseline
if ($LASTEXITCODE -ne 0) { throw 'Comparación EC-021 falló: detener' }
```

Si hay publicación incorrecta, deshabilitar el flujo y revocar las aprobaciones propias vigentes con el mismo run-id:

```powershell
python -m scripts.ec022_publicacion_selectiva --selection $selection --archive $archive --provenance $provenance --capacity $capacity --backup $inventory --backup-attestation $attestation --run-id $runId --rollback --apply
if ($LASTEXITCODE -ne 0) { throw 'Rollback incompleto: intervención operativa necesaria' }
```

Comprobar REST y estado de EC-021. El rollback agrega eventos de revocación; no elimina revisiones. Requiere capacidad para escribir esos eventos y no revierte cambios externos. Si el guardia lo impide o la verificación REST falla, escalar sin borrar históricos. Retirar las variables sensibles del proceso al finalizar.

## Límites antes de autorización

Las etapas de migración y aprovisionamiento se ensayaron en PostgreSQL 17 local con un fixture, no en Supabase administrado. La secuencia completa de estas nuevas etapas con el escritor, REST real y revisión independiente todavía no se ensayó de extremo a extremo. La autenticación por Session Pooler y la evidencia posmigración real siguen pendientes. El resultado es una preparación por etapas para revisión, no una garantía de ejecución productiva; completar las verificaciones posibles y revisar riesgos antes de autorizar.
