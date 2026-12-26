# SPY options backtesting in Python

How much does a midpoint fill change a historical options backtest? For the same five iron condors in this sample, the simulated loss was **$170.00 at bid/ask** and **$139.50 at midpoint**. The $30.50 difference came entirely from entry prices. Both runs charged the same commissions and used the same expiration payoffs.

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/HistoricalData-net/option-backtesting/blob/v1.1.0/spy-covered-call.ipynb) [Backtest a SPY covered call in Python](spy-covered-call.ipynb). Choose **Runtime → Run all**. The notebook reads the free samples directly. No local installation or data API key is required.

[Cite this release](CITATION.md) · [BibTeX](citation.bib) · [Version 1.1.0](https://github.com/HistoricalData-net/option-backtesting/releases/tag/v1.1.0) · [DOI 10.5281/zenodo.25645693](https://doi.org/10.5281/zenodo.25645693)

Run four strategies with Python 3.10+ and two free CSV archives. The command-line engine uses the standard library. It has no broker connection, order submission or API key requirement.

[Walk through the results](walkthrough.ipynb) · [Inspect the JSON](results.json) · [Read the engine](engine.py) · [Review the assumptions](#simulation-rules)

![Simulated net profit or loss for four SPY strategies, comparing next-session bid and ask fills with midpoint fills.](figure.svg)

## Reproduce the sample

Download this repository and the [free stock ZIP](https://historicaldata.net/file/stocks_sample_2022H2.zip) (10 MB) and [free options ZIP](https://historicaldata.net/file/us_options_sample_2022H2.zip) (250 MB). Keep the ZIPs intact. From the repository root, substitute the paths to your files if necessary.

```bash
python -m unittest -v
python backtest.py stocks_sample_2022H2.zip us_options_sample_2022H2.zip --verify
```

The first command uses synthetic inputs and published aggregates. The second checks both ZIP hashes, processes 127 sessions and reproduces [results.json](results.json) and [figure.svg](figure.svg) in memory. A changed archive fails verification. See [market.py](market.py) for expected hashes and parsing rules. No bundled scripts are executed.

To save a local run, use a new directory name. This example varies the target absolute delta.

```bash
python backtest.py stocks_sample_2022H2.zip us_options_sample_2022H2.zip --delta 0.25 --output run-25
```

- `equity.csv` contains daily marked account equity for every strategy and fill model.
- `cycles.json` records signal, entry and expiry dates, leg directions and strikes, fees, net entry credit, dividends and cycle P&L.
- `results.json` and `figure.svg` summarize your run. Inspect counts and skips before comparing two models.

## What the sample shows

HistoricalData.net SPY daily bars and end-of-day option chains, July 1–December 30, 2022. Each strategy runs in a separate simulated $100,000 account. Wins, return and maximum drawdown below use bid/ask fills. The final column changes the fill assumption only for realized P&L.

| Strategy | Winning / closed cycles | Net P&L | Return | Max drawdown | Midpoint P&L |
| --- | ---: | ---: | ---: | ---: | ---: |
| Covered call | 3 / 6 | −$933.12 | −0.933% | −6.196% | −$924.62 |
| Cash-secured put | 4 / 6 | −$842.90 | −0.843% | −2.587% | −$833.90 |
| Put credit spread | 3 / 6 | −$654.80 | −0.655% | −0.899% | −$635.80 |
| Iron condor | 2 / 5 | −$170.00 | −0.170% | −0.522% | −$139.50 |

The cash-secured put won four of six cycles and still lost money. A win rate alone hides loss size. Dollar risk also differs across the four strategies. The table illustrates execution assumptions on one ETF over six months. Five or six cycles cannot establish a performance ranking or predict future returns.

## Simulation rules

### 1. Select on one session and enter on the next

At the close of the first session, and again on each expiration day after settlement, select the available expiration closest to 30 **calendar** days away. Require at least two days remaining and a distance of at most four days from the target. Ties favor the earlier date. Ignore expirations beyond the end of the run by stopping when the chosen expiry crosses that boundary.

Use standard SPY contract identifiers, American style, PM expiration and a 100-share multiplier. Select the out-of-the-money short leg closest to absolute delta 0.30 using the signal day's delta and the raw SPY close. Require a valid two-sided quote, a positive short bid and a delta of the appropriate sign. Ties favor the lower strike. A missing delta is never replaced with zero.

| Strategy | One position |
| --- | --- |
| Covered call | Buy 100 shares at the entry close and sell one call. Liquidate the stock leg at expiration. |
| Cash-secured put | Sell one put with cash reserved for 100 shares at the strike. |
| Put credit spread | Sell one put and buy the put $5 below it. |
| Iron condor | Combine that put spread with a short call and a long call $5 higher. |

All legs have the same expiry. The signal fixes every strike before the next session. If a wing is unavailable, skip the setup and check again the next day. At entry, use the next observed session's quotes for those exact legs. A missing or crossed entry quote, zero short bid or inadequate cash cancels the entire order. The names describe the intended spread structure. Next-session pricing can change the net credit. The engine never drops a trade merely because its realized result is unfavorable.

### 2. Charge costs and maintain daily equity

- Sell at bid and buy at ask in the first scenario. In the comparison scenario, use each leg's bid/ask midpoint. Both charge $0.65 per option contract at entry. No share commissions, interest, financing, taxes, assignment costs or additional slippage are assumed.
- Open at most one position per strategy. Require sufficient cash for stock cost, strike collateral or one spread width times 100, plus fees and any net option debit. An iron condor can lose on only one wing at expiration. These rules simplify capital usage and do not replicate broker margin.
- Use unadjusted SPY closes. Credit cash distributions on the recorded ex-date only for shares held before the session. This avoids double-counting dividends and approximates payment timing.
- Mark options at liquidation sides (long bid, short ask) or midpoint. For an ask-only holding quote, use the ask for a short and zero as a conservative lower bound for a long in both scenarios. The zero is an accounting assumption. A missing bid cannot open a trade. Other unusable holding marks stop the run.
- The bid/ask run used 9 ask-only short marks on covered calls, 1 on cash-secured puts, 2 short and 2 long marks on put spreads, and 7 short and 7 long marks on condors. See `one_sided_leg_marks` in the JSON. These marks can affect drawdown.

### 3. Settle and measure

On expiration, use the SPY closing price `S` and strike `K`. A long call receives `100 × max(S − K, 0)` and a long put receives `100 × max(K − S, 0)`. Reverse the sign for short legs. This is a cash-equivalent approximation for a research backtest. Actual SPY exercise can deliver shares. Early assignment, pin risk, exercise thresholds, auction timing and out-of-hours moves are outside the model.

Daily equity equals cash plus stock market value plus signed option marks. Net P&L equals ending equity minus starting cash. Return divides that amount by starting cash. Maximum drawdown is the minimum of `equity / running peak − 1`, including the initial cash balance. A win requires positive net cycle P&L. Returns are unannualized.

The put spread skipped one setup and the condor skipped four. In the reference run no entry orders failed. Each strategy used identical contracts across fill models. End-of-day quotes may be asynchronous. The calculations assume fills and do not model queues, liquidity or simultaneous execution of multiple legs.

## Use your own SPY files

Supply a per-symbol raw daily CSV and a directory of daily chain files named `YYYY-MM-DD_options.csv` in the HistoricalData.net layout.

```bash
python backtest.py /data/day_by_symbol/SPY_day.csv /data/day_by_date --start 2022-07-01 --end 2022-12-30 --dte 30 --delta 0.30 --width 5 --fee 0.65 --cash 100000 --output my-run
```

Dates are inclusive. The stock file supplies the observed calendar. Check its completeness independently before running. The parser requires an option file for each observed session and rejects stock splits in the interval. Use a split-free SPY series with standard contracts. Adjusted roots and other underlyings are outside this version. Custom files are not checked against the sample hashes. Keep the exact input version for reproducibility.

**Source and licensing.** [HistoricalData.net free samples](https://historicaldata.net/samples.html) · [Options data](https://historicaldata.net/options.html) · [Stock data](https://historicaldata.net/stocks.html) · [Citation](CITATION.cff). The [MIT license](LICENSE) covers code. The [data license](https://historicaldata.net/terms.html#license) applies to downloaded files. Keep data and detailed local exports out of public repositories.
