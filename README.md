<p align="center">
  <img src="assets/banner.svg" alt="Trading Chart Scanner — AI-agent trading analyst skill" width="100%">
</p>

<p align="center">
  <a href="SKILL.md"><img alt="Version" src="https://img.shields.io/badge/version-4.6.0-2563eb?style=for-the-badge"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/license-MIT-16a34a?style=for-the-badge"></a>
  <a href="https://www.python.org/"><img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-facc15?style=for-the-badge"></a>
  <img alt="Tests" src="https://img.shields.io/badge/tests-13%20passing-22c55e?style=for-the-badge">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-64748b?style=for-the-badge">
  <a href="CONTRIBUTING.md"><img alt="PRs" src="https://img.shields.io/badge/PRs-welcome-f97316?style=for-the-badge"></a>
</p>

<h3 align="center">An AI-agent skill that scans any chart, runs a <b>4-agent debate</b> to cross-examine its own analysis,
draws the zones back on your screenshot, sizes the trade with real capital management, backtests it,
connects to <b>MetaTrader 5</b> and <b>TradingView</b>, auto-trades with risk guardrails — and <b>learns from every stop-loss</b>.</h3>

<p align="center"><sub>Works for crypto · forex · stocks &nbsp;|&nbsp; 17 analysis styles · 30+ strategies · 30 Python scripts · 17 reference docs &nbsp;|&nbsp; by <a href="https://github.com/mikaeil297">mikaeil297</a></sub></p>

---

## Table of contents

