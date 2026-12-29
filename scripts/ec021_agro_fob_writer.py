"""EC-021 Agro: exclusive PostgreSQL INSERT-only writer for MAGyP official FOB.

No service role, no broad Supabase secrets, no legacy datos_agro table.
Dates are official publication dates; shipment windows and NCM retained.
"""
from __future__ import annotations
import argparse
import datetime as dt
import json
import os
from decimal import Decimal

from scripts.ec021_agro_magyp_fob_reader import (
    fetch_latest, fetch_official, parse_official, AgroFOBError, CODES, SOURCE
)
from zoneinfo import ZoneInfo

ROLE = "ec021_agro_fob_writer"
TABLE = "public.agro_fob_oficial"


def decide(batch: list[dict], existing: list[dict], last_db_date: str | None, official_date: str) -> str:
    if len(batch) != 4 or {x["serie"] for x in batch} != set(CODES):
        raise AgroFOBError("Incomplete official four-product batch")
    if any(x["fecha"] != official_date or x["posicion"] != CODES[x["serie"]] or x["fuente"] != SOURCE for x in batch):
        raise AgroFOBError("Changed source identity or mixed official periods")
    if last_db_date and last_db_date > official_date:
        raise AgroFOBError("Official feed older than stored publication")
    if existing:
        if len(existing) != 4 or {x["serie"] for x in existing} != set(CODES):
            raise AgroFOBError("Incomplete previously inserted publication")
        for row in batch:
            old = next(x for x in existing if x["serie"] == row["serie"])
            fields = ("posicion", "embarque_desde", "embarque_hasta", "circular", "fuente")
            if any(str(old[key]) != str(row[key]) for key in fields) or Decimal(str(old["precio_usd_tn"])) != Decimal(str(row["precio_usd_tn"])):
                raise AgroFOBError("Official historical revision detected; append-only, do not overwrite")
        return "no_change"
    if last_db_date is None:
        raise AgroFOBError("Unapproved empty database bootstrap")
    lag = (dt.date.fromisoformat(official_date) - dt.date.fromisoformat(last_db_date)).days
    if not 1 <= lag <= 7:
        raise AgroFOBError("Unexpected publication gap or date order")
    return "insert"


# Primera edición cargada en agro_fob_oficial; no se carga nada anterior (EC-028).
BACKFILL_START = dt.date(2026, 11, 27)


def backfill_date(text: str, *, today: dt.date | None = None) -> dt.date:
    """Fecha explícita para completar ediciones faltantes, una por corrida y en orden."""
    try:
        day = dt.date.fromisoformat(text)
    except ValueError:
        raise AgroFOBError("Invalid backfill date, expected YYYY-MM-DD") from None
    today = today or dt.datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).date()
    if day.weekday() >= 5:
        raise AgroFOBError("Official FOB is not published on weekends")
    if day < BACKFILL_START or day > today:
        raise AgroFOBError("Backfill date outside allowed range")
    return day


def previous_date_query(date_text: str | None) -> tuple[str, tuple]:
    """Fecha guardada contra la que se controla el salto.

    La corrida diaria compara con la última. Una fecha explícita compara con la
    anterior a ese día: así se completa un hueco aunque ya haya una edición más nueva.
    """
    sql = "SELECT max(fecha)::text AS ultimo FROM " + TABLE
    if not date_text:
        return sql, ()
    return sql + " WHERE fecha < %s", (dt.date.fromisoformat(date_text),)


def fetch_report(date_text: str | None) -> dict:
    if not date_text:
        return fetch_latest()
    day = backfill_date(date_text)
    payload = fetch_official(day)
    posts = payload.get("posts") if isinstance(payload, dict) else None
    if not posts:
        raise AgroFOBError("No official FOB publication for requested date")
    return parse_official(payload, expected_date=day)


def run(*, apply: bool = False, check_db: bool = False, date_text: str | None = None) -> dict:
    if apply and os.getenv("EC021_AGRO_FOB_WRITES_ENABLED") != "true":
        raise AgroFOBError("Production writer kill switch off")
    report = fetch_report(date_text)
    if not (apply or check_db):
        return report
    dsn = os.getenv("EC021_AGRO_FOB_DB_DSN", "")
    if not dsn:
        raise AgroFOBError("Exclusive database connection missing")
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError:
        raise AgroFOBError("Pinned psycopg driver missing") from None
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10, autocommit=True) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '15s'")
                cur.execute("SET LOCAL lock_timeout = '5s'")
                if not apply:
                    cur.execute("SET LOCAL transaction_read_only = on")
                cur.execute("SELECT current_user AS rol")
                if cur.fetchone()["rol"] != ROLE:
                    raise AgroFOBError("Wrong role, require exclusive FOB writer")
                cur.execute("SELECT pg_try_advisory_xact_lock(21021, 3846) AS acquired")
                if not cur.fetchone()["acquired"]:
                    raise AgroFOBError("Concurrent Agro run rejected")
                cur.execute(*previous_date_query(date_text))
                last_db_date = cur.fetchone()["ultimo"]
                cur.execute(
                    "SELECT serie,posicion,precio_usd_tn,circular,embarque_desde::text,embarque_hasta::text,fuente "
                    "FROM " + TABLE + " WHERE fecha=%s",
                    (dt.date.fromisoformat(report["fecha"]),)
                )
                action = decide(report["series"],cur.fetchall(),last_db_date,report["fecha"])
                if apply and action == "insert":
                    cur.executemany(
                        "INSERT INTO " + TABLE +
                        " (fecha,serie,posicion,precio_usd_tn,circular,embarque_desde,embarque_hasta,fuente,lote_sha256) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        [(dt.date.fromisoformat(x["fecha"]),x["serie"],x["posicion"],
                          Decimal(str(x["precio_usd_tn"])),x["circular"],
                          dt.date.fromisoformat(x["embarque_desde"]),
                          dt.date.fromisoformat(x["embarque_hasta"]),x["fuente"],report["sha256"])
                         for x in report["series"]]
                    )
                report.update({"status": "no_change" if action == "no_change" else (
                    "inserted" if apply else "db_checked_read_only"),
                    "db_role":ROLE,"next_action":action,
                    "applied":apply and action=="insert",
                    "inserted":4 if apply and action=="insert" else 0})
    return report


