"""EC-021: auditable seven-quote reader and constrained PostgreSQL writer.

Not scheduled for writes until third-party provenance and economic methodology
are approved. Never update or delete existing historical rows.
"""
import argparse
import json
import os
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import requests

SOURCE = "https://dolarapi.com/v1/dolares"
TICKERS = {
    "oficial": "dolar-oficial", "blue": "dolar-blue",
    "bolsa": "dolar-mep", "contadoconliqui": "dolar-ccl",
    "cripto": "dolar-cripto", "mayorista": "dolar-mayorista",
    "tarjeta": "dolar-tarjeta",
}
AR = ZoneInfo("America/Argentina/Buenos_Aires")

# EC-084: mismas reglas que lib/dolar-model.mjs del sitio. Si cambia una, cambia la otra.
# Dólares de mercado: con pocas órdenes las puntas se abren y el precio deja de servir.
MARKET = {"dolar-mep", "dolar-ccl", "dolar-cripto", "dolar-blue"}
MAX_SPREAD_MARKET = Decimal("0.08")  # lo normal en 2026: hasta 3,6%
# Oficial, tarjeta y mayorista: en diciembre de 2023 la diferencia real llegó a 30%.
MAX_SPREAD_OFFICIAL = Decimal("0.35")
JUMP = Decimal("0.10")
JUMP_WINDOW = timedelta(hours=24)
CLOSE_WINDOW = timedelta(days=5)


def parse_amount(raw, *, optional=False):
    if raw is None and optional:
        return None
    if raw is None or isinstance(raw, bool):
        raise ValueError("Missing or invalid quote amount")
    try:
        value = Decimal(str(raw))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Non-numeric quote") from exc
    if not value.is_finite() or not Decimal("1") <= value <= Decimal("100000"):
        raise ValueError("Quote is non-finite or out of range")
    return value


def validate(payload, now=None):
    """Preserve each quote's own timestamp; markets can close on different dates."""
    now = now or datetime.now(timezone.utc)
    if not isinstance(payload, list) or not 7 <= len(payload) <= 15:
        raise ValueError("Unexpected DolarAPI quote count")
    quotes = {}
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("Malformed quote record")
        ticker = TICKERS.get(item.get("casa"))
        if ticker is None:
            continue
        if ticker in quotes:
            raise ValueError("Duplicate canonical quote")
        raw_time = item.get("fechaActualizacion")
        if not isinstance(raw_time, str):
            raise ValueError("Missing source timestamp")
        try:
            changed = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("Invalid source timestamp") from exc
        if changed.tzinfo is None:
            raise ValueError("Timezone missing in quote timestamp")
        changed = changed.astimezone(timezone.utc)
        age_seconds = (now - changed).total_seconds()
        if age_seconds < -900 or age_seconds > 6 * 86400:
            raise ValueError("Source price too old or in the future")
        buy = parse_amount(item.get("compra"), optional=True)
        sell = parse_amount(item.get("venta"))
        if buy is not None and buy > sell:
            raise ValueError("Buy price exceeds sell price")
        quotes[ticker] = {
            "buy": buy, "sell": sell, "updated": changed,
            "day": changed.astimezone(AR).date(),
        }
    if set(quotes) != set(TICKERS.values()):
        raise ValueError("Incomplete canonical seven-quote response")
    return quotes


def collect():
    response = requests.get(
        SOURCE, timeout=20,
        headers={"User-Agent": "EconomiaCriolla-EC021/1"},
    )
    response.raise_for_status()
    if len(response.content) > 300000:
        raise ValueError("Source payload exceeds size limit")
    return validate(response.json())


def is_wide(ticker, buy, sell):
    if not buy or not sell:
        return False
    limit = MAX_SPREAD_MARKET if ticker in MARKET else MAX_SPREAD_OFFICIAL
    return Decimal(sell) / Decimal(buy) - 1 > limit


