# EC-053 COMEX detalle — socios y rubros (robot apagado)

Carga cada mes los socios comerciales (cuadro 25) y los rubros con subrubros (cuadros 10 y 16) del ICA oficial del INDEC. Solo INSERT, apagado por defecto. El total mensual lo sigue cargando EC-021 y va primero: este robot se niega a cargar un mes si el total no está en `datos_comex`.

## Pasos manuales (Supabase y GitHub)

1. **Crear las tablas y permisos** en el SQL Editor de `argentinomics-db` (archivo `EC-053_crear_tablas.sql`). Es solo creación, no toca datos existentes.
2. **Credencial:** el robot reutiliza el rol `ec021_comex_writer` y el secreto `EC021_COMEX_DB_DSN`. Si EC-021 todavía no está activado, hay que hacer primero sus pasos 1 y 2 (`COMEX_MONTHLY_ACTIVATION_20261126.md`).
3. **Interruptor:** crear la variable de repositorio `EC053_COMEX_DETAIL_WRITES_ENABLED=true`.
4. **Prueba:** ejecutar el workflow `EC-053 COMEX detalle` desde `main` con `release_month=2026-12` y `apply=true`. Esperado la primera vez con noviembre: `inserted`; la segunda: `no_change`.
5. **Apagar:** poner la variable en `false`. El monitor sigue leyendo sin credenciales.

## Qué valida antes de escribir

- Que el título de cada cuadro diga el mes pedido.
- Que los países del cuadro 25 sumen el total de exportaciones y de importaciones.
- Que los rubros de los cuadros 10 y 16 sumen su total, y que ambos totales coincidan con los del cuadro 25.
- Que el total mensual exista en `datos_comex` y coincida.
- Un mes ya cargado se compara valor por valor: si el INDEC lo revisó, falla sin modificar nada.

## Reversión

Apagar la variable. Para sacar un mes cargado hace falta el rol dueño de la tabla (el robot no tiene DELETE).
