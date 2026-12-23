"""EC-044 Agro: precio diario de seis granos, en pesos (FAS teórico) y en dólares (FOB oficial).

Una fila por día hábil en public.agro_precios_diarios. La fuente del precio en pesos muestra solo
sus últimas nueve publicaciones: cada corrida guarda las que falten. Solo agrega filas: si la
fuente corrige un precio ya guardado, avisa y no lo pisa.

  python -m scripts.ec044_agro_precios --source-only   lee las fuentes, sin base
  python -m scripts.ec044_agro_precios --check-db      compara con la base, sin escribir
  python -m scripts.ec044_agro_precios --commit        guarda lo que falta (requiere el interruptor)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import time
from typing import Callable
from urllib.error import HTTPError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

FAS_URL = "https://dinem.magyp.gob.ar/dinem_fas.cfas_all.aspx"
FOB_URL = "https://www.magyp.gob.ar/sitio/areas/ss_mercados_agropecuarios/ws/ssma/precios_fob.php"
HOSTS = {"dinem.magyp.gob.ar", "www.magyp.gob.ar"}
MAX_BYTES = 1_000_000

ROLE = "ec021_agro_fob_writer"
TABLE = "public.agro_precios_diarios"
SWITCH = "EC044_AGRO_PRECIOS_WRITES_ENABLED"

# grano: (columna en la planilla de FAS, posición del FOB oficial). La cebada es la cervecera.
# Maíz 10059010190Y es la posición del resumen de precios de Agricultura; el robot EC-021 usa otra.
GRANOS = {
    "soja": (6, "12019000190C"),
    "maiz": (2, "10059010190Y"),
    "trigo": (1, "10019900110W"),
    "girasol": (7, "12060090910Y"),
    "sorgo": (5, "10079000100W"),
    "cebada": (3, "10039010100G"),
}
FAS_COLUMNS = 10
FAS_LIMITS = (10_000, 100_000_000)
FOB_LIMITS = (20, 10_000)
MAX_JUMP = 2          # de un día al otro; un dígito de más o de menos da 10
MAX_AGE_DAYS = 7      # sin publicaciones nuevas
MAX_PENDING_DAYS = 4  # un día con precio en pesos y sin precio de exportación
COLUMNS = [f"{g}_ars" for g in GRANOS] + [f"{g}_usd" for g in GRANOS] + ["circular"]


class AgroError(ValueError):
    pass


# ── Lectura ────────────────────────────────────────────────────────
def fetch(url: str, *, opener: Callable = urlopen, wait: Callable[[float], None] = time.sleep) -> str:
    """Reintenta las fallas pasajeras (5xx o sin respuesta). Un rechazo del sitio (4xx) no se insiste."""
    request = Request(url, headers={"User-Agent": "EconomiaCriolla-EC044/1.0"})
    host = urlparse(url).hostname
    for pause in (5, 20, None):
        try:
            with opener(request, timeout=20) as response:
                if urlparse(response.url).hostname not in HOSTS:
                    raise AgroError("La fuente redirige a otro sitio")
                raw = response.read(MAX_BYTES + 1)
            break
        except HTTPError as error:
            if error.code < 500 or pause is None:
                raise AgroError(f"{host} respondió {error.code}") from None
        except OSError as error:
            if pause is None:
                raise AgroError(f"{host} no responde ({type(error).__name__})") from None
        wait(pause)
    if len(raw) > MAX_BYTES:
        raise AgroError("Respuesta demasiado grande")
    return raw.decode("utf-8-sig")


def fetch_fob(day: dt.date, *, get: Callable[[str], str] = fetch, wait: Callable[[float], None] = time.sleep) -> object:
    """La fuente rechaza pedidos seguidos con un texto "Too Many Requests" y código 200."""
    url = FOB_URL + "?" + urlencode({"Fecha": day.strftime("%d/%m/%Y")})
    for pause in (1.5, 5, 15):
        wait(pause)
        text = get(url)
        if not text.lstrip().startswith("Error"):
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                raise AgroError("El FOB no es JSON") from None
    raise AgroError("La fuente del FOB rechaza los pedidos")


def parse_fas(html: str, today: dt.date) -> dict[dt.date, dict[str, int]]:
    match = re.search(r"""name="W0031GridContainerDataV"\s+value='([^']*)'""", html)
    if not match:
        raise AgroError("La página del precio en pesos cambió")
    try:
        rows = json.loads(match.group(1).replace("&quot;", '"'))
    except json.JSONDecodeError:
        raise AgroError("La planilla del precio en pesos no se puede leer") from None
    if not isinstance(rows, list) or not rows:
        raise AgroError("La planilla del precio en pesos está vacía")
    out: dict[dt.date, dict[str, int]] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) != FAS_COLUMNS:
            raise AgroError("La planilla del precio en pesos cambió de columnas")
        try:
            day = dt.datetime.strptime(str(row[0]).strip(), "%d/%m/%Y").date()
            values = {g: int(str(row[column]).strip()) for g, (column, _) in GRANOS.items()}
        except ValueError:
            raise AgroError("Fecha o precio en pesos inválido") from None
        if day > today or day.weekday() >= 5 or day in out:
            raise AgroError("Fecha en pesos futura, repetida o de fin de semana")
        if any(not FAS_LIMITS[0] <= v <= FAS_LIMITS[1] for v in values.values()):
            raise AgroError("Precio en pesos fuera de rango")
        out[day] = values
    return out


