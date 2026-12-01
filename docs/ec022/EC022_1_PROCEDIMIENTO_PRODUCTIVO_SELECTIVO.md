# EC-022.1: procedimiento productivo selectivo para revisión

Estado al 1 de diciembre de 2026: **adaptación selectiva ensayada en PostgreSQL aislado; ejecución productiva no autorizada**. No efectuar merge, migraciones, escrituras ni habilitar automatización desde este procedimiento. El PR #72 continúa Draft. El eventual cierre con las cinco exclusiones requiere aprobación explícita de ARGUS; no iniciar EC-022.2 por esta propuesta.

## Selección propuesta y exclusiones

La propuesta conservadora contiene 12 series, 27.064 revisiones semánticas y 27.064 períodos, reconstruidos desde las fuentes y manifiestos archivados; no implica aprobación ni publicación. El fichero de revisión `EC022_1_seleccion_propuesta.json` tiene SHA-256 `7a38a9e584905b75eaf56bd77fe45e4ed939f4c94272f5265ddad0c23ab97c1e` y conserva referencias a los manifiestos de cada revisión. Las aprobaciones deben seleccionar explícitamente una revisión por período. El conteo procede de las instantáneas del 1/12/2026, no garantiza vigencia posterior.

| Serie admisible para revisión | Frecuencia y unidad | Períodos |
|---|---|---:|
| `bcra_uva` | Diaria, ARS/UVA | 3.898 |
| `bcra_cer` | Diaria, índice | 9.069 |
| `bcra_hipotecarios_uva_tna_porcentaje` | Mensual, % nominal anual UVA, no CFT | 126 |
| `bcra_tasa_hipotecaria` | Mensual, % nominal anual agregado, no CFT | 401 |
| `indec_cvs_base_2012` | Diaria, índice base 2012 | 5.051 |
| `indec_cvs_registrado_base_2016` | Diaria, índice registrado base 2016 | 3.987 |
| `indec_cvs_total_base_2016` | Diaria, índice total base 2016 | 3.621 |
| `indec_ipc_nacional_nivel` | Mensual, índice nacional | 119 |
| `indec_ipc_nacional_variacion_mensual` | Mensual, variación porcentual | 118 |
| `indec_salarios_nivel_general_base_2012` | Mensual, índice base 2012 | 169 |
| `indec_salarios_total_base_2016` | Mensual, índice base 2016 | 120 |
| `ripte_variacion_mensual_publicada` | Mensual, variación porcentual publicada | 385 |

Conservar las bases separadas y las tasas UVA y agregada con su respectivo alcance. El usuario aprobó registrar los siguientes pendientes diferenciados en el Plan Maestro; un eventual cierre con observaciones sigue sujeto a completar la ejecución y aprobación final. No aprobar ni exponer estas series:

1. `bcra_hipotecarios_uva_monto_miles_ars`: aclarar escala, cobertura y comparabilidad con 4291.
2. `bcra_monto_otorgado_hipotecario`: aclarar alcance y discrepancia con la serie UVA.
3. `bcra_saldo_hipotecario_total`: validar moneda y comparabilidad histórica.
4. `bcra_saldo_hipotecario_vivienda`: validar moneda histórica y cobertura con huecos.
5. `ripte_nominal`: conciliar la discrepancia CSV/PDF de noviembre de 2017, preservando las revisiones.

Conservar sus fuentes y revisiones existentes en el laboratorio, sin rellenar faltantes. Los cinco pendientes están registrados en el Plan Maestro; el cierre con observaciones aún no está concedido.

## Capacidad y límites compartidos

ARGUS informó capturas vigentes: GitHub Free, USD 0,06 de consumo bruto bonificado y USD 0 facturable, presupuesto Actions USD 0 con bloqueo de gasto, USD 12 incluidos en compute y 0,5 GB incluidos en storage; Supabase Free 364/500 MB de base y 0,539/5 GB de egreso, con proyección inicial parcial de 374,2/500 MB. Son datos aportados por ARGUS, no medidos por este procedimiento. Una consulta SQL de solo lectura devolvió 349.154.451 bytes en `pg_database_size` el 1/12/2026; el cálculo del panel y su redondeo pueden diferir, de modo que no se deben sumar ambas cifras ni sustituir el indicador de cuota del panel con ese valor. La proyección parcial deja aproximadamente 25,8 MB hasta el umbral de 400 MB y 125,8 MB hasta 500 MB, antes del crecimiento conjunto.

Propuesta conservadora: alerta al 80% de cada cuota medida (400 MB de base; 4 GB de egreso sobre 5 GB); detener y no iniciar nuevas transacciones EC-022 al alcanzar 425 MB de base o 4,5 GB de egreso, o antes si el lote más una reserva mínima de 50 MB excede los 500 MB, si la medición falta o es obsoleta, o si el crecimiento compartido compromete la reserva. No detener ni modificar EC-021: el responsable debe observar el total compartido y su tendencia. GitHub Actions conserva el presupuesto facturable de USD 0; no habilitar consumo si faltan cupos vigentes o se requiere ampliar el gasto. Estos umbrales no son una previsión ni una configuración activa; falta su aprobación y un canal de monitoreo y alarma operacional efectivo. No se conoce una proyección cuantificada de crecimiento conjunto a 90 días.

