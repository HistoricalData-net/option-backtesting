"""Render the published figure from aggregate statistics using only Python."""

from html import escape

INK = "#102b47"
FAINT = "#4f6678"
BLUE = "#12649d"
ORANGE = "#bc4b22"
GRID = "#d9e3ea"


class Figure:
    def __init__(self, title, summary):
        self.nodes = [
            '<svg xmlns="http://www.w3.org/2000/svg" width="980" height="550" '
            'viewBox="0 0 980 550" role="img" aria-labelledby="t d">',
            f'<title id="t">{escape(title)}</title><desc id="d">{escape(summary)}</desc>',
            '<rect width="980" height="550" rx="16" fill="#f7fafc"/>',
            '<g font-family="Arial, Helvetica, sans-serif">',
        ]

    def text(self, x, y, value, size=17, color=INK, weight=400, align="start"):
        self.nodes.append(
            f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{align}" '
            f'font-weight="{weight}" fill="{color}">{escape(str(value))}</text>'
        )

    def line(self, x1, y1, x2, y2, color=GRID, width=1):
        self.nodes.append(
            f'<path d="M{x1} {y1} L{x2} {y2}" stroke="{color}" stroke-width="{width}"/>'
        )

    def dot(self, x, y, color):
        self.nodes.append(f'<circle cx="{x}" cy="{y}" r="7" fill="{color}"/>')

    def square(self, x, y, color):
        self.nodes.append(f'<rect x="{x-6.5}" y="{y-6.5}" width="13" height="13" fill="{color}"/>')

    def finish(self):
        return "\n".join(self.nodes + ["</g>", "</svg>", ""])


def money(n):
    return ("−" if n < 0 else "") + f"${abs(n):,.2f}"


def render(result):
    from math import ceil
    title = "How much does the entry price change the result?"
    f = Figure(title, "SPY backtest. Net profit or loss in dollars after fees, one lot at a time.")
    f.text(36, 40, "HISTORICALDATA.NET    /    SPY BACKTEST", 15, BLUE, 700)
    f.text(944, 40, result["first"] + "  –  " + result["last"], 15, FAINT, 700, "end")
    f.text(36, 84, title, 31, INK, 700)
    f.text(36, 119, "Simulated net profit or loss in USD  ·  One position per strategy  ·  Fees included", 18, FAINT)
    f.dot(43, 154, BLUE)
    f.text(60, 160, "Sell at bid, buy at ask", 17, BLUE, 700)
    f.square(313, 154, ORANGE)
    f.text(331, 160, "Midpoint", 17, ORANGE, 700)
    f.line(36, 181, 944, 181)
    f.text(36, 212, "Strategy", 16, FAINT, 700)
    f.text(810, 212, "Bid / ask", 16, BLUE, 700, "end")
    f.text(944, 212, "Midpoint", 16, ORANGE, 700, "end")
    values = [v["net_pnl_usd"] for pair in result["strategies"].values() for v in pair.values()]
    step = max(1, ceil(max(map(abs, values)) / 400) * 100)
    lower = -4 * step if min(values) < 0 else 0
    upper = 4 * step if max(values) > 0 or lower == 0 else 0

    def scale(v):
        return round(234 + 426 * (v - lower) / (upper - lower), 2)

    for i in range(5):
        value = lower + (upper - lower) * i // 4
        x = scale(value)
        f.text(x, 212, f"{value:,}".replace("-", "−"), 15, FAINT, 400, "middle")
        f.line(x, 224, x, 450, FAINT if value == 0 else GRID, 1)
    for i, (name, pair) in enumerate(result["strategies"].items()):
        y = 251 + 56 * i
        f.text(36, y + 6, name.replace("_", " ").capitalize(), 17, INK, 700)
        for model, color, offset, marker, edge in (
            ("bid_ask", BLUE, -8, f.dot, 810), ("midpoint", ORANGE, 8, f.square, 944)
        ):
            v = pair[model]["net_pnl_usd"]
            f.line(scale(0), y + offset, scale(v), y + offset, color, 3)
            marker(scale(v), y + offset, color)
            f.text(edge, y + 6, money(v), 17, color, 700, "end")
    f.line(36, 469, 944, 469)
    f.text(36, 501, "Compare entry assumptions within each row. The strategies have different capital at risk.", 17)
    f.text(36, 529, f"Source: HistoricalData.net  /  SPY stock and option chains  /  {result['sessions']} sessions", 15, FAINT)
    return f.finish()
