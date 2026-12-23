"""EC-053 COMEX detalle: socios comerciales y rubros del ICA oficial del INDEC.

Complementa a EC-021 (que carga el total mensual). Este script:
  * lee el XLS oficial con el mismo descubrimiento acotado de EC-021,
  * valida cada cuadro contra su propio total y contra el título del mes,
  * por defecto NO toca la base: imprime lo que cargaría;
  * solo escribe con --commit, el interruptor EC053_COMEX_DETAIL_WRITES_ENABLED=true
    y la credencial exclusiva del rol compartido ec021_agro_fob_writer. Solo INSERT: un mes que ya
    existe se compara y, si difiere, falla sin modificar nada.
"""
import argparse
import hashlib
import json
import os
import re
from datetime import date
from decimal import Decimal

import xlrd

from ec021_comex_latest_link import MONTHS, candidates, download

WRITER_ROLE = "ec021_agro_fob_writer"  # rol compartido con Agro, Energía y Actividad
TOLERANCE = Decimal("0.001")

SOCIOS_BLOCKS = {"expo": (0, 1, 2), "impo": (5, 6, 7), "saldo": (10, 11, None)}
SOCIOS_COLUMNS = ("periodo", "pais", "expo_usd_m", "expo_var_ia", "impo_usd_m", "impo_var_ia", "saldo_usd_m")
RUBROS_COLUMNS = ("periodo", "flujo", "rubro", "subrubro", "valor_usd_m", "valor_prev_usd_m", "var_ia",
                  "acum_usd_m", "acum_prev_usd_m", "acum_var_ia")
RUBROS_SHEETS = {"expo": "c10", "impo": "c16"}


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return Decimal(str(value))


def clean(value):
    text = re.sub(r"\s*\(\d+\)|\*", "", str(value)).strip()
    return re.sub(r"\s+", " ", text)


def check_title(sheet, year, month):
    title = str(sheet.cell_value(0, 0)).casefold()
    if f"{MONTHS[month - 1]} de {year}".casefold() not in title:
        raise ValueError(f"Wrong ICA edition in {sheet.name}")


def read_socios(book, year, month):
    sheet = book.sheet_by_name("c25")
    check_title(sheet, year, month)
    found, totals = {}, {}
    for r in range(5, sheet.nrows):
        if str(sheet.cell_value(r, 0)).strip().startswith("Nota"):
            break
        for flow, (c_name, c_value, c_var) in SOCIOS_BLOCKS.items():
            name = clean(sheet.cell_value(r, c_name))
            value = number(sheet.cell_value(r, c_value))
            if not name or value is None:
                continue
            if name == "Total":
                totals[flow] = value
                continue
            var = number(sheet.cell_value(r, c_var)) if c_var is not None else None
            found.setdefault(name, {})[flow] = (value, var)
    if "expo" not in totals or "impo" not in totals:
        raise ValueError("ICA c25 totals missing")
    for flow in ("expo", "impo"):
        added = sum(v[flow][0] for v in found.values() if flow in v)
        if abs(added - totals[flow]) > TOLERANCE:
            raise ValueError(f"ICA c25 {flow} does not add up to its total")
    period = date(year, month, 1).isoformat()
    rows = []
    for name, flows in found.items():
        expo, impo = flows.get("expo"), flows.get("impo")
        balance = (expo[0] - impo[0]) if expo and impo else (flows["saldo"][0] if "saldo" in flows else None)
        rows.append({
            "periodo": period, "pais": name,
            "expo_usd_m": expo[0] if expo else None, "expo_var_ia": expo[1] if expo else None,
            "impo_usd_m": impo[0] if impo else None, "impo_var_ia": impo[1] if impo else None,
            "saldo_usd_m": balance,
        })
    return rows, totals


def read_rubros(book, year, month):
    period = date(year, month, 1).isoformat()
    rows, totals = [], {}
    for flow, name in RUBROS_SHEETS.items():
        sheet = book.sheet_by_name(name)
        check_title(sheet, year, month)
        parent, parent_sum, total = None, Decimal(0), None
        for r in range(5, sheet.nrows):
            c0, c1, c2 = (clean(sheet.cell_value(r, c)) for c in range(3))
            if c0.startswith(("Nota", "Fuente", "*")):
                break
            values = [number(sheet.cell_value(r, c)) for c in range(3, 9)]
            if values[0] is None:
                continue
            if c0.startswith("Total"):
                rubro, sub, total = "Total", "", values[0]
            elif c1:
                rubro, sub, parent = c1, "", c1
                parent_sum += values[0]
            elif c2 and parent:
                rubro, sub = parent, c2
            else:
                continue
            rows.append(dict(zip(RUBROS_COLUMNS, (period, flow, rubro, sub, *values))))
        if total is None or abs(parent_sum - total) > TOLERANCE:
            raise ValueError(f"ICA {name} rubros do not add up to the total")
        totals[flow] = total
    return rows, totals


