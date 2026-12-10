# Workflows archivados (EC-028)

GitHub solo ejecuta los workflows de `.github/workflows/`. Los archivos de esta carpeta
son pruebas, sondeos y auditorías de una sola vez que ya cumplieron su función y se
guardan como evidencia. **No corren.**

Para volver a usar uno: moverlo de vuelta a `.github/workflows/` con un PR.
Los scripts y tests que usan siguen en `scripts/` y `tests/`.
Los robots viejos borrados quedan en el historial de git.
