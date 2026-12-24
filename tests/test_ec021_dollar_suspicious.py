"""EC-084: un precio roto de la fuente no se guarda; una devaluación real, sí."""
import unittest
from datetime import datetime, timezone, timedelta, date
from decimal import Decimal

from scripts.ec021_dollar_safe_writer import plan, split_suspicious

TODAY = date(2026, 12, 24)
SAVED_AT = datetime(2026, 12, 24, 16, 5, tzinfo=timezone.utc)
AT = datetime(2026, 12, 24, 19, 5, tzinfo=timezone.utc)
# Valores reales del 24/12/2026.
BASE = {
    "dolar-oficial": ("1605", "1655"), "dolar-blue": ("1685", "1705"),
    "dolar-mep": ("1658.3", "1664"), "dolar-ccl": ("1748.8", "1751.3"),
    "dolar-cripto": ("1744.32", "1749.86"), "dolar-mayorista": ("1620", "1629"),
    "dolar-tarjeta": ("2086.5", "2151.5"),
}


def pair(values, factor=1):
    return tuple(Decimal(v) * Decimal(str(factor)) for v in values)


def case(at=AT, factor=None, **override):
    """`factor` mueve cada dólar; `override` pone puntas exactas."""
    factor = factor or {}
    quotes = {}
    for ticker, values in BASE.items():
        short = ticker.removeprefix("dolar-")
        buy, sell = pair(override.get(short, values), factor.get(short, 1))
        quotes[ticker] = {"buy": buy, "sell": sell, "updated": at, "day": TODAY}
    board = {t: (*pair(v), SAVED_AT) for t, v in BASE.items()}
    history = {(t, date(2026, 12, 23)): pair(v) for t, v in BASE.items()}
    history.update({(t, TODAY): pair(v) for t, v in BASE.items()})
    return quotes, board, history


class TestSuspicious(unittest.TestCase):
    def test_normal_day_holds_nothing(self):
        self.assertEqual(split_suspicious(*case())[1], {})

    def test_mep_of_december_24_is_held_and_the_rest_is_saved(self):
        quotes, board, history = case(mep=("1597", "1928.8"), blue=("1690", "1710"))
        trusted, held = split_suspicious(quotes, board, history)
        self.assertEqual(held, {"dolar-mep": "spread"})
        updates, new, revisions, seeds, _ = plan(
            trusted, {t: board[t] for t in trusted}, history, TODAY)
        for step in (updates, new, revisions, seeds):
            self.assertNotIn("dolar-mep", step)
        self.assertEqual(len(updates), 6)
        self.assertIn("dolar-blue", revisions)

    def test_two_broken_quotes_do_not_confirm_each_other(self):
        held = split_suspicious(*case(mep=("1597", "1928.8"), ccl=("1650", "2030")))[1]
        self.assertEqual(set(held), {"dolar-mep", "dolar-ccl"})

    def test_buy_side_alone_broken(self):
        self.assertIn("dolar-mep", split_suspicious(*case(mep=("900", "1664")))[1])

    def test_isolated_jump_with_normal_spread(self):
        self.assertEqual(split_suspicious(*case(factor={"mep": 1.16}))[1],
                         {"dolar-mep": "isolated_jump"})

    def test_isolated_jump_is_accepted_after_a_day(self):
        quotes = case(at=SAVED_AT + timedelta(hours=25), factor={"mep": 1.16})
        self.assertEqual(split_suspicious(*quotes)[1], {})

    def test_general_devaluation_is_saved_even_with_wide_spreads(self):
        up = {short: 1.25 for short in ("oficial", "blue", "ccl", "cripto", "mayorista", "tarjeta")}
        quotes = case(factor=up, mep=("1900", "2100"))
        self.assertEqual(split_suspicious(*quotes)[1], {})

    def test_late_quote_after_the_others_were_saved(self):
        quotes, board, history = case(factor={s: 1.2 for s in ("mep", "blue", "ccl")})
        for ticker in ("dolar-blue", "dolar-ccl"):
            board[ticker] = (quotes[ticker]["buy"], quotes[ticker]["sell"], AT)
        self.assertEqual(split_suspicious(quotes, board, history)[1], {})

    def test_official_devaluation_alone(self):
        # 17/12/2015: el oficial subió 42% y el blue bajó. 12/12/2023: 30% entre puntas.
        held = split_suspicious(*case(oficial=("1810", "2350"), factor={"tarjeta": 1.42}))[1]
        self.assertEqual(held, {})

    def test_recovers_if_the_board_already_has_a_broken_price(self):
        quotes, board, history = case()
        board["dolar-mep"] = (Decimal("1597"), Decimal("1928.8"), SAVED_AT)
        self.assertEqual(split_suspicious(quotes, board, history)[1], {})

    def test_replay_after_saving_changes_nothing(self):
        up = {short: 1.25 for short in ("oficial", "blue", "ccl", "cripto", "mayorista", "tarjeta")}
        quotes, board, history = case(factor=up, mep=("1900", "2100"))
        board = {t: (q["buy"], q["sell"], q["updated"]) for t, q in quotes.items()}
        history.update({(t, TODAY): (q["buy"], q["sell"]) for t, q in quotes.items()})
        trusted, _ = split_suspicious(quotes, board, history)
        updates, new, revisions, _, _ = plan(
            trusted, {t: board[t] for t in trusted}, history, TODAY)
        self.assertEqual((updates, new, revisions), ({}, {}, {}))

    def test_missing_board_ticker_still_fails(self):
        quotes, board, history = case()
        board.pop("dolar-blue")
        with self.assertRaises(ValueError):
            split_suspicious(quotes, board, history)


if __name__ == "__main__":
    unittest.main()