- [Why this skill](#why-this-skill)
- [Screenshots](#screenshots)
- [How it works](#how-it-works)
- [The 4-agent debate](#the-4-agent-debate)
- [Quick start](#quick-start)
- [Command cheat-sheet](#command-cheat-sheet)
- [Analysis styles & strategies](#analysis-styles--strategies)
- [Capital management & risk](#capital-management--risk)
- [Connections: MetaTrader 5, TradingView, bots](#connections-metatrader-5-tradingview-bots)
- [Learning loop](#learning-loop)
- [Project layout](#project-layout)
- [Tests & Docker](#tests--docker)
- [Roadmap](#roadmap)
- [Disclaimer](#disclaimer)
- [Contributing & license](#contributing--license)

---

## Why this skill

Most “signal” tools give you one opinion with no numbers behind it. This skill gives your AI agent a full,
auditable trading desk in code:

| | Feature | What you get |
|---|---|---|
| 🧠 | **4-agent debate** | Four analyst personas (trend/momentum, SMC structure, mean-reversion, volume/risk) analyse independently, **cross-examine each other**, lose confidence on wrong claims, and a judge returns **one scored verdict** — or *no trade* if they conflict. |
| 📊 | **17 analysis styles** | Technical, price action, SMC/ICT, supply–demand, Wyckoff, Elliott, harmonic, chart patterns, candlesticks, volume profile/VSA, Fibonacci, divergence, sentiment, on-chain, fundamental/macro, intermarket, quantitative. |
| 🎯 | **30+ strategies + regime filter + `edge` preset** | 16 built-in and backtestable (`ema_cross_trend`, `donchian_breakout`, `smc_order_block`, `fvg_retest`, `liquidity_sweep`, `vwap_fade`, `fib_pullback`, …) + **your own strategies as simple JSON rules**. Each strategy only fires in its own market regime (ADX: trend vs range) — no more breakout entries in chop. |
| 🖍 | **Draws the zones** | Support/resistance, supply/demand, FVG, order blocks, entry zone, stop, targets — painted back on your chart screenshot. |
| 💰 | **Capital management** | Position size, **R:R gate ≥ 1:2** (plans below 2R are rejected as POOR R:R), Kelly, risk of ruin (Monte Carlo), drawdown ladder, portfolio heat, correlation, VaR/ES, stress tests. |
| 🧪 | **Pro backtest** | Next-bar-open or **passive limit entries**, fees/slippage/spread + **cost report (drag per trade in R)**, Sharpe/Sortino/Calmar/SQN, MAE/MFE, walk-forward folds, Monte Carlo, **in-sample/out-of-sample optimizer**. |
| 🛡 | **Risk engine** | Daily/weekly loss lock, overtrading & revenge-trade detection, drawdown ladder, one-command **kill switch**. |
| 🔌 | **Real connections** | **MetaTrader 5** (candles + live orders), **TradingView** (webhook alerts + candle download), paper broker, auto-trader bot (`dry-run → paper → demo → live`). |
| 🔁 | **Learning loop** | Every stop-loss triggers a **post-mortem**: user mistake → written in the journal; analysis mistake → lesson recorded, and (with your permission) the 4 agents **practise on old data** to recalibrate their weights. |
| 🧰 | **Zero heavy deps** | Standard-library Python (only `Pillow` for chart drawing). Tests included. Dockerfile included. |

---

## Screenshots

<table>
<tr>
<td width="50%"><img src="assets/sample-zones.png" alt="Zones drawn on a chart"></td>
<td width="50%"><img src="assets/sample-report.png" alt="HTML journal report"></td>
</tr>
<tr>
<td align="center"><sub><b>Zones drawn by <code>draw_zones.py</code></b> — demand, resistance, entry, SL, TP1/TP2, trendline.</sub></td>
<td align="center"><sub><b>Journal dashboard from <code>report.py</code></b> — KPIs, equity curve, R-histogram, stats by strategy.</sub></td>
</tr>
</table>

---

## How it works

<p align="center"><img src="assets/architecture.svg" alt="Architecture" width="100%"></p>

```
Chart image ─┐
OHLCV data  ─┼─► analysis ─► 4-agent debate ─► plan ─► risk & size ─► broker (paper / MT5)
MT5 / TV    ─┘   scan.py     agents.py          capital.py  risk_engine.py   bot.py / tv_webhook.py
                                                                                  │
                         learning loop ◄─ lessons ◄─ post-mortem ◄─ journal ◄─────┘
                         feedback.py                 report.py · notify.py
```

---

## The 4-agent debate

| Agent | School | Reads |
|---|---|---|
| `trend_momentum` | Trend & momentum | EMA stack 20/50/200, ADX + DI, MACD histogram, RSI, HH/HL structure |
| `structure_smc` | SMC / ICT & S–R | order blocks, FVG, liquidity sweeps, tested zones, BOS/CHoCH |
| `mean_reversion` | Mean reversion | RSI extremes, Bollinger/z-score, VWAP distance, Fibonacci 0.382–0.618 |
| `volume_risk` | Volume & risk | volume ratio, OBV, ATR volatility, R:R feasibility, chase distance |

**Round 1** — independent verdicts (`bias`, `confidence 0-10`, `plan`, `claims`).
**Round 2** — cross-examination with penalties: chasing (−1.5), RSI extreme into a trade (−2), trend call
against EMA200 (−1.5), ADX < 18 for a trend claim (−2), weak volume on a breakout (−1), stop on the wrong
side (−1.5), counter-trend fade with ADX ≥ 30 (−1.5) …
**Round 3** — the judge scores surviving verdicts (`confidence × trained weight + agreement bonus`). Two
strong opposite verdicts within 1.5 points → **NEUTRAL / no trade** instead of forcing a trade.

```text
$ python3 scripts/agents.py run data/BTCUSDT_1h.csv --symbol BTCUSDT --timeframe 1h
==========================================================================
4-AGENT DEBATE   BTCUSDT 1h   price 211.24   ATR 2.202
==========================================================================
ROUND 1 — independent verdicts
  trend_momentum   LONG     conf 10.0  EMA stack 20>50>200 (up); price above EMA200
  structure_smc    NEUTRAL  conf 2.0   price is not at a meaningful SMC / S-R zone
  mean_reversion   NEUTRAL  conf 2.0   price is not stretched
  volume_risk      NEUTRAL  conf 2.0   OBV +8.7% over 20 bars; R:R 2.50 to TP1 is acceptable

ROUND 2 — cross-examination
  no challenges raised

REVISED VERDICTS
  trend_momentum   LONG     10.0 -> 10.0  (survived)
  structure_smc    NEUTRAL  2.0 -> 2.0  (dropped out)
  mean_reversion   NEUTRAL  2.0 -> 2.0  (dropped out)
  volume_risk      NEUTRAL  2.0 -> 2.0  (dropped out)

FINAL VERDICT: LONG   score 10.0/10   best surviving verdict after debate
  winner: trend_momentum   1/4 agents agree
  PLAN: entry 210.963  stop 209.476  targets 214.678, 215.144  R:R 2.5

Not financial advice — the debate is a structured opinion, not a guarantee. Use a stop.
```

Want **four real sub-agents** (each reading the chart) instead of the deterministic local agents?

```bash
python3 scripts/agents.py prompts data.csv --symbol BTCUSDT --timeframe 1h --out agent_briefs
#  → spawn 4 sub-agents, one per agent_briefs/prompt_<agent>.md (+ your chart image);
#    each writes verdict_<agent>.json using verdict_schema.json
python3 scripts/agents.py vote --dir agent_briefs      # same cross-examination + judge
```

---

## Quick start

> Requirements: **Python 3.10+** (only `Pillow` is needed, and only for drawing on images).

```bash
git clone https://github.com/Mikaeil297/trading-chart-scanner.git
cd trading-chart-scanner
pip install -r requirements.txt        # Pillow (optional: MetaTrader5, tvdatafeed)

# 1) scan a chart from data — indicators, zones, 10-point score, trade plan
python3 scripts/scan.py data/BTCUSDT_1h.csv --symbol BTCUSDT --timeframe 1h

# 2) the 4-agent debate (independent verdicts → cross-examination → final verdict)
python3 scripts/agents.py run data/BTCUSDT_1h.csv --symbol BTCUSDT --timeframe 1h

# 3) pro backtest: costs, metrics, walk-forward, Monte Carlo
python3 scripts/backtest_pro.py data/BTCUSDT_1h.csv --strategy donchian_breakout --folds 4 --mc 1000

# 4) size the trade
python3 scripts/capital.py size --account 10000 --risk 1 --entry 63500 --stop 62900 --tp 64800 66000

# 5) draw the zones on your chart screenshot
python3 scripts/draw_zones.py --image chart.png --spec zones.json --out chart_annotated.png

# 6) paper-trading bot (dry-run first)
cp configs/bot_config.example.json bot_config.json
python3 scripts/bot.py --config bot_config.json --once

# 7) tests
python3 -m unittest discover -s tests -v      # 13 tests
```

In an AI-agent session (QwenWork, Claude, …) just send a chart screenshot and say **“scan this chart”** or
**«چارت را اسکن کن»** — `SKILL.md` tells the agent which script to run at each step.

---

## Command cheat-sheet

| Goal | Command |
|---|---|
| Scan / analyse | `python3 scripts/scan.py data.csv --symbol X --timeframe 1h [--json]` |
| Batch scan a folder | `python3 scripts/scan.py --dir ./data --top 20` |
| All strategies + consensus | `python3 scripts/strategies.py data.csv [--user strategies/my.json] [--user-dir strategies]` |
| 4-agent debate | `python3 scripts/agents.py run data.csv` · prompts/vote for LLM sub-agents |
| Multi-timeframe | `python3 scripts/mtf.py data.csv --base 1h --targets 4h,1d` |
| Patterns (harmonics, H&S, triangles…) | `python3 scripts/patterns.py data.csv --json` |
| Order flow (delta, CVD, VWAP) | `python3 scripts/orderflow.py data.csv` |
| Market data (funding, OI, F&G, IV) | `python3 scripts/marketdata.py snapshot --symbol BTCUSDT` |
| Pro backtest | `python3 scripts/backtest_pro.py data.csv --strategy ema_cross_trend --folds 4 --mc 1000` |
| Parameter lab (IS/OOS) | `python3 scripts/optimize.py data.csv --user opt.json --param rsi_max=50,60,70` |
| Position size / Kelly / ruin | `python3 scripts/capital.py size|kelly|ruin|recover|heat …` |
| Portfolio risk | `python3 scripts/portfolio.py corr|weights|var|stress --dir data …` |
| Risk guardrails / kill switch | `python3 scripts/risk_engine.py check --journal trades.csv` · `killswitch --broker paper` |
| Auto-trader bot | `python3 scripts/bot.py --config bot_config.json --once` |
| MT5 data / orders | `python3 scripts/mt5_bridge.py rates EURUSD H1 500 --out data/EURUSD.csv` · `broker.py --broker mt5 order …` |
| TradingView webhook | `python3 scripts/tv_webhook.py --port 8765 --secret S3CRET --broker paper` |
| Trade journal | `python3 scripts/journal.py add …` · `journal.py stats` |
| Stop-loss post-mortem / practice | `python3 scripts/feedback.py pending` · `postmortem …` · `train --data-dir data --yes` |
| HTML report | `python3 scripts/report.py --journal trades.csv --out report.html` |
| Notifications | `python3 scripts/notify.py --telegram-token T --telegram-chat C --message "…"` |
| Data hygiene / cache | `python3 scripts/validate_data.py data.csv --tf 1h` · `datastore.py ingest …` |

---

## Analysis styles & strategies

**17 analysis styles** (`references/analysis-styles.md`): technical/indicators · price action & SMC/ICT ·
support–resistance & supply–demand · trend following & breakout · mean reversion · volume profile & VSA ·
Fibonacci & harmonic · classical chart patterns · candlestick patterns · divergence · Elliott & Dow ·
Wyckoff · sentiment & positioning · on-chain · fundamental & macro · intermarket · quantitative.
When you ask for “everything”, the **confluence mix** weights HTF bias 30 %, location 30 %, trigger 20 %,
confirmation 10 %, context 10 % → ≥ 6.5 = A+ setup.

**16 built-in strategies** (`python3 scripts/strategies.py --list`):
`ema_cross_trend`, `ma_ribbon_pullback`, `trend_pullback_ema20`, `donchian_breakout`, `rsi_mean_reversion`,
`bollinger_reversion`, `macd_cross`, `stoch_reversal`, `smc_order_block`, `fvg_retest`, `liquidity_sweep`,
`sr_range_touch`, `vwap_fade`, `fib_pullback`, `rsi_divergence`, `candle_at_level`
— the 30-strategy catalogue (`references/strategies.md`) also covers ORB, Turtle 55, BOS/CHoCH, ICT killzones,
breakout-retest, chart patterns, Wyckoff spring/upthrust, harmonics, Elliott, funding squeeze, DCA/grid, …

**Your own strategies** — write plain JSON rules (`references/user-strategies.md`):

```json
{
  "name": "my_pullback_v1",
  "direction": "long",
  "entry":  ["ema20 > ema50", "close > ema200", "rsi < 55", "close > open"],
  "filters": ["adx > 18"],
  "stop":    {"mode": "atr", "mult": 1.5},
  "targets": [{"r": 2.0}, {"r": 3.5}]
}
```

```bash
python3 scripts/strategies.py data.csv --user strategies/example_trend_pullback.json
python3 scripts/backtest_pro.py data.csv --user strategies/example_trend_pullback.json
```

---

## Capital management & risk

- **0.5–1 % risk per trade**, total open heat ≤ 3–5 %, correlated positions counted as one bucket.
- `capital.py size` → units, notional, margin, max loss, R:R per target (or `--scan scan.json`).
- **Risk of ruin** by Monte Carlo, **Kelly** (capped), **drawdown recovery** table, **portfolio heat**.
- `portfolio.py` → correlation matrix, risk-parity weights, historical **VaR / Expected Shortfall**, stress tests.
- `risk_engine.py` → daily/weekly loss locks, overtrading & revenge-trade detection, **drawdown ladder**
  (−5 % → ×0.75, −10 % → ×0.5, −15 % → stop & review, −20 % → back to paper), **kill switch**.
- Safety ladder for automation: **dry-run → paper broker → MT5 demo → live** (risk 0.5–1 %, max 3 positions).

---

## Connections: MetaTrader 5, TradingView, bots

| Integration | Scripts | Docs |
|---|---|---|
| **MetaTrader 5** — candles → CSV, account, market orders with SL/TP, modify, close, history, risk-based lots | `mt5_bridge.py`, `broker.py --broker mt5` | [references/mt5.md](references/mt5.md) |
| **TradingView** — Pine alert → webhook → paper/MT5 order; candle download (tvdatafeed) or CSV export | `tv_webhook.py`, `tv_data.py`, `pine/tradingview_alert.pine` | [references/tradingview.md](references/tradingview.md) |
| **Auto-trader bot** — data → scan + strategies → risk-sized order → break-even, ATR trail, time stop, opposite-signal exit → journal + log | `bot.py`, `configs/bot_config.example.json` | [references/automation.md](references/automation.md) |
| **Paper broker** — simulated account in one JSON file, zero risk | `broker.py --broker paper` | [references/automation.md](references/automation.md) |

> MT5 needs Windows/Wine + a running terminal (`pip install MetaTrader5`). TradingView has no official personal
> trading API — alerts + webhooks is the standard route. Never share your webhook secret.

---

## Learning loop

```
decision (frozen) ─► stop-loss ─► ask the user WHY
      │                              ├─ user fault     → journal note + user profile (repeat-mistake warnings)
      │                              └─ analysis fault → lesson (lessons.json / lessons.md)
      ▼
feedback.py train --data-dir data     (only after the user's permission)
      → replays all 4 agents on old data → calls / avg R / win rate per agent
      → calibrated weights (0.5–1.4) in agent_weights.json → used by agents.py in future debates
```

Every decision is stored with `"frozen": true` — **learning changes future judgement only; recorded decisions
are never rewritten after the outcome is known.** See [references/learning-loop.md](references/learning-loop.md).

---

## Project layout

```
trading-chart-scanner/
├── SKILL.md                  # what the AI agent reads (the skill entry point)
├── README.md · LICENSE · CHANGELOG.md · CONTRIBUTING.md · SECURITY.md · CODE_OF_CONDUCT.md
├── assets/                   # banner, architecture diagram, screenshots
├── references/               # 17 deep-dive docs (analysis styles, strategies, risk, agents, backtest, …)
├── scripts/                  # 26 CLI tools — every one works standalone
│   ├── scan.py · extras.py · patterns.py · mtf.py · orderflow.py · marketdata.py
│   ├── strategies.py · backtest.py · backtest_pro.py · optimize.py
│   ├── agents.py             # 4-agent debate
│   ├── capital.py · portfolio.py · risk_engine.py · journal.py
│   ├── feedback.py           # learning loop
│   ├── broker.py · mt5_bridge.py · tv_webhook.py · tv_data.py · bot.py
│   ├── draw_zones.py · report.py · notify.py
│   └── datastore.py · validate_data.py
├── strategies/               # example user strategies (JSON rules)
├── configs/                  # example bot / webhook / positions config
├── pine/                     # TradingView alert template
├── tests/test_core.py        # 13 unit tests
├── Dockerfile · requirements.txt · .gitignore
└── .github/                  # issue & PR templates
```

---

## Tests & Docker

```bash
python3 -m unittest discover -s tests -v          # 13 tests: indicators, scanner, strategies, agents, backtest, portfolio, datastore, validation, learning loop
docker build -t trading-chart-scanner .
docker run --rm -v "$PWD/data:/data" trading-chart-scanner python3 scan.py /data/BTCUSDT.csv --symbol BTCUSDT
```

---

## Roadmap

- [ ] More built-in strategies (ORB, VWAP anchored, pairs/cointegration, cross-sectional momentum)
- [ ] Tick-level order flow (delta / footprint) when tick data is available
- [ ] Options analytics dashboard (IV rank, skew, GEX) on top of `marketdata.py`
- [ ] Web dashboard (live positions, bot status, equity)
- [ ] Multi-account / multi-broker routing
- [ ] Community strategy library (share JSON rules)

Ideas and PRs are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Disclaimer

> **Educational software — not financial advice.** Trading involves substantial risk of loss. Backtests and
> Monte Carlo simulations use simplified assumptions and **do not guarantee future results**. Automated trading
> (MT5, TradingView webhooks, bots) can lose money quickly; always start with `dry_run: true`, then paper, then a
> demo account, risk at most 0.5–1 % per trade, and never trade money you cannot afford to lose. You are
> responsible for every order sent from your accounts and for complying with your broker's terms and local laws.

---

## Contributing & license

- ⭐ **If this project helps you, a star means a lot — it helps others find it.**
- 🐛 Found a bug or have a strategy idea? Open an [issue](../../issues).
- 🤝 Pull requests are welcome — read [CONTRIBUTING.md](CONTRIBUTING.md) first.
- 📄 Released under the [MIT License](LICENSE).

<p align="center">
  <sub>Built with care by <a href="https://github.com/mikaeil297"><b>mikaeil297</b></a> · if you build something profitable with it, tell the world — and keep your stops.</sub>
</p>
