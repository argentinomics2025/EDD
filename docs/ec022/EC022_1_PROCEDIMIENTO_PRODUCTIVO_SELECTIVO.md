# EC-022.1: procedimiento productivo selectivo para revisión

Estado al 1 de diciembre de 2026: **preparado para revisión, no listo para ejecutar y no autorizado para producción**. No efectuar merge, migraciones, escrituras ni habilitar automatización desde este procedimiento. El PR #72 continúa Draft. No iniciar EC-022.2 con base en este documento.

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

Conservar las bases separadas y las tasas UVA y agregada con su respectivo alcance. Excluir íntegramente, incluida su aprobación y exposición, `bcra_hipotecarios_uva_monto_miles_ars` y `bcra_monto_otorgado_hipotecario` por comparabilidad no resuelta; `bcra_saldo_hipotecario_total` y `bcra_saldo_hipotecario_vivienda` por comparabilidad monetaria histórica pendiente; y `ripte_nominal` por la discrepancia CSV/PDF de noviembre de 2017. Conservar sus fuentes y revisiones existentes en el laboratorio, sin rellenar faltantes. Esta selección no satisface todos los indicadores obligatorios de EC-022.1; no declarar la subtarea cerrada hasta resolverlos.

## Capacidad y límites compartidos

ARGUS informó capturas vigentes: GitHub Free, USD 0,06 de consumo bruto bonificado y USD 0 facturable, presupuesto Actions USD 0 con bloqueo de gasto, USD 12 incluidos en compute y 0,5 GB incluidos en storage; Supabase Free 364/500 MB de base y 0,539/5 GB de egreso, con proyección inicial parcial de 374,2/500 MB. Son datos aportados por ARGUS, no medidos por este procedimiento. Una consulta SQL de solo lectura devolvió 349.154.451 bytes en `pg_database_size` el 1/12/2026; el cálculo del panel y su redondeo pueden diferir, de modo que no se deben sumar ambas cifras ni sustituir el indicador de cuota del panel con ese valor. La proyección parcial deja aproximadamente 25,8 MB hasta el umbral de 400 MB y 125,8 MB hasta 500 MB, antes del crecimiento conjunto.

Propuesta conservadora: alerta al 80% de cada cuota medida (400 MB de base; 4 GB de egreso sobre 5 GB); detener y no iniciar nuevas transacciones EC-022 al alcanzar 425 MB de base o 4,5 GB de egreso, o antes si el lote más una reserva mínima de 50 MB excede los 500 MB, si la medición falta o es obsoleta, o si el crecimiento compartido compromete la reserva. No detener ni modificar EC-021: el responsable debe observar el total compartido y su tendencia. GitHub Actions conserva el presupuesto facturable de USD 0; no habilitar consumo si faltan cupos vigentes o se requiere ampliar el gasto. Estos umbrales no son una previsión ni una configuración activa; falta su aprobación y un canal de monitoreo y alarma operacional efectivo. No se conoce una proyección cuantificada de crecimiento conjunto a 90 días.

## Bloqueos reales antes de pedir autorización de ejecución

1. `scripts/ec022_escritor_normalizado.py` acepta únicamente el laboratorio, procesa todas las series y requiere un indicador local; **no implementa la lista selectiva ni una identidad productiva exclusiva**. No eludir esas barreras ni ejecutar SQL manual que las sustituya. Preparar y ensayar una vía de escritura exclusiva que garantice la selección exacta, conservación de la procedencia, reanudación idempotente y verificación del tamaño antes de cada lote.
2. La automatización actual `.github/workflows/ec022_probe_manual.yml` es manual, de lectura y desactivada; su control de capacidad no protege por sí solo un proceso de ingesta, no consulta el egreso ni verifica todos los presupuestos. No presentarla como una alarma automática operativa.
3. La consulta de solo lectura al proyecto `argentinomics-db` encontró PostgreSQL 17.6, ninguna de las cuatro identidades EC-022 y ningún objeto con prefijo `ec022` o esquema `ec022_privado`; las migraciones EC-021 permanecen en el historial. Esta comprobación no es una auditoría completa de permisos por defecto, grants heredados ni una autorización para aplicarlas. El responsable debe completar la revisión efectiva del destino y del archivo de evidencias antes de ejecutar.
4. Verificar almacenamiento, titularidad y retención del paquete externo, confirmar la lista y los límites, y disponer de un respaldo productivo actual recuperable; el ZIP ya verificado es del laboratorio, no un backup de producción. La lectura inicial de series y autorización de publicaciones siguen separadas.

## Secuencia de ejecución propuesta, posterior a los bloqueos y a la autorización final

1. Registrar ventana y responsables, estado de los robots EC-021, cuota compartida actual y tendencia, presupuesto Actions y egreso, selección exacta y SHA, versiones de herramientas, backup productivo y prueba de recuperación aislada. Si no hay reserva o falta cualquier evidencia, cancelar sin cambios.
2. Revisar permisos efectivos, propietarios, RLS y compatibilidad de la cadena `20261127232951`, `20261127235222`, `20261128000341`, `20261201140915`, `20261201154340` con el historial real. Aplicar únicamente las migraciones revisadas y aprobadas, en ese orden, con identidades exclusivas y tareas desactivadas. No usar `service_role` compartida.
3. Verificar permisos efectivos y exposición de fixtures/pendientes. Preparar el catálogo de las 12 series; ingerir únicamente los 27.064 registros seleccionados mediante la vía exclusiva ensayada, con transacciones acotadas, parada de capacidad y recuento de cambios. Reconciliar todas las revisiones, valores, períodos y fuentes; comprobar repetición sin inserciones. Mantener toda observación sin aprobar hasta concluir el cotejo.
4. Por cada serie elegible, aprobar explícitamente la revisión comprobada con el rol validador y validar REST, unidades y períodos. No aprobar las cinco excluidas. Si alguna discrepancia o límite aparece, detener antes de continuar. No activar tareas periódicas hasta que su costo, política incremental y alertas estén aprobados y probados.
5. Rollback: desactivar el flujo EC-022 y revocar el acceso del escritor exclusivo; registrar diagnóstico y estado. Para retirar contenido público, añadir eventos de revocación selectivos y verificar REST. No borrar observaciones, fuentes, revisiones, aprobaciones ni tocar tablas o escritores EC-021. Una restauración sobre producción es una operación separada que requiere un plan ensayado y autorización propia; restaurar primero la copia en un entorno aislado.

La aprobación final debe pedirse solo cuando los bloqueos estén cerrados y se pueda señalar el artefacto, la versión, las credenciales exclusivas, la ventana, los límites y la recuperación concretos. Ninguna acción productiva está autorizada todavía.
