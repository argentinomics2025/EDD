# EC-053 COMEX detalle — socios y rubros (robot apagado)

Carga cada mes los socios comerciales (cuadro 25) y los rubros con subrubros (cuadros 10 y 16) del ICA oficial del INDEC. Solo INSERT, apagado por defecto. El total mensual lo sigue cargando EC-021 y va primero: este robot se niega a cargar un mes si el total no está en `datos_comex`.

## Pasos manuales (Supabase y GitHub)

1. **Correr un solo SQL** en el SQL Editor de `argentinomics-db`: `EC-053_comercio_sql_completo.sql`. Crea las dos tablas nuevas y da al rol compartido `ec021_agro_fob_writer` solo SELECT e INSERT (también para que EC-021 cargue el total mensual). No modifica ni borra datos. Incluye la reversión al final.
2. **Credencial:** no hay ninguna nueva. EC-053 y EC-021 usan el rol `ec021_agro_fob_writer` y el secreto `EC021_AGRO_FOB_DB_DSN`, el mismo que ya usan Agro, Energía y Actividad.
3. **Interruptores:** crear las variables de repositorio `EC021_COMEX_WRITES_ENABLED=true` (total mensual) y `EC053_COMEX_DETAIL_WRITES_ENABLED=true` (socios y rubros).
4. **Prueba:** primero EC-021 (`release_month=2026-12`, `apply=true`; esperado `no_change`), luego ejecutar el workflow `EC-053 COMEX detalle` desde `main` con `release_month=2026-12` y `apply=true`. Esperado la primera vez con noviembre: `inserted`; la segunda: `no_change`.
5. **Apagar:** poner la variable en `false`. El monitor sigue leyendo sin credenciales.

## Qué valida antes de escribir

- Que el título de cada cuadro diga el mes pedido.
- Que los países del cuadro 25 sumen el total de exportaciones y de importaciones.
- Que los rubros de los cuadros 10 y 16 sumen su total, y que ambos totales coincidan con los del cuadro 25.
- Que el total mensual exista en `datos_comex` y coincida.
- Un mes ya cargado se compara valor por valor: si el INDEC lo revisó, falla sin modificar nada.

## Reversión

Apagar la variable. Para sacar un mes cargado hace falta el rol dueño de la tabla (el robot no tiene DELETE).