def parse_fob(payload: object, day: dt.date) -> dict | None:
    """Precio de los seis granos y circular. None si ese día todavía no se publicó."""
    posts = payload.get("posts") if isinstance(payload, dict) else None
    if payload == [] or (isinstance(payload, dict) and not posts):
        return None
    if not isinstance(posts, list):
        raise AgroError("El FOB cambió de formato")
    month = day.year * 12 + day.month
    values: dict[str, int] = {}
    circulars = set()
    for grano, (_, code) in GRANOS.items():
        options = []
        for post in posts:
            if not isinstance(post, dict) or post.get("posicion") != code:
                continue
            if str(post.get("fecha", ""))[:10] != day.isoformat():
                raise AgroError("El FOB es de otra fecha")
            try:
                start = int(post["añoDesde"]) * 12 + int(post["mesDesde"])
                end = int(post["añoHasta"]) * 12 + int(post["mesHasta"])
            except (KeyError, TypeError, ValueError):
                raise AgroError("Embarque inválido") from None
            # El último día hábil del mes la circular ya arranca en el mes siguiente.
            if start <= month + 1 and end >= month:
                options.append((start, post))
        if not options:
            raise AgroError(f"Falta el FOB de {grano}")
        first = min(start for start, _ in options)
        chosen = [post for start, post in options if start == first]
        if len(chosen) != 1:
            raise AgroError(f"FOB repetido de {grano}")
        price = chosen[0].get("precio")
        if isinstance(price, bool) or not isinstance(price, (int, float)) or price != int(price):
            raise AgroError(f"FOB inválido de {grano}")
        if not FOB_LIMITS[0] <= price <= FOB_LIMITS[1]:
            raise AgroError(f"FOB fuera de rango de {grano}")
        values[grano] = int(price)
        circulars.add(str(chosen[0].get("circular", "")).strip())
    if len(circulars) != 1 or not (circular := circulars.pop()).isdecimal():
        raise AgroError("Circular inválida")
    return {"values": values, "circular": int(circular)}


def build_row(day: dt.date, fas: dict[str, int], fob: dict) -> dict:
    row: dict = {"fecha": day, "circular": fob["circular"]}
    for grano in GRANOS:
        row[f"{grano}_ars"] = fas[grano]
        row[f"{grano}_usd"] = fob["values"][grano]
    return row


# ── Decisión ───────────────────────────────────────────────────────
def check_jump(row: dict, previous: dict | None) -> None:
    for column in COLUMNS[:-1] if previous else []:
        ratio = row[column] / previous[column]
        if not 1 / MAX_JUMP <= ratio <= MAX_JUMP:
            raise AgroError(f"Salto absurdo en {column} del {row['fecha'].isoformat()}")