CATCH_UP_DAYS = 14
NO_PUBLICATION = "No official FOB publication for requested date"


def missing_dates(stored: set[str], *, today: dt.date, days: int = CATCH_UP_DAYS) -> list[dt.date]:
    """Días hábiles sin edición guardada, del más viejo al más nuevo.

    Nunca antes de BACKFILL_START. Los feriados sin publicación se reintentan en cada
    corrida dentro de la ventana y se descartan cuando la fuente no tiene la edición.
    """
    start = max(BACKFILL_START, today - dt.timedelta(days=days))
    out, day = [], start
    while day <= today:
        if day.weekday() < 5 and day.isoformat() not in stored:
            out.append(day)
        day += dt.timedelta(days=1)
    return out


def stored_dates(dsn: str) -> set[str]:
    import psycopg
    from psycopg.rows import dict_row
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10, autocommit=True) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '15s'")
                cur.execute("SET LOCAL transaction_read_only = on")
                cur.execute("SELECT DISTINCT fecha::text AS f FROM " + TABLE + " WHERE fecha >= %s", (BACKFILL_START,))
                return {r["f"] for r in cur.fetchall()}


def run_catch_up(*, apply: bool, today: dt.date | None = None, runner=None, reader=None) -> dict:
    """Completa solo las ediciones oficiales que faltan, en orden. Sin inventar datos.

    Salta un día solo si la fuente dice que no hay edición. Cualquier otro error corta
    la corrida y se avisa: no se sigue con días posteriores.
    """
    today = today or dt.datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).date()
    dsn = os.getenv("EC021_AGRO_FOB_DB_DSN", "")
    if not dsn:
        raise AgroFOBError("Exclusive database connection missing")
    runner = runner or run
    stored = (reader or stored_dates)(dsn)
    inserted, skipped, incomplete = [], [], []
    for day in missing_dates(stored, today=today):
        try:
            res = runner(apply=apply, check_db=not apply, date_text=day.isoformat())
        except AgroFOBError as exc:
            if str(exc) == NO_PUBLICATION:
                skipped.append(day.isoformat())
                continue
            if day == today and str(exc).startswith("Official API unavailable"):
                skipped.append(day.isoformat())  # hoy todavía sin publicar: la fuente responde vacío o con error
                continue
            if str(exc).startswith("Incomplete official"):
                incomplete.append(day.isoformat())  # edición oficial a medias: se avisa y se sigue
                continue
            return {"status": "stopped", "reason": str(exc), "failed_date": day.isoformat(),
                    "inserted": inserted, "skipped_no_publication": skipped,
                    "skipped_incomplete": incomplete, "applied": bool(inserted)}
        if res.get("applied"):
            inserted.append(day.isoformat())
    return {"status": "caught_up", "inserted": inserted, "skipped_no_publication": skipped,
            "skipped_incomplete": incomplete, "applied": bool(inserted)}


def main() -> int:
    parser=argparse.ArgumentParser()
    choices=parser.add_mutually_exclusive_group(required=True)
    choices.add_argument("--source-only",action="store_true")
    choices.add_argument("--check-db",action="store_true")
    choices.add_argument("--commit",action="store_true")
    parser.add_argument("--catch-up",action="store_true",help="completa las ediciones faltantes de los últimos 14 días, en orden (EC-100)")
    parser.add_argument("--date",help="YYYY-MM-DD: edición oficial puntual (carga de huecos, en orden)")
    args=parser.parse_args()
    try:
        if args.catch_up:
            if args.source_only or args.date:
                raise AgroFOBError("--catch-up needs --commit or --check-db and no --date")
            result=run_catch_up(apply=args.commit)
            print(json.dumps(result,ensure_ascii=False,sort_keys=True))
            return 0 if result["status"]=="caught_up" else 1
        result=(fetch_report(args.date) if args.source_only else
                run(apply=args.commit,check_db=args.check_db,date_text=args.date))
    except AgroFOBError as exc:
        print(json.dumps({"status":"rejected","reason":str(exc),"applied":False}))
        return 1
    except Exception:
        # Keep connection strings, upstream request details and tokens out of logs.
        print(json.dumps({"status":"rejected","reason":"source or database execution failed","applied":False}))
        return 1
    print(json.dumps(result,ensure_ascii=False,sort_keys=True))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
