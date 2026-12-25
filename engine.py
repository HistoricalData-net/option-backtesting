"""One SPY position at a time. Signal on t, price the fixed legs on t+1."""

from dataclasses import dataclass
from decimal import Decimal as D

STRATEGIES = ("covered_call", "cash_secured_put", "put_credit_spread", "iron_condor")
LOT = 100
ZERO = D(0)


@dataclass(frozen=True)
class Settings:
    dte: int = 30
    delta: D = D("0.30")
    width: D = D("5")
    fee: D = D("0.65")
    cash: D = D("100000")

    def __post_init__(self):
        if not all(x.is_finite() for x in (self.delta, self.width, self.fee, self.cash)):
            raise ValueError("Use finite inputs")
        if not (5 <= self.dte <= 365 and 0 < self.delta <= D("0.5")
                and self.width > 0 and self.fee >= 0 and self.cash > 0):
            raise ValueError("Check DTE (5–365), delta (0–0.5], wing width, cash and fees")


def select(strategy, session, cfg):
    """Lock all strikes on the signal day. Signs are contract quantities."""
    if strategy not in STRATEGIES:
        raise ValueError("Unknown strategy")
    today = session.day
    expiries = {e for e, _, _ in session.chain
                if (e - today).days >= 2 and abs((e - today).days - cfg.dte) <= 4}
    if not expiries:
        return None
    expiry = min(expiries, key=lambda e: (abs((e - today).days - cfg.dte), e))
    sides = {
        "covered_call": ["call"], "cash_secured_put": ["put"],
        "put_credit_spread": ["put"], "iron_condor": ["put", "call"],
    }[strategy]
    legs = []
    for side in sides:
        sign = 1 if side == "call" else -1
        candidates = [q for q in session.chain.values() if
                      q.expiry == expiry and q.side == side and q.valid and q.bid > 0
                      and q.delta is not None and q.delta.is_finite() and 0 < sign * q.delta <= 1
                      and sign * (q.strike - session.close) > 0]
        if not candidates:
            return None
        short = min(candidates, key=lambda q: (abs(abs(q.delta) - cfg.delta), q.strike))
        legs.append((short.key, -1))
        if strategy in ("put_credit_spread", "iron_condor"):
            wing = (expiry, side, short.strike + sign * cfg.width)
            if wing not in session.chain or not session.chain[wing].valid:
                return None
            legs.append((wing, 1))
    return tuple(legs)


def value(legs, session, midpoint=False, opening=False, audit=None):
    """Signed dollars. A one-sided ask is usable only for a holding mark."""
    total = ZERO
    for key, qty in legs:
        q = session.chain.get(key)
        if q is None:
            return None
        if opening and (not q.valid or (qty < 0 and not q.bid)):
            return None
        if not opening and q.bid is None and q.ask is not None and q.ask > 0:
            # Bound the value of an unsaleable long at zero. Cover shorts at ask.
            # No missing quote is used for execution or recorded as an observed bid.
            px = ZERO if qty > 0 else q.ask
            if audit is not None:
                audit["long_floor" if qty > 0 else "short_ask"] += 1
        elif not q.valid:
            return None
        elif midpoint:
            px = (q.bid + q.ask) / 2
        elif opening:
            px = q.ask if qty > 0 else q.bid
        else:
            px = q.bid if qty > 0 else q.ask
        total += qty * px * LOT
    return total


def intrinsic(legs, spot):
    total = ZERO
    for (_, side, strike), qty in legs:
        payoff = spot - strike if side == "call" else strike - spot
        total += qty * LOT * max(payoff, ZERO)
    return total


def collateral(strategy, legs, spot, width):
    if strategy == "covered_call":
        return LOT * spot
    if strategy == "cash_secured_put":
        return LOT * legs[0][0][2]
    return LOT * width