def plan(fas: dict[dt.date, dict[str, int]], existing: dict[dt.date, dict], today: dt.date,
         read_fob: Callable[[dt.date], dict | None]) -> dict:
    """Qué filas agregar y qué avisar. No escribe."""
    new: list[dict] = []
    warnings: list[str] = []
    newest = max(fas)
    if (today - newest).days > MAX_AGE_DAYS:
        warnings.append(f"Sin publicaciones nuevas desde el {newest.isoformat()}")
    known = dict(existing)
    for day in sorted(fas):
        if day in existing:
            changed = [g for g in GRANOS if existing[day][f"{g}_ars"] != fas[day][g]]
            if changed:
                warnings.append(f"La fuente corrigió {', '.join(changed)} del {day.isoformat()}; no se pisa")
            continue
        try:
            fob = read_fob(day)
            if fob is None:
                if (today - day).days > MAX_PENDING_DAYS:
                    warnings.append(f"Sigue sin FOB el {day.isoformat()}")
                continue
            row = build_row(day, fas[day], fob)
            before = [d for d in known if d < day]
            check_jump(row, known[max(before)] if before else None)
        except AgroError as error:
            # Un día con problemas no frena a los demás.
            warnings.append(f"{day.isoformat()}: {error}")
            continue
        known[day] = row
        new.append(row)
    return {"new": new, "warnings": warnings}


# ── Corrida ────────────────────────────────────────────────────────
def read_plan(existing: dict[dt.date, dict], today: dt.date) -> dict:
    return plan(parse_fas(fetch(FAS_URL), today), existing, today, lambda day: parse_fob(fetch_fob(day), day))


def report(result: dict, *, status: str, inserted: int = 0) -> dict:
    return {"status": status, "nuevas": [{**r, "fecha": r["fecha"].isoformat()} for r in result["new"]],
            "avisos": result["warnings"], "filas_guardadas": inserted}


def run(mode: str) -> dict:
    today = dt.datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).date()
    if mode == "source":
        return report(read_plan({}, today), status="solo_fuente")
    if mode == "commit" and os.getenv(SWITCH) != "true":
        raise AgroError("El interruptor de escritura está apagado")
    dsn = os.getenv("EC021_AGRO_FOB_DB_DSN", "")
    if not dsn:
        raise AgroError("Falta la conexión a la base")
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10, autocommit=True) as conn:
        # Las fuentes se leen fuera de la transacción, para no dejarla abierta mientras responden.
        with conn.cursor() as cur:
            cur.execute("SELECT current_user AS rol")
            if cur.fetchone()["rol"] != ROLE:
                raise AgroError("Usuario de base equivocado")
            cur.execute(f"SELECT fecha,{','.join(COLUMNS)} FROM {TABLE} ORDER BY fecha DESC LIMIT 20")
            existing = {row["fecha"]: row for row in cur.fetchall()}
        result = read_plan(existing, today)
        if mode == "check" or not result["new"]:
            return report(result, status="comparado_sin_escribir" if mode == "check" else "sin_cambios")
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '15s'")
            cur.execute("SET LOCAL lock_timeout = '5s'")
            one = "(" + ",".join(["%s"] * (len(COLUMNS) + 1)) + ")"
            cur.execute(
                f"INSERT INTO {TABLE} (fecha,{','.join(COLUMNS)}) VALUES " + ",".join([one] * len(result["new"])),
                [value for r in result["new"] for value in (r["fecha"], *(r[c] for c in COLUMNS))],
            )
            if cur.rowcount != len(result["new"]):
                raise AgroError("Se guardaron menos filas que las esperadas")
        return report(result, status="guardado", inserted=len(result["new"]))


def main() -> int:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--source-only", dest="mode", action="store_const", const="source")
    group.add_argument("--check-db", dest="mode", action="store_const", const="check")
    group.add_argument("--commit", dest="mode", action="store_const", const="commit")
    try:
        result = run(parser.parse_args().mode)
    except AgroError as error:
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
