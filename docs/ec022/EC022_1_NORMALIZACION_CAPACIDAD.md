# EC-022.1: ensayo local de normalización y capacidad

Estado: prototipo de cálculo, no migración, no escritor operativo. Ninguna descarga ni revisión existente se elimina. La vía de carga anterior por hash de página queda desactivada, pues repetir la descarga provoca revisiones espurias. No ejecutar el anterior script de continuación para cargar; detendrá la operación antes de escribir observaciones.

`scripts.ec022_normalizar_candidatos` valida los respaldos originales, el hash de cada fuente y su parser; calcula una huella SHA-256 de serie, período, valor decimal canónico y fecha de publicación. Dos versiones iguales en distintas páginas comparten revisión económica, mientras el registro de descarga conserva hash, URL y fecha real. La primera descarga que demuestra cada revisión se conserva como procedencia. Una diferencia de valor o fecha de publicación produce una nueva revisión. Este cálculo no constituye todavía un mecanismo durable de auditoría de todas las apariciones de una observación en descargas posteriores: para reconstruirlas se deben conservar los bytes de cada respuesta y una forma verificable de recuperarlos, sin depender de servicios de costo no verificado.

Sobre los respaldos reales: 43.550 filas vinculadas a fuente, 39 descargas, 29.404 períodos y 29.405 revisiones económicas distintas, incluida una revisión adicional. No se fusionaron valores contradictorios. Se requieren reglas explícitas para selección y revocación de publicaciones, migración incremental, permisos, RLS, concurrencia y conservación de procedencias históricas antes de aplicar esta estructura al laboratorio.

## Simulación local con índices

`tests/ec022_simular_capacidad.sql` parte de los registros reales en el PostgreSQL 17 aislado y crea exclusivamente tablas temporales que se eliminan mediante rollback. Usa identificadores de igual longitud a SHA-256 para medir, no como huellas de seguridad. Supuestos sintéticos: 14 metadatos de descarga por día; dos observaciones diarias; cada 30 días, 20 nuevos períodos mensuales y 10 revisiones de estos; un evento de aprobación por revisión. Los eventos son supuestos de capacidad, no publicaciones oficiales. La simulación incluye índices, metadatos de descarga, revisiones y aprobaciones, pero no almacena bytes de las descargas ni WAL ni la estructura antigua que sería preservada al migrar. El número de descargas refleja páginas, no que 14 peticiones por día sean necesarias o autorizadas.

| Horizonte | Descargas | Revisiones | Aprobaciones | Descargas e índices | Revisiones e índices | Aprobaciones e índices | Total |
|---|---:|---:|---:|---:|---:|---:|---:|
| Inicial | 39 | 29.405 | 29.404 | 81.920 | 7.815.168 | 7.421.952 | 15.319.040 |
| 12 meses (365 días) | 5.149 | 30.495 | 30.494 | 2.998.272 | 8.093.696 | 7.667.712 | 18.759.680 |
| 36 meses (1.095 días) | 15.369 | 32.675 | 32.674 | 8.691.712 | 8.765.440 | 8.257.536 | 25.714.688 |

Los totales de horizonte son medidas físicas de una estructura experimental y no predicen exactamente una migración real; no pueden sumarse sin más al costo de la estructura actual. La medición inicial de esta tabla de resultados depende del orden de carga y sus índices; reproducir el ensayo para obtener el valor exacto del entorno. Las fuentes crudas deben presupuestarse por separado con duplicación y recuperación verificables.

## Controles preventivos propuestos

Antes de cada carga, medir espacio global de la organización/proyecto y disco/WAL, más la pendiente histórica de crecimiento de EC-021 y demás tablas. Estimar bytes del siguiente lote, índices, eventos, coexistencia entre esquemas durante migración y margen de recuperación; abortar ante falta de datos. No fijar un umbral aislado solo para EC-022. Propuesta pendiente de aprobación operativa: alerta al alcanzar 400 MB o si la proyección compartida a 90 días supera 425 MB; bloqueo de nuevas cargas EC-022 al alcanzar 425 MB o si un lote proyectado más reserva de 50 MB excede 500 MB. Estos límites conservadores no sustituyen política de capacidad de ARGUS ni son garantía frente a cargas de terceros. Medir también egress real y presupuesto/cupos de Actions antes de cualquier habilitación.

Quedan pendientes implementación de la migración normalizada con trazabilidad completa, escritor exclusivo, pruebas de RLS e idempotencia, comprobación en Supabase local existente, REST, respaldo y recuperación, y automatización con alertas desactivada. No apto para cierre.