## Controles implementados y requisitos de ejecución

1. `scripts/ec022_ingesta_selectiva.py` verifica la selección congelada, el CAS y cada manifiesto; acepta únicamente la identidad `ec022_ingest_login` en el proyecto específico, TLS `verify-full`, sin superusuario, bypass RLS, DDL, escritura directa ni membresías ajenas. Usa temporalmente `ec022_ingestor` y su función autorizada. Está desactivado por defecto; no crea ni aprovisiona identidades, catálogo, migraciones o credenciales. La cuenta aún no existe en producción y solo podrá crearse tras autorización final.
2. Antes de cada lote de 100 apariciones el escritor relee una medición compartida con antigüedad máxima de 15 minutos, estima crecimiento de base/egreso y detiene ante presupuesto o capacidad insuficientes. La cuota y las proyecciones deben provenir de mediciones externas confiables; no son telemetría en vivo y una reserva no garantiza ausencia de una carrera con cargas EC-021. La automatización existente sigue manual, solo lectura y desactivada; no hay alerta externa operativa.
3. La consulta de solo lectura al proyecto `argentinomics-db` encontró PostgreSQL 17.6, ninguna de las cuatro identidades EC-022 y ningún objeto con prefijo `ec022` o esquema `ec022_privado`; las migraciones EC-021 permanecen en el historial. Esta comprobación no es una auditoría completa de permisos por defecto, grants heredados ni una autorización para aplicarlas. El responsable debe completar la revisión efectiva del destino y del archivo de evidencias antes de ejecutar.
4. Verificar almacenamiento, titularidad y retención del paquete externo, confirmar la lista y los límites, y disponer de un respaldo productivo actual recuperable; el ZIP ya verificado es del laboratorio, no un backup de producción. El escritor exige un dump legible de la base completa y una atestación con SHA-256 del dump y del informe de restauración independiente de esquema, roles y datos, no anterior a 24 horas. Esa atestación es documental y requiere revisión humana; el escritor no puede demostrar por sí mismo que la restauración ocurrió. La lectura inicial de series y autorización de publicaciones siguen separadas.

La prueba directamente afectada en PostgreSQL aislado, con rol LOGIN exclusivo y datos sintéticos de capacidad, insertó 27.064 revisiones y reconoció 27.054 apariciones repetidas; la segunda pasada devolvió cero inserciones y 54.118 sin cambio. Se comprobaron rollback de un lote contradictorio, parada de capacidad sin escritura residual y controles unitarios de presupuesto, frescura y respaldo. La identidad productiva, las métricas y el backup real todavía no existen o no se han verificado; no se realizó ningún cambio productivo.

Para una única ejecución del escritor, después de las migraciones, catálogo y rol previamente aprobados, el operador debe aportar la selección exacta y su archivo de fuentes/manifiestos, una captura reciente en JSON con `project_ref`, `measured_at`, `dashboard_db_bytes`, `db_baseline_bytes` medido al mismo tiempo, `db_quota_bytes`, `shared_growth_90d_bytes`, `egress_bytes`, `egress_quota_bytes`, `egress_growth_to_cycle_end_bytes`, `batch_estimate_bytes`, `github_actions_billing_limit_usd=0`, `github_billing_block=true` e `incremental_cost_usd=0`. Todas las cantidades de capacidad son bytes decimales. El archivo debe mantenerse actualizado durante toda la ejecución; si faltan datos, son antiguos o los límites se alcanzan, el proceso se detiene.

La atestación JSON de respaldo debe indicar `project_ref`, `backup_scope=full_database`, `backup_sha256`, `verified_at`, `restored_independently=true`, `verified_schema_roles_and_data=true`, la ruta `restore_report` y su `restore_report_sha256`. El dump se comprueba con `pg_restore --list`. El ZIP del laboratorio no cumple este requisito. Se intentó comprobar acceso PostgreSQL productivo de solo lectura sin contraseña en línea de comandos y el DNS del host directo falló; Supabase CLI tampoco dispone de token en este entorno. No se ha obtenido ni restaurado un respaldo productivo y no debe fabricarse la atestación.

La operación preparada `scripts/ec022_ejecucion_integral.py` encadena, en una sola llamada posterior a la autorización, validación de selección y respaldo, comprobación de identidades exclusivas, ingesta, cotejo, aprobación con una identidad separada y lectura REST para las 12 series y las cinco excluidas. `EC022_DATABASE_URL` y `EC022_VALIDATOR_DSN` se entregan por mecanismo privado, `EC022_REST_URL` identifica el proyecto y `EC022_PUBLIC_KEY` debe ser una clave publicable o `anon`; nunca `service_role`. Sin `EC022_PRODUCTIVO_HABILITADO=1` y `--apply` no escribe. El endpoint PostgreSQL permitido es `db.fvyzacodrrmlxgzhneyt.supabase.co`, base `postgres` y `sslmode=verify-full`; su disponibilidad aún no está demostrada.

