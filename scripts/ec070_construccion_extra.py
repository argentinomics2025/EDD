"""EC-070 Construcción: empleo registrado privado y permisos de edificación (Excel del ISAC, INDEC).

Complementa a EC-021 ISAC. Por defecto NO toca la base: imprime lo que cargaría.
Escribe solo con --commit, el interruptor EC070_CONSTRUCCION_EXTRA_WRITES_ENABLED=true y la
credencial exclusiva del rol compartido ec021_agro_fob_writer (solo SELECT e INSERT).
Solo agrega meses que faltan; un mes ya cargado no se modifica (el INDEC revisa los permisos
y no se reescribe la historia).
"""
import argparse
import json
import os
from datetime import date
from decimal import Decimal

from scripts.ec021_isac_indec_xls import MESES, fetch_xls

WRITER_ROLE = "ec021_agro_fob_writer"
SINCE = date(2025, 1, 1)
TABLES = {
    "construccion_empleo": ("fecha", "puestos", "var_interanual"),
    "construccion_permisos": ("fecha", "m2", "var_interanual", "permisos"),
}


def number(value, signed=False):
    if isinstance(value, bool) or not isinstance(value, float):
        return None
    d = Decimal(repr(value))
    if not d.is_finite() or (d < 0 and not signed):
        raise ValueError("Negative or non-finite value")
    return d


def monthly(sheet):
    year, out = None, {}
    for r in range(sheet.nrows):
        a, b = sheet.cell_value(r, 0), str(sheet.cell_value(r, 1)).strip()
        if isinstance(a, float):
            year = int(a)
        elif str(a).strip()[:4].isdigit():
            year = int(str(a).strip()[:4])
        if year and b in MESES:
            out[date(year, MESES.index(b) + 1, 1)] = sheet.row_values(r)
    return out


def read_extra(content):
    import xlrd
    wb = xlrd.open_workbook(file_contents=content)
    s5, s6 = wb.sheet_by_name("Cuadro 5"), wb.sheet_by_name("Cuadro 6.1")
    if "puestos" not in str(s5.cell_value(0, 0)).lower() or "permisos" not in str(s6.cell_value(0, 0)).lower():
        raise ValueError("Unexpected INDEC employment/permits layout")
    emp = [{"fecha": d.isoformat(), "puestos": number(r[2]), "var_interanual": number(r[3], True)}
           for d, r in sorted(monthly(s5).items()) if d >= SINCE and number(r[2])]
    per = [{"fecha": d.isoformat(), "m2": number(r[2]), "var_interanual": number(r[3], True), "permisos": number(r[5])}
           for d, r in sorted(monthly(s6).items()) if d >= SINCE and number(r[2])]
    if len(emp) < 6 or len(per) < 6:
        raise ValueError("Implausibly short employment or permits history")
    return {"construccion_empleo": emp, "construccion_permisos": per}


def insert_missing(data, dsn):
    import psycopg
    out = {}
    with psycopg.connect(dsn, connect_timeout=12, sslmode="require") as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("SELECT current_user")
                if cur.fetchone()[0] != WRITER_ROLE:
                    raise PermissionError("Expected the dedicated shared writer role")
                cur.execute("SELECT pg_advisory_xact_lock(2026,70)")
                for table, rows in data.items():
                    cols = TABLES[table]
                    cur.execute(f"SELECT fecha FROM public.{table}")
                    have = {r[0].isoformat() for r in cur.fetchall()}
                    new = [r for r in rows if r["fecha"] not in have]
                    for r in new:
                        cur.execute(f"INSERT INTO public.{table} ({','.join(cols)}) VALUES ({','.join(['%s'] * len(cols))})",
                                    tuple(r[c] for c in cols))
                    out[table] = {"inserted": len(new), "already_there": len(rows) - len(new)}
    return {"status": "inserted_missing_months", "applied": True, "tables": out}


def plain(o):
    return json.loads(json.dumps(o, default=str))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--year", type=int, default=date.today().year)
    p.add_argument("--xls", help="Archivo local (pruebas sin red)")
    p.add_argument("--commit", action="store_true")
    args = p.parse_args()
    if args.commit and os.environ.get("EC070_CONSTRUCCION_EXTRA_WRITES_ENABLED") != "true":
        raise PermissionError("EC070 construction extra writer disabled by kill switch")
    if args.xls:
        content = open(args.xls, "rb").read()
    else:
        import requests
        content, _ = fetch_xls(args.year, http=requests)
    data = read_extra(content)
    if not args.commit:
        print(json.dumps({"status": "source_verified_dry_run", "writes_to_supabase": False,
                          "empleo_last": data["construccion_empleo"][-1],
                          "permisos_last": data["construccion_permisos"][-1],
                          "rows": {k: len(v) for k, v in data.items()}}, default=str, sort_keys=True))
        return
    dsn = os.environ.get("EC021_AGRO_FOB_DB_DSN")
    if not dsn:
        raise PermissionError("Dedicated credential missing")
    print(json.dumps(insert_missing(plain(data), dsn), sort_keys=True))


if __name__ == "__main__":
    main()
