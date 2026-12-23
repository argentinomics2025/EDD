"""EC-051 Actividad: EMAE (total y 15 sectores) y PBI, de los Excel oficiales del INDEC.

Lee los tres archivos del INDEC y guarda en public.actividad_oficial los datos nuevos y los que el
INDEC corrigió. Solo agrega filas: una corrección es otra fila con la fecha de la publicación nueva.
Se guardan los índices y los montos, no las variaciones: el sitio las calcula.

  python -m scripts.ec051_actividad_indec --source-only   lee la fuente, sin base
  python -m scripts.ec051_actividad_indec --check-db      compara con la base, sin escribir
  python -m scripts.ec051_actividad_indec --commit        guarda lo que falta (requiere el interruptor)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import time
from email.utils import parsedate_to_datetime
from typing import Callable
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

HOST = "www.indec.gob.ar"
BASE = f"https://{HOST}/ftp/cuadros/economia/"
MAX_FILE = 20_000_000
XLS = b"\xd0\xcf\x11\xe0"  # el INDEC responde 200 con una página web cuando el archivo no existe

ROLE = "ec021_agro_fob_writer"
TABLE = "public.actividad_oficial"
SWITCH = "EC051_ACTIVIDAD_WRITES_ENABLED"

MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
QUARTERS = ["i", "ii", "iii", "iv"]
SECTORS = "ABCDEFGHIJKLMNO"
# Nombre del INDEC -> serie. La hoja sin estacionalidad y la original usan nombres distintos.
GDP = {"producto interno bruto": "pbi", "importaciones fob": "importaciones", "consumo privado": "consumo",
       "consumo público": "publico", "exportaciones fob": "exportaciones", "formación bruta de capital fijo": "inversion"}
GDP_SA = {"pib": "pbi", "importaciones": "importaciones", "consumo privado": "consumo", "consumo público": "publico",
          "fbcf": "inversion", "exportaciones": "exportaciones"}
FIRST = {"emae": "2004-01", "sectores": "2023-01", "pbi": "2019-01"}
MAX_AGE_DAYS = {"emae": 95, "sectores": 95, "pbi": 180}  # desde el fin del último período publicado

Series = dict[str, dict[str, float]]  # serie -> período -> valor


class ActividadError(ValueError):
    pass


# ── Descarga ───────────────────────────────────────────────────────
def fetch(name: str, *, opener: Callable = urlopen, wait: Callable[[float], None] = time.sleep) -> tuple[dt.date, bytes] | None:
    """Fecha de publicación y contenido, o None si el INDEC no tiene ese archivo."""
    request = Request(BASE + name, headers={"User-Agent": "EconomiaCriolla-EC051/1.0"})
    for pause in (5, 20, None):
        try:
            with opener(request, timeout=60) as response:
                if urlparse(response.url).hostname != HOST:
                    raise ActividadError("El INDEC redirige a otro sitio")
                modified = response.headers.get("Last-Modified")
                raw = response.read(MAX_FILE + 1)
            break
        except HTTPError as error:
            if error.code == 404:
                return None
            if error.code < 500 or pause is None:
                raise ActividadError(f"El INDEC respondió {error.code}") from None
        except OSError as error:
            if pause is None:
                raise ActividadError(f"El INDEC no responde ({type(error).__name__})") from None
        wait(pause)
    if not raw.startswith(XLS):
        return None
    if len(raw) > MAX_FILE:
        raise ActividadError(f"{name} es demasiado grande")
    try:
        moment = parsedate_to_datetime(modified)
        return moment.astimezone(dt.timezone(dt.timedelta(hours=-3))).date(), raw
    except (TypeError, ValueError):
        raise ActividadError(f"{name} no dice cuándo se publicó") from None


def gdp_suffixes(today: dt.date) -> list[str]:
    """Los archivos del PBI llevan el mes en que se publican: 03, 06, 09 y 12. Primero el más nuevo."""
    year, month = today.year, today.month - today.month % 3
    out = []
    for _ in range(3):
        if month == 0:
            year, month = year - 1, 12
        out.append(f"{month:02d}_{year % 100:02d}")
        month -= 3
    return out


# ── Lectura ────────────────────────────────────────────────────────
def sheet(raw: bytes, name: str) -> list[list]:
    import xlrd

    try:
        found = xlrd.open_workbook(file_contents=raw).sheet_by_name(name)
    except Exception as error:  # xlrd lanza varios tipos según dónde esté roto
        raise ActividadError(f"No se puede abrir la hoja {name} ({type(error).__name__})") from None
    return [found.row_values(i) for i in range(found.nrows)]


def text(cell) -> str:
    return " ".join(str(cell).split()).lower()


def year_of(cell) -> int | None:
    digits = str(cell).strip()[:4]
    return int(digits) if digits.isdigit() and 2000 <= int(digits) <= 2100 else None


def rows_by_period(rows: list[list], labels: list[str], step: int) -> dict[str, list]:
    """Filas con el año en la primera columna (solo en el primer período) y el mes o trimestre en la segunda."""
    out, year = {}, None
    for row in rows:
        year = year_of(row[0]) or year
        label = text(row[1]) if len(row) > 1 else ""
        if year and label in labels:
            period = f"{year}-{labels.index(label) * step + 1:02d}"
            if period in out:
                raise ActividadError(f"{period} está repetido")
            out[period] = row
    return out


def column(rows: dict[str, list], index: int, first: str) -> dict[str, float]:
    out = {}
    for period, row in rows.items():
        if period < first or index >= len(row) or row[index] == "":
            continue
        if not isinstance(row[index], float):
            raise ActividadError(f"{period} tiene un dato que no es un número")
        out[period] = row[index]
    return out


def find(header: list, start: str) -> int:
    matches = [i for i, cell in enumerate(header) if text(cell).startswith(start)]
    if len(matches) != 1:
        raise ActividadError(f"No se encuentra la columna {start!r}")
    return matches[0]


def read_emae(raw: bytes) -> Series:
    rows = sheet(raw, "Tabla")
    head = next((r for r in rows if text(r[0]).startswith("período")), [])
    months = rows_by_period(rows, MONTHS, 1)
    return {"emae": column(months, find(head, "índice serie original"), FIRST["emae"]),
            "emae_sa": column(months, find(head, "índice serie desestacionalizada"), FIRST["emae"])}


def read_sectors(raw: bytes) -> Series:
    rows = sheet(raw, "Tabla Letras")
    head = next((r for r in rows if text(r[0]).startswith("período")), [])
    months = rows_by_period(rows, MONTHS, 1)
    return {f"emae_{letter.lower()}": column(months, find(head, f"{letter.lower()} -"), FIRST["sectores"]) for letter in SECTORS}


def read_gdp(raw: bytes) -> Series:
    """Cuadro 1: una fila por componente y una columna por trimestre, en pesos de 2004."""
    rows = sheet(raw, "cuadro 1")
    if "precios de 2004" not in text(rows[1][0]):
        raise ActividadError("El cuadro 1 del PBI no está a precios de 2004")
    years, quarters = rows[3], rows[4]
    columns, year = {}, None
    for i, cell in enumerate(quarters):
        year = year_of(years[i]) or year
        label = text(cell)
        if year and label[:1] in "1234" and label.endswith("trimestre"):
            columns[f"{year}-{int(label[0]) * 3 - 2:02d}"] = i
    out: Series = {}
    for row in rows[5:]:
        name = next((s for start, s in GDP.items() if text(row[1]).startswith(start)), None)
        if name:
            if name in out:
                raise ActividadError(f"{name} está repetido en el PBI")
            out[name] = {p: row[i] for p, i in columns.items() if p >= FIRST["pbi"] and isinstance(row[i], float)}
    return out


def read_gdp_sa(raw: bytes) -> Series:
    rows = sheet(raw, "desestacionalizado n")
    head = [text(c) for c in next((r for r in rows if text(r[0]) == "año"), [])]
    quarters = rows_by_period(rows, QUARTERS, 3)
    if any(head.count(start) != 1 for start in GDP_SA):
        raise ActividadError("La hoja del PBI sin estacionalidad cambió de columnas")
    return {f"{name}_sa": column(quarters, head.index(start), FIRST["pbi"]) for start, name in GDP_SA.items()}


def next_period(period: str, step: int) -> str:
    year, month = map(int, period.split("-"))
    month += step
    return f"{year + (month - 1) // 12}-{(month - 1) % 12 + 1:02d}"


def period_end(period: str, step: int) -> dt.date:
    return dt.date.fromisoformat(next_period(period, step) + "-01") - dt.timedelta(days=1)


EXPECTED = {"emae": {"emae", "emae_sa"}, "sectores": {f"emae_{s.lower()}" for s in SECTORS},
            "pbi": {name + end for name in GDP.values() for end in ("", "_sa")}}


def validate(group: str, series: Series, published: dt.date) -> Series:
    """Todas las series del archivo completas, positivas y con el mismo último período."""
    if set(series) != EXPECTED[group]:
        raise ActividadError(f"Al archivo de {group} le faltan series")
    step = 3 if group == "pbi" else 1
    last = max((max(v, default="") for v in series.values()), default="")
    if not last:
        raise ActividadError(f"El archivo de {group} no trae datos")
    if period_end(last, step) >= published:
        raise ActividadError(f"{group}: {last} todavía no terminó")
    expected, period = [], FIRST[group]
    while period <= last:
        expected.append(period)
        period = next_period(period, step)
    for name, values in series.items():
        if sorted(values) != expected:
            raise ActividadError(f"{name} tiene períodos de más o de menos")
        if any(not 1 <= v <= 10_000_000 for v in values.values()):
            raise ActividadError(f"{name} tiene un valor imposible")
    return {name: {p: round(v, 4) for p, v in values.items()} for name, values in series.items()}


def read_source(today: dt.date) -> dict[str, tuple[dt.date, Series]]:
    out = {}
    for group, name, reader in (("emae", "sh_emae_mensual_base2004.xls", read_emae),
                                ("sectores", "sh_emae_actividad_base2004.xls", read_sectors)):
        got = fetch(name)
        if not got:
            raise ActividadError(f"El INDEC ya no tiene {name}")
        out[group] = got[0], validate(group, reader(got[1]), got[0])
    for suffix in gdp_suffixes(today):
        plain, adjusted = fetch(f"sh_oferta_demanda_{suffix}.xls"), fetch(f"sh_oferta_demanda_desest_{suffix}.xls")
        if plain and adjusted:
            published = max(plain[0], adjusted[0])
            out["pbi"] = published, validate("pbi", {**read_gdp(plain[1]), **read_gdp_sa(adjusted[1])}, published)
            return out
    raise ActividadError("El INDEC no tiene los archivos del PBI")


# ── Decisión ───────────────────────────────────────────────────────
def max_revision(name: str) -> float:
    """Una corrección mayor, o un cambio de año base, necesita una persona."""
    if name in ("emae", "emae_sa", "pbi", "pbi_sa"):
        return 0.03
    return 0.80 if name == "emae_b" else 0.20  # la pesca es chica y se corrige mucho


def plan(source: dict[str, tuple[dt.date, Series]], existing: dict[tuple[str, str], tuple[dt.date, float]], today: dt.date) -> dict:
    """Qué filas agregar y qué avisar. Un archivo se guarda entero o no se guarda. No escribe."""
    new, warnings = [], []
    for group, (published, series) in source.items():
        last = max(next(iter(series.values())))
        if (today - period_end(last, 3 if group == "pbi" else 1)).days > MAX_AGE_DAYS[group]:
            warnings.append(f"{group}: sin datos nuevos después de {last}")
        rows, problem = [], None
        for name, values in series.items():
            for period, value in values.items():
                old = existing.get((name, period))
                if old:
                    if abs(old[1] - value) < 0.00005:
                        continue
                    if old[0] >= published:
                        problem = f"{group}: {name} de {period} cambió sin una fecha de publicación nueva; no se guarda"
                    elif abs(value / old[1] - 1) > max_revision(name):
                        problem = f"{group}: el INDEC corrigió {name} de {period} más de {max_revision(name):.0%}; no se guarda"
                rows.append((name, dt.date.fromisoformat(f"{period}-01"), published, value))
        if problem:
            warnings.append(problem)
        else:
            new += rows
    return {"new": new, "warnings": warnings}


# ── Corrida ────────────────────────────────────────────────────────
def report(source: dict, result: dict, *, status: str, inserted: int = 0) -> dict:
    return {"status": status, "nuevas": len(result["new"]),
            "ultimos": {g: {"periodo": max(next(iter(s.values()))), "publicado": p.isoformat()} for g, (p, s) in source.items()},
            "avisos": result["warnings"], "filas_guardadas": inserted}


def run(mode: str) -> dict:
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).date()
    if mode == "commit" and os.getenv(SWITCH) != "true":
        raise ActividadError("El interruptor de escritura está apagado")
    dsn = os.getenv("EC021_AGRO_FOB_DB_DSN", "")
    if mode != "source" and not dsn:
        raise ActividadError("Falta la conexión a la base")
    source = read_source(today)
    if mode == "source":
        return report(source, plan(source, {}, today), status="solo_fuente")
    import psycopg

    with psycopg.connect(dsn, connect_timeout=10, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("SELECT current_user")
        if cur.fetchone()[0] != ROLE:
            raise ActividadError("Usuario de base equivocado")
        cur.execute(f"SELECT DISTINCT ON (serie, periodo) serie, periodo, publicado, valor FROM {TABLE} ORDER BY serie, periodo, publicado DESC")
        existing = {(s, p.isoformat()[:7]): (published, float(v)) for s, p, published, v in cur.fetchall()}
        result = plan(source, existing, today)
        if mode == "check" or not result["new"]:
            return report(source, result, status="comparado_sin_escribir" if mode == "check" else "sin_cambios")
        with conn.transaction():
            cur.execute("SET LOCAL statement_timeout = '30s'")
            cur.execute("SET LOCAL lock_timeout = '5s'")
            cur.executemany(f"INSERT INTO {TABLE} (serie, periodo, publicado, valor) VALUES (%s, %s, %s, %s)", result["new"])
            if cur.rowcount != len(result["new"]):
                raise ActividadError("Se guardaron menos filas que las esperadas")
    return report(source, result, status="guardado", inserted=len(result["new"]))


def main() -> int:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--source-only", dest="mode", action="store_const", const="source")
    group.add_argument("--check-db", dest="mode", action="store_const", const="check")
    group.add_argument("--commit", dest="mode", action="store_const", const="commit")
    try:
        result = run(parser.parse_args().mode)
    except ActividadError as error:
        print(json.dumps({"status": "rechazado", "motivo": str(error), "filas_guardadas": 0}, ensure_ascii=False))
        return 1
    except Exception as error:
        # Solo el tipo de error: el detalle puede incluir datos de la conexión.
        print(json.dumps({"status": "rechazado", "motivo": type(error).__name__, "filas_guardadas": 0}))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result["avisos"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