def split_suspicious(quotes, board, history):
    """EC-084: set aside a quote that looks like a source error, never the others.

    A quote is suspicious if its buy/sell gap is abnormal, or if a market dollar
    jumps 10% or more within a day. It is accepted anyway when another dollar with
    a normal gap moved the same way by at least a third: that is a real move.
    An isolated jump with a normal gap is only held for 24 hours.
    """
    if set(board) != set(quotes):
        raise ValueError("Board lacks required canonical tickers")

    def saved(ticker):
        buy, sell, updated = board[ticker]
        if not sell or updated is None or is_wide(ticker, buy, sell):
            return None
        return Decimal(sell), updated.astimezone(timezone.utc)

    def moves(ticker):
        quote = quotes[ticker]
        day = quote["day"]
        closes = [(d, row[1]) for (t, d), row in history.items()
                  if t == ticker and day - CLOSE_WINDOW <= d < day and row[1]]
        references = [Decimal(max(closes)[1])] if closes else []
        if saved(ticker):
            references.append(saved(ticker)[0])
        return [quote["sell"] / value - 1 for value in references]

    def confirmed(ticker):
        return any(
            abs(own) >= JUMP and other / own >= Decimal(1) / 3
            for own in moves(ticker)
            for peer, quote in quotes.items()
            if peer != ticker and not is_wide(peer, quote["buy"], quote["sell"])
            for other in moves(peer)
        )

    held = {}
    for ticker, quote in quotes.items():
        reason = None
        reference = saved(ticker)
        if is_wide(ticker, quote["buy"], quote["sell"]):
            reason = "spread"
        elif (ticker in MARKET and reference
              and quote["updated"] - reference[1] <= JUMP_WINDOW
              and abs(quote["sell"] / reference[0] - 1) >= JUMP):
            reason = "isolated_jump"
        if reason and not confirmed(ticker):
            held[ticker] = reason
    return {t: q for t, q in quotes.items() if t not in held}, held


def plan(quotes, board, history, today):
    """Preserve dashboard and daily last observed values with immutable ledger.

    History is keyed by (ticker, quote day). Today's prices may be revised
    only after a new source timestamp; yesterday and earlier are immutable.
    """
    if set(board) != set(quotes):
        raise ValueError("Board lacks required canonical tickers")
    desired_board = {}
    new_history = {}
    update_history = {}
    seed_history = {}
    changes = []
    for ticker, quote in quotes.items():
        previous = board[ticker][2]
        is_new = previous is None or quote["updated"] > previous.astimezone(timezone.utc)
        if is_new:
            desired_board[ticker] = quote
        key = (ticker, quote["day"])
        recorded = history.get(key)
        if recorded is None:
            if quote["day"] == today:
                new_history[ticker] = quote
        elif recorded != (quote["buy"], quote["sell"]):
            changes.append(ticker)
            if quote["day"] == today and is_new:
                update_history[ticker] = quote
                seed_history[ticker] = {
                    "buy": recorded[0], "sell": recorded[1],
                    "updated": previous or datetime.now(timezone.utc),
                    "day": today,
                }
    return desired_board, new_history, update_history, seed_history, sorted(changes)