def stats(curve, pnl, initial):
    peak, drawdown = initial, ZERO
    for equity in curve:
        peak = max(peak, equity)
        drawdown = min(drawdown, 100 * (equity / peak - 1))
    return {
        "closed_cycles": len(pnl),
        "wins": sum(x > 0 for x in pnl),
        "win_pct": round(100 * sum(x > 0 for x in pnl) / len(pnl), 4) if pnl else None,
        "net_pnl_usd": float(round(sum(pnl, ZERO), 4)),
        "return_pct": float(round(100 * (curve[-1] / initial - 1), 6)),
        "max_drawdown_pct": float(round(drawdown, 6)),
    }


class Book:
    def __init__(self, strategy, cfg, midpoint=False):
        self.strategy = strategy
        self.cfg = cfg
        self.midpoint = midpoint
        self.cash = cfg.cash
        self.shares = 0
        self.legs = self.pending = None
        self.done = False
        self.skips = {"no_setup": 0, "entry_quote": 0, "insufficient_cash": 0}
        self.pnl, self.curve = [], []
        self.cycles = []
        self.fees = self.dividends = ZERO
        self.one_sided = {"long_floor": 0, "short_ask": 0}

    def enter(self, s):
        legs, self.pending = self.pending, None
        cost = value(legs, s, self.midpoint, opening=True)
        if s.day >= legs[0][0][0] or cost is None:
            self.skips["entry_quote"] += 1
            return
        fees = self.cfg.fee * len(legs)
        required = collateral(self.strategy, legs, s.close, self.cfg.width)
        if self.cash < required + fees + max(ZERO, cost):
            self.skips["insufficient_cash"] += 1
            return
        self.before = self.cash
        self.current = {
            "signal": self.signal_day.isoformat(), "entry": s.day.isoformat(),
            "expiry": legs[0][0][0].isoformat(),
            "legs": [{"side": key[1], "strike": str(key[2]), "quantity": qty} for key, qty in legs],
            "option_credit_usd": str(-cost), "fees_usd": str(fees), "dividends_usd": "0",
            "shares": LOT if self.strategy == "covered_call" else 0,
        }
        self.shares = LOT if self.strategy == "covered_call" else 0
        self.cash -= self.shares * s.close + cost + fees
        self.fees += fees
        self.legs = legs

    def step(self, s, last):
        # Existing shares earn the ex-date distribution. New shares bought at
        # this close do not. The stock leg uses unadjusted closes throughout.
        dividend = self.shares * s.dividend
        self.cash += dividend
        self.dividends += dividend
        if dividend:
            self.current["dividends_usd"] = str(D(self.current["dividends_usd"]) + dividend)
        if self.pending:
            self.enter(s)
        mark = ZERO
        if self.legs:
            expiration = self.legs[0][0][0]
            if s.day > expiration:
                raise ValueError(f"Missing expiration session: {expiration}")
            if s.day == expiration:
                self.cash += self.shares * s.close + intrinsic(self.legs, s.close)
                self.pnl.append(self.cash - self.before)
                self.current["net_pnl_usd"] = str(self.pnl[-1])
                self.cycles.append(self.current)
                self.legs, self.shares = None, 0
            else:
                mark = value(self.legs, s, self.midpoint, audit=self.one_sided)
                if mark is None:
                    raise ValueError(f"Missing open-position mark for {self.strategy} on {s.day}")
        self.curve.append(self.cash + self.shares * s.close + mark)
        if not self.legs and not self.done and s.day < last:
            signal = select(self.strategy, s, self.cfg)
            if not signal:
                self.skips["no_setup"] += 1
            elif signal[0][0][0] > last:
                self.done = True
            else:
                self.pending = signal
                self.signal_day = s.day

    def summary(self):
        if self.legs or self.pending or self.cash - self.cfg.cash != sum(self.pnl, ZERO):
            raise ValueError("Incomplete or unreconciled backtest")
        return {**stats(self.curve, self.pnl, self.cfg.cash), "skips": self.skips,
                "one_sided_leg_marks": self.one_sided,
                "fees_usd": float(self.fees), "dividends_usd": float(self.dividends)}
