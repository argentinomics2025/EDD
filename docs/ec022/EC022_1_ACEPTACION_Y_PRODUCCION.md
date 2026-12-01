# EC-022.1: aceptación y procedimiento productivo

## Evidencia de laboratorio informada por ARGUS

En `ec022lab08f2e7bbd3db`: 49/49 unitarias; 29.405 revisiones y 48 descargas; 59.572 apariciones contrastadas; repetición con cero inserciones y 59.572 sin cambio; concurrencia con una inserción y siete sin cambio; tablas nuevas con índices 10.199.040 bytes; restauración temporal de datos aprobada. El ensayo no demuestra por sí solo REST sobre valores reales, recuperación completa, respaldo independiente ni viabilidad presupuestaria.

## Capacidad medida y proyección condicional

Sobre los 349.146.259 bytes de base informados por ARGUS y el límite decimal de 500.000.000 bytes, agregar 10.199.040 bytes mantendría hipotéticamente 140.654.701 bytes libres, antes de aprobaciones, tablas antiguas adicionales, crecimiento de EC-021 y otros objetos. No se midió directamente producción; son cifras de fechas distintas y una aproximación, no garantía de cuota. Los 108 archivos originales ocupan 39.945.829 bytes comprimidos y los 48 manifiestos 3.036.639 bytes; junto con las tablas medidas suman 53.181.508 bytes, en medios distintos y sin contar copias ni WAL.

Los 28 manifiestos de páginas UVA/CER existentes ocupan 1.279.460 bytes (45.695 por página en promedio). Como escenario ilustrativo, 14 páginas nuevas por día con igual tamaño agregarían aproximadamente 233,5 MB de manifiestos al año, además de los originales descargados y la base. Doce ediciones de `tas2_ser.txt` al tamaño comprimido de la última agregarían aproximadamente 215 MB de archivos por año. El volumen real depende de frecuencia y cambios; una ventana incremental reduciría tráfico, pero necesita una política de revisión histórica comprobada. No activar una tarea periódica basándose en estas cifras.

## Criterios de aceptación pendientes

- REST: dos valores oficiales aprobados temporalmente, fechas, unidades, decimales, exclusión de pendientes y fixtures sintéticos. Revocar mediante eventos al terminar. Retirar mediante eventos cualquier aprobación pública anterior de fixtures positivamente identificados como `fuente=test`.
- Reproducir las cuatro migraciones en un stack local independiente; respaldar y restaurar datos, secuencias y comprobar integridad, funciones, roles, RLS y privilegios efectivos. Conservar bitácora y backup. No tocar el stack EC-021.
- Crear un paquete local comprimido con archivo CAS, manifiestos, respaldo, migraciones e inventario SHA-256. ARGUS informó que solo existe el disco C: y evaluará Google Drive existente. Una copia local no es recuperación independiente; la copia externa, su costo, capacidad y restauración siguen pendientes de verificación.
- Verificar cupos reales y límites de gasto de Supabase y GitHub Actions, egreso, almacenamiento, consumo de EC-021 y crecimiento compartido. Propuesta: alerta de capacidad a 400 MB o proyección de 90 días por encima de 425 MB; bloquear carga EC-022 si llega a 425 MB o si lote más reserva de 50 MB superaría 500 MB. Son límites propuestos, no aprobados.
- Resolver discrepancias de comparabilidad UVA/agregados y RIPTE antes de autorizar las series afectadas. No elegir una revisión por defecto cuando la evidencia oficial sea contradictoria.

## Procedimiento de implementación productiva, todavía NO autorizado

1. Con DEC-006 y criterios anteriores aprobados, identificar versión exacta de migraciones, roles efectivos, compatibilidad, ventana, responsable y alcance. Revisar manualmente diferencias con producción y confirmar que no hay colisiones de roles. No usar `service_role` compartida.
2. Preparar y probar recuperación independiente de esquema, funciones, permisos, datos y secuencias; copiar fuentes y manifiestos a medio existente y verificar sus hashes. No continuar si el respaldo o la capacidad no se verifican.
3. En una ventana autorizada aplicar las migraciones auditadas en orden, con escritor y aprobador exclusivos y tareas deshabilitadas. Validar ACL efectivas, RLS, vista REST, fuente y valores; cargar por lotes idempotentes con monitoreo de espacio y sin aprobar automáticamente.
4. Aprobar explícitamente solo revisiones verificadas; comprobar fechas, unidades y alcance del contrato REST, y monitorear consumo antes de habilitar cualquier rutina. La rutina actual es manual y solo lectura, protegida por `EC022_PROBE_ENABLED=1`; permanece desactivada y anota fallos en Actions. Su control de capacidad requiere métricas compartidas recientes (máximo 24 horas) y falla cerrado si faltan; genera anotación de advertencia o bloquea según los límites propuestos. No verifica por sí solo el presupuesto de Actions ni egreso, ni existe alerta externa o escritura productiva automatizada verificada.
5. Ante fallo, detener tarea y bloquear identidad de ingesta; retirar publicaciones por eventos de revocación preservando observaciones y revisiones. Restaurar solo con un procedimiento ensayado y autorización explícita; no hacer DROP ni reemplazar datos históricos. Registrar hora, backup, hashes, riesgos y resultado antes de cualquier reanudación.

El script `scripts/ec022_controles_finales.ps1` fue preparado para el laboratorio existente y un stack local nuevo de recuperación; no se ejecutó en Docker desde Codex. Genera el paquete local y permite opcionalmente verificar una copia en otro volumen si más adelante existe. No habilita automatización ni escribe en producción.