def run(*, check_db=False, apply=False):
    quotes = collect()
    today = datetime.now(AR).date()
    result = {
        "source": SOURCE, "quotes": len(quotes), "applied": False,
        "source_dates": {k: str(v["day"]) for k, v in sorted(quotes.items())},
        "mode": "source_checked",
    }
    if not apply and not check_db:
        return result
    dsn = os.getenv("EC021_DOLLAR_DB_DSN")
    if not dsn:
        raise RuntimeError("Dedicated PostgreSQL DSN missing")
    import psycopg
    with psycopg.connect(dsn, connect_timeout=15) as conn:
        with conn.cursor() as cur:
            if not apply:
                cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("SELECT current_user")
            role = cur.fetchone()[0]
            if role != "ec021_dollar_writer":
                raise RuntimeError("Connection does not use the dedicated role")
            cur.execute(
                "SELECT id,buy_value,sell_value,last_updated "
                "FROM public.economic_indicators WHERE id=ANY(%s)",
                (list(quotes),),
            )
            board = {row[0]: row[1:] for row in cur.fetchall()}
            days = sorted({row["day"] for row in quotes.values()})
            cur.execute(
                "SELECT ticker,fecha,precio_compra,precio_venta "
                "FROM public.historial_cotizaciones "
                "WHERE ticker=ANY(%s) AND fecha BETWEEN %s AND %s",
                (list(quotes), days[0] - CLOSE_WINDOW, days[-1]),
            )
            history = {(r[0], r[1]): (r[2], r[3]) for r in cur.fetchall()}
            trusted, held = split_suspicious(quotes, board, history)
            updates, inserts, revisions, seeds, conflicts = plan(
                trusted, {t: board[t] for t in trusted}, history, today
            )
            result.update({
                "held_suspicious": {
                    t: {"reason": reason, "buy": quotes[t]["buy"],
                        "sell": quotes[t]["sell"], "updated": quotes[t]["updated"]}
                    for t, reason in sorted(held.items())
                },
                "db_role": role,
                "dashboard_updates_planned": len(updates),
                "history_inserts_planned": len(inserts),
                "today_history_revisions_planned": len(revisions),
                "historical_observations_differ": conflicts,
                "intraday_events_planned": sum(
                    quotes[t]["day"] == today for t in updates
                ) + len(seeds),
            })
            if not apply:
                conn.rollback()
                result["mode"] = "authenticated_read_only"
                return result
            if os.getenv("EC021_DOLLAR_WRITES_ENABLED") != "true":
                raise RuntimeError("Write kill switch disabled")
            if any(q["updated"] > datetime.now(timezone.utc) for q in updates.values()):
                raise RuntimeError("Future source timestamp")
            # Changes to the same day's daily bar are always captured in the
            # private append-only event ledger; older days are never updated.
            for ticker, quote in seeds.items():
                cur.execute(
                    "INSERT INTO ec021_audit.dollar_intraday_observations "
                    "(ticker,quote_day,source_updated,buy_value,sell_value,origin) "
                    "VALUES (%s,%s,%s,%s,%s,'legacy_seed') "
                    "ON CONFLICT(ticker,source_updated,origin) DO NOTHING",
                    (ticker, quote["day"], quote["updated"],
                     quote["buy"], quote["sell"]),
                )
            for ticker, quote in updates.items():
                if quote["day"] == today:
                    cur.execute(
                        "INSERT INTO ec021_audit.dollar_intraday_observations "
                        "(ticker,quote_day,source_updated,buy_value,sell_value,origin) "
                        "VALUES (%s,%s,%s,%s,%s,'dolarapi')",
                        (ticker, quote["day"], quote["updated"],
                         quote["buy"], quote["sell"]),
                    )
                cur.execute(
                    "UPDATE public.economic_indicators SET "
                    "buy_value=%s,sell_value=%s,last_updated=%s WHERE id=%s "
                    "AND (last_updated IS NULL OR last_updated<%s)",
                    (quote["buy"], quote["sell"], quote["updated"], ticker,
                     quote["updated"]),
                )
                if cur.rowcount != 1:
                    raise RuntimeError("Concurrent dashboard change; rollback")
            for ticker, quote in inserts.items():
                cur.execute(
                    "INSERT INTO public.historial_cotizaciones "
                    "(fecha,ticker,precio_compra,precio_venta) "
                    "VALUES (%s,%s,%s,%s)",
                    (quote["day"], ticker, quote["buy"], quote["sell"]),
                )
            for ticker, quote in revisions.items():
                cur.execute(
                    "UPDATE public.historial_cotizaciones "
                    "SET precio_compra=%s,precio_venta=%s "
                    "WHERE fecha=%s AND ticker=%s",
                    (quote["buy"], quote["sell"], today, ticker),
                )
                if cur.rowcount != 1:
                    raise RuntimeError("Concurrent historical change; rollback")
            conn.commit()
            result["applied"] = bool(updates or inserts or revisions)
            result["mode"] = "atomic_versioned_daily" if result["applied"] else "no_change"
            return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-db", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(check_db=args.check_db, apply=args.apply),
                     default=str, sort_keys=True))
