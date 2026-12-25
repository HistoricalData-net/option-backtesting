"""Synthetic unit and integration checks. No download required."""

import io
import json
import unittest
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path
from xml.etree import ElementTree

import chart
from engine import Book, Settings, STRATEGIES, intrinsic, select, stats, value
from market import Quote, Session, option_chain

FIRST = date(2022, 1, 3)
EXP = FIRST + timedelta(days=30)


def quote(side, strike, delta, bid, ask):
    def number(x):
        return D(str(x)) if x is not None else None
    return Quote(EXP, side, number(strike), number(delta), number(bid), number(ask))


def day(n, spot=100, div=0, quotes=None):
    if quotes is None:
        quotes = [quote("call", 105, .30, 2, 2.1), quote("put", 95, -.30, 1.5, 1.6),
                  quote("call", 110, .15, .8, .9), quote("put", 90, -.15, .5, .55)]
    return Session(FIRST + timedelta(days=n), D(str(spot)), D(str(div)), {q.key: q for q in quotes})


class EngineTests(unittest.TestCase):
    def test_signs_and_wing_width(self):
        for name, qty in zip(STRATEGIES, [[-1], [-1], [-1, 1], [-1, 1, -1, 1]]):
            self.assertEqual([q for k, q in select(name, day(0), Settings())], qty)
        self.assertIsNone(select("put_credit_spread", day(0), Settings(width=D("2.5"))))

    def test_short_selected_by_absolute_delta(self):
        legs = select("cash_secured_put", day(0), Settings(delta=D(".15")))
        self.assertEqual(legs[0][0][-1], 90)

    def test_both_prices_and_marks(self):
        s = day(0)
        legs = select("put_credit_spread", s, Settings())
        self.assertEqual(value(legs, s, opening=True), -95)
        self.assertEqual(value(legs, s), -110)
        self.assertEqual(value(legs, s, midpoint=True), D("-102.5"))

    def test_hold_signal_and_use_next_session_price(self):
        book = Book("covered_call", Settings())
        book.step(day(0), EXP)
        self.assertFalse(book.legs)
        book.step(day(1, div=2, quotes=[quote("call", 105, .10, 3, 4),
                                        quote("call", 110, .30, 1, 2)]), EXP)
        self.assertEqual(book.legs[0][0][-1], 105)
        self.assertEqual(book.dividends, 0)
        book.step(day(30, spot=112, div=1, quotes=[]), EXP)
        # Stock gain capped at 5, plus 3 premium and 1 dividend per share.
        self.assertEqual(book.pnl, [D("899.35")])
        self.assertEqual(book.summary()["wins"], 1)

    def test_condor_payoff_both_tails(self):
        legs = select("iron_condor", day(0), Settings())
        self.assertEqual([intrinsic(legs, D(p)) for p in (80, 92, 100, 106, 120)],
                         [-500, -300, 0, -100, -500])

    def test_ask_only_mark_cannot_open(self):
        legs = select("put_credit_spread", day(0), Settings())
        today = day(1, quotes=[quote("put", 95, 0, None, .02), quote("put", 90, 0, None, .01)])
        self.assertIsNone(value(legs, today, opening=True))
        self.assertEqual(value(legs, today, midpoint=True), -2)
        self.assertIsNone(value(legs, day(1, quotes=[])))

    def test_missing_next_session_leg_skips_entire_position(self):
        book = Book("iron_condor", Settings())
        book.step(day(0), EXP)
        book.step(day(1, quotes=[]), EXP)
        self.assertEqual(book.skips["entry_quote"], 1)
        self.assertFalse(book.legs)
        self.assertEqual(book.cash, 100000)

    def test_collateral_and_end_of_window(self):
        book = Book("cash_secured_put", Settings(cash=D(100)))
        book.step(day(0), EXP)
        book.step(day(1), EXP)
        self.assertEqual(book.skips["insufficient_cash"], 1)
        limited = Book("covered_call", Settings())
        limited.step(day(0), EXP - timedelta(days=1))
        self.assertIsNone(limited.pending)

    def test_no_silent_gaps(self):
        book = Book("cash_secured_put", Settings())
        book.step(day(0), EXP)
        book.step(day(1), EXP)
        with self.assertRaisesRegex(ValueError, "Missing open-position"):
            book.step(day(2, quotes=[]), EXP)
        with self.assertRaisesRegex(ValueError, "Missing expiration"):
            book.step(day(31), EXP + timedelta(days=1))

    def test_drawdown_uses_running_peak(self):
        summary = stats([D(120), D(90), D(110)], [D(10)], D(100))
        self.assertEqual(summary["max_drawdown_pct"], -25)
        self.assertEqual(summary["return_pct"], 10)
        self.assertIsNone(stats([D(100)], [], D(100))["win_pct"])

    def test_reject_mismatched_identifier(self):
        raw = ("underlying,contract,quote_date,expiration,type,strike,style,settlement_time,delta,bid,ask\n"
               "SPY,SPY220202C00105000,2022-01-03,2022-02-02,call,106,A,PM,.30,1,2\n")
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            option_chain(io.StringIO(raw), FIRST)

    def test_reference_chart_and_ledger_totals(self):
        base = Path(__file__).resolve().parent
        result = json.loads((base / "results.json").read_bytes())
        for name, pair in result["strategies"].items():
            a, b = pair["bid_ask"], pair["midpoint"]
            self.assertEqual(a["closed_cycles"], b["closed_cycles"])
            self.assertLessEqual(a["net_pnl_usd"], b["net_pnl_usd"])
            self.assertAlmostEqual(a["return_pct"], a["net_pnl_usd"] / 1000, places=6)
        svg = chart.render(result)
        ElementTree.fromstring(svg)
        self.assertEqual(svg, (base / "figure.svg").read_text(encoding="utf-8"))
