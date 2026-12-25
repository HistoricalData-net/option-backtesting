"""Read SPY stock bars and standard PM-settled contracts. Python 3.10+."""

import csv
import hashlib
import io
import re
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from zipfile import ZipFile

STOCK_HASH = "b4510d3ebdd93de0b082890ecdd24f438e21b952979762ee9f96ee6c62e8736f"
OPTIONS_HASH = "8b502cce5d47ab28168547d1b0a750a075204bda7d233bb2c4ddfff58c3f9ac5"
STOCK_FILE = "day_by_symbol/SPY_day.csv"
STANDARD = re.compile(r"SPY([0-9]{6})([CP])([0-9]{8})")


@dataclass(frozen=True)
class Quote:
    expiry: date
    side: str
    strike: D
    delta: D | None
    bid: D | None
    ask: D | None

    @property
    def key(self):
        return self.expiry, self.side, self.strike

    @property
    def valid(self):
        return (self.bid is not None and self.ask is not None and
                self.bid.is_finite() and self.ask.is_finite() and 0 <= self.bid <= self.ask
                and self.ask > 0)


@dataclass(frozen=True)
class Session:
    day: date
    close: D
    dividend: D
    chain: dict


def file_hash(path):
    sha = hashlib.sha256()
    with Path(path).open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def option_chain(stream, day):
    reader = csv.reader(stream)
    fields = next(reader)
    indices = [fields.index(k) for k in (
        "underlying", "contract", "quote_date", "expiration", "type", "strike",
        "style", "settlement_time", "delta", "bid", "ask"
    )]
    ticker, contract, quoted, expiry, kind, strike, style, settlement, delta, bid, ask = indices
    result = {}
    stamp = day.isoformat()
    for row in reader:
        if row[ticker] != "SPY":
            continue
        match = STANDARD.fullmatch(row[contract])
        if not match or row[style] != "A" or row[settlement] != "PM":
            continue
        exp = date.fromisoformat(row[expiry])
        price = D(row[strike])
        side = {"C": "call", "P": "put"}[match[2]]
        if (row[quoted] != stamp or exp < day or row[kind] != side or
                row[expiry].replace("-", "")[2:] != match[1] or price * 1000 != int(match[3])):
            raise ValueError(f"Inconsistent SPY contract on {stamp}")
        q = Quote(exp, side, price, *(D(row[i]) if row[i] else None for i in (delta, bid, ask)))
        if q.key in result:
            raise ValueError(f"Duplicate SPY contract on {stamp}")
        result[q.key] = q
    if not result:
        raise ValueError(f"No standard SPY contracts on {stamp}")
    return result


def sessions(stocks, options, start=None, end=None):
    """Use the two pinned ZIPs, or a daily stock CSV and an options directory."""
    stocks, options = Path(stocks), Path(options)
    with ExitStack() as stack:
        if options.is_dir():
            bars = stack.enter_context(stocks.open(encoding="utf-8-sig", newline=""))

            def open_day(name):
                return (options / name).open(encoding="utf-8-sig", newline="")
        else:
            if file_hash(stocks) != STOCK_HASH or file_hash(options) != OPTIONS_HASH:
                raise ValueError("Unexpected archive version. Check sample SHA-256 values.")
            s = stack.enter_context(ZipFile(stocks))
            o = stack.enter_context(ZipFile(options))
            bars = stack.enter_context(io.TextIOWrapper(s.open(STOCK_FILE), encoding="utf-8-sig"))

            def open_day(name):
                return io.TextIOWrapper(o.open("day_by_date/" + name), encoding="utf-8-sig")

        calendar = []
        previous = None
        for row in csv.DictReader(bars):
            day = date.fromisoformat(row["date"])
            if (start and day < start) or (end and day > end):
                continue
            if previous and day <= previous:
                raise ValueError("SPY daily dates must be strictly increasing")
            previous = day
            if row["split"] or row.get("symbol", "SPY") != "SPY":
                raise ValueError("Expected one split-free SPY series")
            close, dividend = D(row["close"]), D(row["dividend"] or "0")
            if not close.is_finite() or close <= 0 or not dividend.is_finite() or dividend < 0:
                raise ValueError(f"Invalid SPY bar on {day}")
            calendar.append((day, close, dividend))
        if len(calendar) < 2:
            raise ValueError("Need at least two SPY sessions")
        for day, close, dividend in calendar:
            with open_day(f"{day}_options.csv") as stream:
                yield Session(day, close, dividend, option_chain(stream, day)), calendar[-1][0]
