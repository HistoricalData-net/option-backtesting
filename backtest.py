"""Backtest four SPY strategies using two entry-price assumptions."""

import argparse
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from engine import Book, Settings, STRATEGIES
from market import OPTIONS_HASH, STOCK_HASH, sessions

HERE = Path(__file__).resolve().parent


def run(stream, settings):
    books = {
        scenario: {name: Book(name, settings, midpoint) for name in STRATEGIES}
        for scenario, midpoint in (("bid_ask", False), ("midpoint", True))
    }
    dates = []
    for session, last in stream:
        dates.append(session.day)
        for group in books.values():
            for book in group.values():
                book.step(session, last)
    if not dates or dates[-1] != last:
        raise ValueError("Incomplete session stream")
    result = {
        "first": dates[0].isoformat(), "last": dates[-1].isoformat(), "sessions": len(dates),
        "settings": {k: str(v) for k, v in vars(settings).items()},
        "strategies": {
            name: {scenario: group[name].summary() for scenario, group in books.items()}
            for name in STRATEGIES
        },
    }
    return result, dates, books


def report(result):
    print(result["first"], "through", result["last"], "| SPY |", result["sessions"], "sessions")
    print("Strategy             Pricing    Cycles    Win %      P&L ($)   Return %   Max DD %")
    for name, cases in result["strategies"].items():
        for label, r in cases.items():
            wins = "n/a" if r["win_pct"] is None else f"{r['win_pct']:.1f}"
            print(f"{name:<21}{label:<11}{r['closed_cycles']:>5}{wins:>9}"
                  f"{r['net_pnl_usd']:>13,.2f}{r['return_pct']:>11.3f}{r['max_drawdown_pct']:>11.3f}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stocks", type=Path, help="Stock sample ZIP or local SPY_day.csv")
    cli.add_argument("options", type=Path, help="Options sample ZIP or local day_by_date folder")
    cli.add_argument("--start", type=date.fromisoformat)
    cli.add_argument("--end", type=date.fromisoformat)
    cli.add_argument("--dte", type=int, default=30)
    cli.add_argument("--delta", type=Decimal, default=Decimal("0.30"))
    cli.add_argument("--width", type=Decimal, default=Decimal(5))
    cli.add_argument("--fee", type=Decimal, default=Decimal("0.65"))
    cli.add_argument("--cash", type=Decimal, default=Decimal(100000))
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="Compare sample results and chart to v1")
    mode.add_argument("--output", type=Path, help="New directory for a summary, chart and daily equity")
    args = cli.parse_args()
    cfg = Settings(args.dte, args.delta, args.width, args.fee, args.cash)
    if args.verify and (args.options.is_dir() or cfg != Settings() or args.start or args.end):
        cli.error("--verify requires the two original ZIPs and default parameters")
    result, days, books = run(sessions(args.stocks, args.options, args.start, args.end), cfg)
    if not args.options.is_dir():
        result["sample_sha256"] = {"stocks": STOCK_HASH, "options": OPTIONS_HASH}
    report(result)
    if args.verify or args.output:
        from chart import render
        files = {"results.json": json.dumps(result, indent=2) + "\n", "figure.svg": render(result)}
        if args.verify:
            for name, content in files.items():
                if content != (HERE / name).read_text(encoding="utf-8"):
                    raise SystemExit(f"Mismatch in {name}")
            print("Verified results.json and figure.svg")
        else:
            import csv
            args.output.mkdir(parents=True, exist_ok=False)
            cycles = {s: {name: book.cycles for name, book in group.items()}
                      for s, group in books.items()}
            files["cycles.json"] = json.dumps(cycles, indent=2) + "\n"
            for name, content in files.items():
                (args.output / name).write_bytes(content.encode("utf-8"))
            with (args.output / "equity.csv").open("w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["date"] + [s + "_" + n for s, group in books.items() for n in group])
                for i, day in enumerate(days):
                    writer.writerow([day] + [b.curve[i] for group in books.values() for b in group.values()])


if __name__ == "__main__":
    main()
