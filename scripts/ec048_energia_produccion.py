"""EC-048 Energía: producción mensual oficial de petróleo y gas (SESCO, Secretaría de Energía).

Lee el archivo oficial completo y guarda en public.energia_produccion_oficial los meses nuevos y los
que Energía corrigió. Solo agrega filas: una corrección es otra fila con la fecha de la publicación
nueva, y el sitio usa la última de cada mes.

  python -m scripts.ec048_energia_produccion --source-only   lee la fuente, sin base
  python -m scripts.ec048_energia_produccion --check-db      compara con la base, sin escribir
  python -m scripts.ec048_energia_produccion --commit        guarda lo que falta (requiere el interruptor)
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import io
import json
import os
import re
import time
import zipfile
from collections import defaultdict
from email.utils import parsedate_to_datetime
from typing import IO, Callable
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

URL = "https://www.argentina.gob.ar/sites/default/files/sescoweb_produccion_01.zip"
HOST = "www.argentina.gob.ar"
MAX_ZIP = 80_000_000
MAX_XML = 1_500_000_000  # hoy el más grande pesa unos 290 MB

ROLE = "ec021_agro_fob_writer"
TABLE = "public.energia_produccion_oficial"
SWITCH = "EC048_ENERGIA_PRODUCCION_WRITES_ENABLED"

COLUMNS = ["petroleo_m3", "petroleo_nc_m3", "gas_mm3", "gas_nc_mm3"]
# "No convencional" es una parte del total, no se suma. La gasolina estabilizada queda afuera.
OIL = ["Producción Primaria (m3)", "Producción Secundaria (m3)",
       "Producción por Recuperación Asistida (m3)", "Producción de Condensado (m3)"]
OIL_SHALE = "Producción No Convencional (m3)"
GAS = ["Gas de Alta Presión (Mm3)", "Gas de Media Presión (Mm3)", "Gas de Baja Presión (Mm3)"]
GAS_SHALE = "Gas No Convencional (Mm3)"
LIMITS = {"petroleo_m3": (1_000_000, 15_000_000), "gas_mm3": (2_000_000, 15_000_000)}
FIRST = "2019-01"
MAX_AGE_DAYS = 80    # desde el fin del último mes publicado
MAX_REVISION = 0.10  # una corrección mayor necesita una persona


class EnergiaError(ValueError):
    pass


# ── Descarga ───────────────────────────────────────────────────────
def request(method: str, *, opener: Callable = urlopen, wait: Callable[[float], None] = time.sleep) -> tuple[dt.date, bytes]:
    """Fecha de publicación y contenido. Reintenta las fallas pasajeras; un 4xx no se insiste."""
    req = Request(URL, method=method, headers={"User-Agent": "EconomiaCriolla-EC048/1.0"})
    for pause in (5, 20, None):
        try:
            with opener(req, timeout=60) as response:
                if urlparse(response.url).hostname != HOST:
                    raise EnergiaError("La fuente redirige a otro sitio")
                modified = response.headers.get("Last-Modified")
                raw = b"" if method == "HEAD" else response.read(MAX_ZIP + 1)
            break
        except HTTPError as error:
            if error.code < 500 or pause is None:
                raise EnergiaError(f"La fuente respondió {error.code}") from None
        except OSError as error:
            if pause is None:
                raise EnergiaError(f"La fuente no responde ({type(error).__name__})") from None
        wait(pause)
    if len(raw) > MAX_ZIP:
        raise EnergiaError("El archivo es demasiado grande")
    try:
        return parsedate_to_datetime(modified).date(), raw
    except (TypeError, ValueError):
        raise EnergiaError("La fuente no dice cuándo se publicó el archivo") from None


# ── Lectura del Excel ──────────────────────────────────────────────
# Las hojas muestran solo el año en curso. La serie completa está en los datos de las tablas dinámicas.
def value_of(item: str) -> str:
    return html.unescape(item[item.index('"') + 1:item.rindex('"')])


def read_fields(definition: str) -> tuple[list[str], dict[str, list[str]]]:
    names, shared = [], {}
    for attrs, body in re.findall(r"<cacheField ([^>]*?)(?:/>|>(.*?)</cacheField>)", definition, re.S):
        if 'databaseField="0"' in attrs:
            continue
        name = html.unescape(re.search(r'name="([^"]*)"', attrs).group(1))
        names.append(name)
        shared[name] = [html.unescape(v) for v in re.findall(r'<[nsdb] v="([^"]*)"', body)]
    return names, shared


def read_records(stream: IO[bytes], names: list[str], shared: dict[str, list[str]]) -> dict[str, dict[str, float]]:
    """Suma la cantidad por mes y concepto. Lee de a partes: el XML no entra entero en memoria."""
    try:
        year, month, concept, amount = (names.index(n) for n in ("anio", "mes", "concepto", "cantidad"))
    except ValueError:
        raise EnergiaError("El archivo cambió de columnas") from None

    def read(item: str, column: int) -> str:
        return shared[names[column]][int(value_of(item))] if item.startswith("<x") else value_of(item)

    sums: dict[tuple[str, str, str], float] = defaultdict(float)
    text = io.TextIOWrapper(stream, encoding="utf-8")
    buffer, started = "", False
    try:
        while chunk := text.read(1 << 22):
            buffer += chunk
            if not started:
                start = buffer.find("<r>")
                if start < 0:
                    continue
                buffer, started = buffer[start:], True
            rows = buffer.split("</r>")
            buffer = rows.pop()
            for row in rows:
                items = row[row.index("<r>") + 3:].split("/>")
                if len(items) != len(names) + 1:
                    raise EnergiaError("Una fila tiene otra cantidad de columnas")
                if items[amount].startswith("<m"):
                    continue
                number = float(read(items[amount], amount))
                if number:
                    # Se acumula por el código crudo y se traduce al final: son más de un millón de filas.
                    sums[(items[year], items[month], items[concept])] += number
        out: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        for (y, m, c), total in sums.items():
            out[f"{int(float(read(y, year)))}-{int(float(read(m, month))):02d}"][read(c, concept)] += total
    except (IndexError, ValueError) as error:
        if isinstance(error, EnergiaError):
            raise
        raise EnergiaError("El archivo tiene un dato que no se puede leer") from None
    return out


def read_workbook(raw: bytes) -> dict[str, dict[str, float]]:
    try:
        outer = zipfile.ZipFile(io.BytesIO(raw))
        books = [i for i in outer.infolist() if i.filename.lower().endswith(".xlsx")]
        if len(books) != 1 or books[0].file_size > 2 * MAX_ZIP:
            raise EnergiaError("El zip no trae un único Excel")
        book = zipfile.ZipFile(io.BytesIO(outer.read(books[0])))
        months: dict[str, dict[str, float]] = defaultdict(dict)
        definitions = [n for n in book.namelist() if re.fullmatch(r"xl/pivotCache/pivotCacheDefinition\d+\.xml", n)]
        for name in definitions:
            names, shared = read_fields(book.read(name).decode("utf-8"))
            if not {OIL[0], GAS[0]} & set(shared.get("concepto", [])):
                continue
            records = name.replace("Definition", "Records")
            if book.getinfo(records).file_size > MAX_XML:
                raise EnergiaError("El Excel es demasiado grande")
            with book.open(records) as stream:
                for period, concepts in read_records(stream, names, shared).items():
                    if set(months[period]) & set(concepts):
                        raise EnergiaError("Hay un concepto repetido en dos tablas")
                    months[period].update(concepts)
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError):
        raise EnergiaError("El archivo no se puede abrir") from None
    return months


def build(months: dict[str, dict[str, float]], published: dt.date) -> dict[str, dict[str, int]]:
    """Una fila por mes. Falla si falta un mes, un concepto principal o un número tiene un tamaño imposible."""
    if not months:
        raise EnergiaError("El archivo no trae producción")
    last = max(months)
    if last >= published.strftime("%Y-%m"):
        raise EnergiaError("Hay un mes que todavía no terminó")
    out: dict[str, dict[str, int]] = {}
    year, month = map(int, FIRST.split("-"))
    while (period := f"{year}-{month:02d}") <= last:
        values = months.get(period)
        if not values or any(c not in values for c in (OIL[0], OIL[1], OIL_SHALE, GAS_SHALE, *GAS)):
            raise EnergiaError(f"Falta producción de {period}")
        row = {"petroleo_m3": round(sum(values.get(c, 0) for c in OIL)), "petroleo_nc_m3": round(values[OIL_SHALE]),
               "gas_mm3": round(sum(values[c] for c in GAS)), "gas_nc_mm3": round(values[GAS_SHALE])}
        for column, (low, high) in LIMITS.items():
            if not low <= row[column] <= high:
                raise EnergiaError(f"{column} de {period} está fuera de rango")
        if not (0 < row["petroleo_nc_m3"] <= row["petroleo_m3"] and 0 < row["gas_nc_mm3"] <= row["gas_mm3"]):
            raise EnergiaError(f"La parte no convencional de {period} no cierra")
        out[period] = row
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


# ── Decisión ───────────────────────────────────────────────────────
def month_end(period: str) -> dt.date:
    year, month = map(int, period.split("-"))
    return dt.date(year + month // 12, month % 12 + 1, 1) - dt.timedelta(days=1)


def age_warnings(last: str, today: dt.date) -> list[str]:
    return [f"Sin meses nuevos después de {last}"] if (today - month_end(last)).days > MAX_AGE_DAYS else []


def plan(source: dict[str, dict[str, int]], existing: dict[str, dict], published: dt.date, today: dt.date) -> dict:
    """Qué filas agregar y qué avisar. `existing` tiene la última versión de cada mes. No escribe."""
    new, warnings = [], age_warnings(max(source), today)
    for period, row in source.items():
        old = existing.get(period)
        if old:
            changed = [c for c in COLUMNS if old[c] != row[c]]
            if not changed:
                continue
            if old["publicado"] >= published:
                warnings.append(f"{period} cambió sin una fecha de publicación nueva; no se guarda")
                continue
            if any(abs(row[c] / old[c] - 1) > MAX_REVISION for c in changed):
                warnings.append(f"Energía corrigió {period} más de {MAX_REVISION:.0%}; no se guarda")
                continue
        new.append({"periodo": dt.date.fromisoformat(f"{period}-01"), "publicado": published, **row})
    return {"new": new, "warnings": warnings}


# ── Corrida ────────────────────────────────────────────────────────
def report(result: dict, *, status: str, inserted: int = 0) -> dict:
    rows = [{**r, "periodo": r["periodo"].isoformat()[:7], "publicado": r["publicado"].isoformat()} for r in result["new"]]
    return {"status": status, "nuevas": len(rows), "ultimas": rows[-3:], "avisos": result["warnings"], "filas_guardadas": inserted}


def read_source() -> tuple[dt.date, dict[str, dict[str, int]]]:
    published, raw = request("GET")
    return published, build(read_workbook(raw), published)


def run(mode: str) -> dict:
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).date()
    if mode == "source":
        published, source = read_source()
        return report(plan(source, {}, published, today), status="solo_fuente")
    if mode == "commit" and os.getenv(SWITCH) != "true":
        raise EnergiaError("El interruptor de escritura está apagado")
    dsn = os.getenv("EC021_AGRO_FOB_DB_DSN", "")
    if not dsn:
        raise EnergiaError("Falta la conexión a la base")
    import psycopg
    from psycopg.rows import dict_row

    def connect():
        return psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10, autocommit=True)

    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT current_user AS rol")
        if cur.fetchone()["rol"] != ROLE:
            raise EnergiaError("Usuario de base equivocado")
        cur.execute(f"SELECT DISTINCT ON (periodo) periodo,publicado,{','.join(COLUMNS)} FROM {TABLE} ORDER BY periodo, publicado DESC")
        existing = {row["periodo"].isoformat()[:7]: row for row in cur.fetchall()}
    # Si el archivo es el mismo que ya se guardó, no hace falta bajar los 18 MB.
    if mode == "commit" and existing and request("HEAD")[0] <= max(r["publicado"] for r in existing.values()):
        return report({"new": [], "warnings": age_warnings(max(existing), today)}, status="sin_cambios")
    published, source = read_source()
    result = plan(source, existing, published, today)
    if mode == "check" or not result["new"]:
        return report(result, status="comparado_sin_escribir" if mode == "check" else "sin_cambios")
    # La lectura tarda un par de minutos: la conexión se abre de nuevo para guardar.
    fields = ["periodo", "publicado", *COLUMNS]
    with connect() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout = '15s'")
        cur.execute("SET LOCAL lock_timeout = '5s'")
        one = "(" + ",".join(["%s"] * len(fields)) + ")"
        cur.execute(f"INSERT INTO {TABLE} ({','.join(fields)}) VALUES " + ",".join([one] * len(result["new"])),
                    [r[f] for r in result["new"] for f in fields])
        if cur.rowcount != len(result["new"]):
            raise EnergiaError("Se guardaron menos filas que las esperadas")
    return report(result, status="guardado", inserted=len(result["new"]))


def main() -> int:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--source-only", dest="mode", action="store_const", const="source")
    group.add_argument("--check-db", dest="mode", action="store_const", const="check")
    group.add_argument("--commit", dest="mode", action="store_const", const="commit")
    try:
        result = run(parser.parse_args().mode)
    except EnergiaError as error:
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