def read_detail(body, year, month):
    book = xlrd.open_workbook(file_contents=body, on_demand=True)
    needed = {"c1", "c10", "c16", "c25"}
    if not needed.issubset(book.sheet_names()):
        raise ValueError("ICA workbook schema changed")
    socios, socios_totals = read_socios(book, year, month)
    rubros, rubros_totals = read_rubros(book, year, month)
    for flow in ("expo", "impo"):
        if abs(socios_totals[flow] - rubros_totals[flow]) > TOLERANCE:
            raise ValueError("ICA c25 and rubros totals disagree")
    return {"periodo": date(year, month, 1).isoformat(), "totals": socios_totals, "socios": socios, "rubros": rubros}


def find_edition(release_month):
    year, month = map(int, release_month.split("-"))
    year, month = (year - 1, 12) if month == 1 else (year, month - 1)
    for url in candidates(release_month):
        body = download(url)
        if body is not None:
            return url, body, year, month
    raise ValueError(f"No official ICA XLS found for the {release_month} release")


def plain(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [plain(v) for v in value]
    return value


def same_rows(stored, rows, columns, key):
    """Un mes ya cargado se acepta solo si coincide con la edición oficial, valor por valor."""
    incoming = {tuple(row[k] for k in key): row for row in rows}
    if set(stored) != set(incoming):
        return False
    values = [c for c in columns if c != "periodo" and c not in key]
    for k, record in stored.items():
        for column in values:
            a, b = record[columns.index(column)], incoming[k][column]
            if (a is None) != (b is None) or (a is not None and abs(Decimal(str(a)) - Decimal(str(b))) > TOLERANCE):
                return False
    return True


def insert_only(detail, dsn):
    import psycopg
    period = date.fromisoformat(detail["periodo"])
    with psycopg.connect(dsn, connect_timeout=12, sslmode="require") as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("SELECT current_user")
                actor = cur.fetchone()[0]
                if actor != WRITER_ROLE:
                    raise PermissionError("Must connect as the shared INSERT-only writer role")
                cur.execute("SELECT pg_advisory_xact_lock(2026,1053)")
                cur.execute("SELECT exportaciones_usd_millions, importaciones_usd_millions FROM public.datos_comex WHERE fecha=%s", (period,))
                total = cur.fetchone()
                if not total:
                    raise ValueError("The monthly total is not loaded yet (EC-021 goes first)")
                if abs(total[0] - Decimal(str(detail["totals"]["expo"]))) > TOLERANCE or abs(total[1] - Decimal(str(detail["totals"]["impo"]))) > TOLERANCE:
                    raise ValueError("Detail totals differ from the stored monthly total")
                result = {}
                for table, columns, rows, key in (
                    ("comex_socios_mes", SOCIOS_COLUMNS, detail["socios"], ("pais",)),
                    ("comex_rubros_mes", RUBROS_COLUMNS, detail["rubros"], ("flujo", "rubro", "subrubro")),
                ):
                    cur.execute(f"SELECT {','.join(columns)} FROM public.{table} WHERE periodo=%s", (period,))
                    stored = {tuple(r[columns.index(k)] for k in key): r for r in cur.fetchall()}
                    if stored:
                        if not same_rows(stored, rows, columns, key):
                            raise ValueError(f"{table}: stored month differs from the official edition; manual review")
                        result[table] = "no_change"
                        continue
                    cur.executemany(
                        f"INSERT INTO public.{table} ({','.join(columns)}) VALUES ({','.join(['%s'] * len(columns))})",
                        [tuple(row[c] if c != "periodo" else period for c in columns) for row in rows],
                    )
                    cur.execute(f"SELECT count(*) FROM public.{table} WHERE periodo=%s", (period,))
                    if cur.fetchone()[0] != len(rows):
                        raise ValueError(f"{table}: post-insert count mismatch; rollback")
                    result[table] = "inserted"
                return {"status": result, "periodo": detail["periodo"], "db_role": actor}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--release-month", help="YYYY-MM del mes de publicación")
    parser.add_argument("--xls", help="Archivo local (pruebas sin red)")
    parser.add_argument("--period", help="YYYY-MM del dato, junto con --xls")
    parser.add_argument("--commit", action="store_true")
    args = parser.parse_args()
    if args.commit and os.environ.get("EC053_COMEX_DETAIL_WRITES_ENABLED") != "true":
        raise PermissionError("EC053 COMEX detail writer disabled by kill switch")
    if args.xls:
        year, month = map(int, args.period.split("-"))
        body, url = open(args.xls, "rb").read(), "local-file"
    else:
        url, body, year, month = find_edition(args.release_month)
    detail = read_detail(body, year, month)
    sha = hashlib.sha256(body).hexdigest()
    if not args.commit:
        print(json.dumps({"status": "source_verified_dry_run", "source": url, "source_sha256": sha,
                          "socios": len(detail["socios"]), "rubros": len(detail["rubros"]),
                          "writes_to_supabase": False, "detail": plain(detail)}, ensure_ascii=False, sort_keys=True))
        return
    dsn = os.environ.get("EC021_AGRO_FOB_DB_DSN")
    if not dsn:
        raise PermissionError("Dedicated COMEX credential missing")
    print(json.dumps(insert_only(detail, dsn), sort_keys=True))


if __name__ == "__main__":
    main()