La operación requiere `--selection`, `--archive`, `--provenance`, `--capacity`, `--backup`, `--backup-attestation` y un `--run-id` estable de 32 caracteres hexadecimales. El rol de ingesta y el rol de validación deben ser identidades LOGIN distintas con SET temporal a sus respectivos roles NOLOGIN, sin escritura directa o membresías ajenas. El catálogo, las migraciones y ambas identidades deben existir antes de la llamada; el programa no las crea ni realiza el respaldo. Por tanto, no es todavía una ejecución integral autónoma desde el estado actual de producción. Se ensayaron el rol validador y 27.064 aprobaciones en PostgreSQL aislado (segunda pasada sin cambios), REST simulado y rollback de eventos pertenecientes únicamente al mismo `run-id`; no se probó en Supabase productivo. En fallo, los eventos propios pueden revocarse mediante `scripts/ec022_publicacion_selectiva.py --rollback --run-id <el-mismo-id>`, sin borrar revisiones ni revertir aprobaciones ajenas. Revocación también requiere métricas y margen físico: puede detenerse si el cupo está agotado.

### Comando congelado, no autorizado para ejecución

Tras completar los requisitos y recibir autorización final, el operador podrá usar desde el checkout EDD el identificador estable `85da857df1db417c83f1f0f0348f7aa0` y las rutas concretas siguientes. Los tres archivos de `../ec022_produccion` todavía **no existen**; deben provenir del respaldo y mediciones productivas reales, no de valores simulados. La variable de habilitación y ambas credenciales se suministran de forma privada solo tras autorización y se retiran al finalizar. El comando no aplica migraciones ni aprovisiona catálogo o roles: esas operaciones requieren la misma autorización y controles previos.

```powershell
python -m scripts.ec022_ejecucion_integral --selection ../../outputs/EC022_1_seleccion_propuesta.json --archive ../ec022_archive_cas --provenance ../ec022_manifiestos_compactos_estables --capacity ../ec022_produccion/capacidad.json --backup ../ec022_produccion/backup.dump --backup-attestation ../ec022_produccion/restauracion.json --run-id 85da857df1db417c83f1f0f0348f7aa0 --apply
```

Si falta un requisito, no iniciar el comando. La operación es reanudable con el mismo identificador: cada lote confirmado se conserva y la repetición es idempotente. Si falla durante publicación o REST intenta revocar solo sus propias aprobaciones vigentes. Los registros económicos ya confirmados permanecen pendientes, no se eliminan. Una revocación automática incompleta requiere intervención del responsable. El monitoreo y los informes deben tratarse como evidencia, no como garantía de espacio frente a otros escritores concurrentes.

## Secuencia de ejecución propuesta, posterior a los bloqueos y a la autorización final

1. Registrar ventana y responsables, estado de los robots EC-021, cuota compartida actual y tendencia, presupuesto Actions y egreso, selección exacta y SHA, versiones de herramientas, backup productivo y prueba de recuperación aislada. Si no hay reserva o falta cualquier evidencia, cancelar sin cambios.
2. Revisar permisos efectivos, propietarios, RLS y compatibilidad de la cadena `20261127232951`, `20261127235222`, `20261128000341`, `20261201140915`, `20261201154340` con el historial real. Aplicar únicamente las migraciones revisadas y aprobadas, en ese orden, con identidades exclusivas y tareas desactivadas. No usar `service_role` compartida.
3. Verificar permisos efectivos y exposición de fixtures/pendientes. Preparar el catálogo de las 12 series; ingerir únicamente los 27.064 registros seleccionados mediante la vía exclusiva ensayada, con transacciones acotadas, parada de capacidad y recuento de cambios. Reconciliar todas las revisiones, valores, períodos y fuentes; comprobar repetición sin inserciones. Mantener toda observación sin aprobar hasta concluir el cotejo.
4. Por cada serie elegible, aprobar explícitamente la revisión comprobada con el rol validador y validar REST, unidades y períodos. No aprobar las cinco excluidas. Si alguna discrepancia o límite aparece, detener antes de continuar. No activar tareas periódicas hasta que su costo, política incremental y alertas estén aprobados y probados.
5. Rollback: desactivar el flujo EC-022 y revocar el acceso del escritor exclusivo; registrar diagnóstico y estado. Para retirar contenido público, añadir eventos de revocación selectivos y verificar REST. No borrar observaciones, fuentes, revisiones, aprobaciones ni tocar tablas o escritores EC-021. Una restauración sobre producción es una operación separada que requiere un plan ensayado y autorización propia; restaurar primero la copia en un entorno aislado.

La aprobación final debe pedirse solo cuando los bloqueos estén cerrados y se pueda señalar el artefacto, la versión, las credenciales exclusivas, la ventana, los límites y la recuperación concretos. Ninguna acción productiva está autorizada todavía.
