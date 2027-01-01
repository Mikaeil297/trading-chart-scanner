---
name: trading-chart-scanner
description: Scans a trading chart (screenshot image or OHLCV data) with any analysis style — technical, price action, SMC/ICT, Wyckoff, Elliott, harmonic, volume profile, sentiment, fundamental — runs 30 well-known strategies plus the user's own JSON strategies, holds a 4-agent debate (trend & momentum, SMC structure, mean-reversion, volume & risk) that cross-examines wrong claims and scores the best verdict, applies a market-regime filter (ADX: trend strategies only in trends, mean-reversion only in ranges) and an "edge" preset (1d focus, EMA200 direction filter, ADX>=20, whitelisted strategies, excluded debate winners), draws support/resistance, supply/demand, FVG and order blocks on the chart, gives entry, stop, targets, R:R, position size and full capital management, backtests with costs + walk-forward + Monte Carlo, optimises parameters, checks portfolio risk (correlation, VaR, stress), enforces risk guardrails, connects to MetaTrader 5 (data + live orders) and TradingView (webhook alerts + candles), runs risk-guarded auto-trader bots, and learns from stop-losses: a post-mortem asks the user why the stop hit, writes user mistakes into the journal, records analysis mistakes as lessons and (with permission) practises the 4 agents on historical data to recalibrate their weights. Use when the user says "scan this chart", "analyze this chart", "run the 4 agents", "give me a signal", "is this a buy or sell", "R:R too low", "higher reward", "draw the zones", "backtest", "optimize", "connect to MT5", "connect to TradingView", "auto trade", "run the bot", "تحلیل کن", "چارت را اسکن کن", "سیگنال بده", "ناحیه‌ها را رسم کن", "با همه استراتژی‌ها تحلیل کن", "مدیریت سرمایه", "به متاتریدر وصل شو", "اتوماتیک معامله کن", "تمرین کن", "چرا استاپ خورد", "post-mortem", "train the agents", or sends a chart screenshot, a CSV/JSON of candles, or a symbol + timeframe. Works for crypto, forex and stocks.
metadata:
  author: mikaeil297
  github: https://github.com/mikaeil297
  version: 4.7.0
---

# Trading Chart Scanner — v4.1

Turns a chart image or an OHLCV file into a structured, rule-based trading plan: bias, score, entry zone, stop,
targets, R:R, position size — and draws the zones back on the chart. Supports every major analysis school,
a library of well-known strategies, **the user's own strategies**, and full capital management.

**This is analysis, not financial advice.** Every output ends with a risk warning. Never promise profit or certainty.

## Hard rules (apply to every signal)

1. **No trade without a stop.** If a valid stop cannot be placed (no structure) → NO TRADE.
2. **Minimum R:R 1:2 (default; configurable with `scan.py --min-rr`).** A plan whose first target is under the gate is marked **POOR R:R** → NO TRADE. Never publish a 1:1 trade.
3. **Risk 0.5–1 % of account per trade** (never > 2 %). Size it with `scripts/capital.py size` (see `references/capital-management.md`).
4. **Confirm on a closed candle.** Say whether the setup is "confirmed" or "pending" (needs candle close / retest).
5. **No chasing.** Price more than ~2 ATR from the entry zone → "WAIT FOR PULLBACK".
6. **Contradictions are a warning, not a signal** → NEUTRAL / NO TRADE with an explanation.
7. **News filter.** Remind the user to check high-impact news / earnings before execution.
8. If the image is unclear (no price axis, blurry, cut off) say exactly what is missing instead of guessing numbers.

## Step 0 — inputs

Ask only what is missing (if the user just says "scan it", assume defaults and state them):

- Instrument + timeframe (`BTCUSDT 1h`, `EURUSD 4h`…), higher-timeframe context if available.
- Market: crypto (24/7), forex/stocks (session hours), account currency.
- Style: `swing` (default) or `scalp`.
- Account size + risk % (default 1 %) — for the position size.
- Which analysis style(s) or strategy to use. Default: **all** (the confluence mix below).

## Step 1 — read the chart

**Image input** — look carefully and write down: current price/last candle; trend (HH/HL vs LH/LL);
2–4 support + 2–4 resistance zones (0.5–0.7 ATR thick, touches); supply/demand, order blocks, FVG;
liquidity sweeps; patterns (candlestick, double top/bottom, H&S, triangles, flags); volume; indicators visible;
session/time context.

**Data input** (CSV/JSON/OHLCV) — the scanner + strategy scripts do the reading:

```bash
python3 scripts/scan.py data.csv --symbol BTCUSDT --timeframe 1h --style swing
python3 scripts/scan.py data.csv --json            # machine-readable
python3 scripts/scan.py --dir ./data --top 20      # batch ranking
python3 scripts/strategies.py data.csv --symbol BTCUSDT --timeframe 1h
python3 scripts/strategies.py data.csv --user strategies/my_pullback_v1.json      # user strategy
python3 scripts/strategies.py data.csv --user-dir strategies
python3 scripts/strategies.py --list               # built-in strategies
python3 scripts/strategies.py --template strategies/my_strategy.json
```

`scan.py` needs ≥ 60 candles (200+ for EMA200). CSV columns: time, open, high, low, close, volume (aliases work).
Crypto candles: the `crypto-markets` skill (Binance spot klines → CSV). Stocks/FX: `global-markets` / `macro-rates-fx`.

## Step 2 — analyse with every style the user wants

Read `references/analysis-styles.md`. The 17 styles it covers: technical/indicators, price action & SMC/ICT,
support-resistance & supply-demand, trend following & breakout, mean reversion, volume profile & VSA,
Fibonacci & harmonic, classical chart patterns, candlestick patterns, divergence, Elliott & Dow,
Wyckoff, sentiment & positioning (funding, OI, long/short), on-chain, fundamental & macro,
intermarket, quantitative/statistical.

When the user says "analyse it with everything" → use the **confluence mix**:
HTF bias 30 % + location 30 % + trigger 20 % + confirmation 10 % + context filter 10 %.
Score ≥ 6.5 = A+ setup, 5–6.5 = B (half size), < 5 = no trade.
Say which styles you used and which you could not check (missing data).

## Step 3 — run the strategies

Read `references/strategies.md` (30 strategies, 16 implemented in `scripts/strategies.py`):

- **Implemented** (auto-evaluated): `ema_cross_trend`, `ma_ribbon_pullback`, `trend_pullback_ema20`,
  `donchian_breakout`, `rsi_mean_reversion`, `bollinger_reversion`, `macd_cross`, `stoch_reversal`,
  `smc_order_block`, `fvg_retest`, `liquidity_sweep`, `sr_range_touch`, `vwap_fade`, `fib_pullback`,
  `rsi_divergence`, `candle_at_level`.
- **Manual** (judged from the chart): ORB, Turtle 55, BOS/CHoCH, ICT killzones, breakout-retest, chart patterns,
  Wyckoff spring/upthrust, harmonics, Elliott, funding squeeze, news drift, DCA/grid, portfolio methods.

**User's own strategies** — read `references/user-strategies.md`. Two ways:
1. The user describes the rules in words → you translate them into a JSON file in `strategies/<name>.json`
   (fields: name, direction, entry / entry_long / entry_short, filters, stop, targets, min_rr, risk_pct).
2. The user gives a JSON file → use it as-is.
Then evaluate it (`strategies.py --user …`) and sanity-check it on history (`backtest.py data.csv --user …`)
before trusting it. Available names inside rules: `close open high low volume ema20 ema50 ema200 rsi adx atr
macd_hist vol_ratio zscore dist_vwap_atr dist_ema20_atr donchian_high donchian_low bull_engulfing hammer …`
(full list in the reference).

`strategies.py` prints every firing setup, its direction/strength/reason, and a **consensus line** —
use it as a second opinion, not an oracle.

**Regime filter (v4.3, on by default).** Each built-in strategy has a regime tag (`references/strategies.md`,
`strategies.py --list`): *trend* strategies (`ema_cross_trend`, `ma_ribbon_pullback`, `trend_pullback_ema20`,
`donchian_breakout`, `fib_pullback`, `smc_order_block`, `fvg_retest`) only fire when **ADX ≥ 20**; *range*
strategies (`rsi_mean_reversion`, `bollinger_reversion`, `stoch_reversal`, `vwap_fade`, `sr_range_touch`) only
when **ADX < 20**; `any` strategies always. Disable with `--no-regime-filter`, tune with `--adx-trend N`.
Do not report trend/breakout setups in a ranging market (that is where they bleed).

**Costs eat edges (check before believing a strategy).** Run backtests with realistic fees and ask for the
cost report: `python3 scripts/backtest_pro.py data.csv --strategy X --cost-report --entry-mode limit --limit-bps 10`
The report shows the same trades with vs without costs and the **cost drag per trade in R**. On 1h, prefer fewer,
larger setups (swing 4h/1d) and passive limit entries over market entries; high-frequency scalping on 1h is
usually fee-negative. Use 2–3 years of 4h/1h data (5 years for 1d) and validate with `--folds` (walk-forward),
`--mc` (Monte Carlo) and `optimize.py` (IS/OOS) — only keep parameters that survive out-of-sample.

## Step 4 — call the bias (10-point rubric)

Read `references/playbook.md`. Score LONG and SHORT separately (trend 2 + structure 2 + location 2 + RSI 1 +
MACD 1 + ADX 1 + volume/imbalance 1 = 10). Valid bias: score ≥ 5 **and** beats the other side by ≥ 1.5.
Multi-timeframe: HTF direction → LTF entry; conflict → reduce size or wait.

## Step 4b — 4-agent debate (recommended for every real analysis)

Read `references/agents.md`. Four analyst personas analyse the same chart independently, cross-examine each
other, flag wrong claims, lose confidence, and a judge returns ONE final verdict:

| Agent | School |
|---|---|
| `trend_momentum` | EMA stack, ADX/DI, MACD, RSI, structure |
| `structure_smc` | order blocks, FVG, liquidity sweeps, S/R zones, BOS/CHoCH |
| `mean_reversion` | RSI extremes, Bollinger/z-score, VWAP distance, Fibonacci |
| `volume_risk` | volume/OBV, volatility, R:R feasibility, chase distance |

```bash
python3 scripts/agents.py run data.csv --symbol BTCUSDT --timeframe 1h        # deterministic 4 agents + debate + judge
python3 scripts/agents.py run data.csv --json                                 # full transcript
```

For image charts (or to have four real sub-agents each read the chart):
1. `python3 scripts/agents.py prompts data.csv --symbol BTCUSDT --timeframe 1h --out agent_briefs`
2. Spawn 4 sub-agents in parallel — one per `agent_briefs/prompt_<agent>.md` (+ the chart image) — each writes
   `agent_briefs/verdict_<agent>.json` in the schema from `agent_briefs/verdict_schema.json`.
3. `python3 scripts/agents.py vote --dir agent_briefs` → cross-examination, penalties, scoring, final verdict + plan.

Rules of the debate: stop on the wrong side / no targets → −1.5; chase (price > 1.8 ATR from EMA20) → −1.5;
RSI ≥ 75 into a long / ≤ 25 into a short → −2; trend call against EMA200 → −1.5; ADX < 18 for a trend claim → −2;
low volume on a breakout claim → −1; mean-reversion against ADX ≥ 30 trend → −1.5. Verdict dropped if confidence
< 3.5 after penalties. Two strong opposite verdicts within 1.5 points → **NEUTRAL (no trade)**.
Always report the final verdict, the plan, the surviving reasons, the dissent (if any) and the warnings.

## Step 5 — build the plan + capital management

Read `references/capital-management.md`:

- **Entry zone** (low–high, not a single price) · **Stop** beyond the zone/swing + buffer (0.5 ATR swing / 0.3 ATR scalp).
- **Targets** TP1/TP2/TP3 from the next opposing zones; show R:R for each; **reject TP1 below the R:R gate (default 2R, `scan.py --min-rr`)**. `scan.py` now returns `plan.rr1`, `plan.pass_rr`, `plan.status = POOR R:R` and `rr_check` — never publish a signal when `pass_rr` is false.
- **Position size**: `python3 scripts/capital.py size --account 10000 --risk 1 --entry 63500 --stop 62900 --tp 64800 66000`
  (or `--scan scan.json --leverage 5`). Outputs size, notional, margin, max loss, R per target.
- **Portfolio heat**: `python3 scripts/capital.py heat --file positions.json` (≤ 3–5 % total; correlated = one bucket).
- **Risk checks**: `capital.py kelly --winrate 45 --rr 1.5`, `capital.py ruin --risk 1 --winrate 45 --rr 1.5 --trades 200`,
  `capital.py recover --dd 25`.
- **Invalidation** (what closes the idea) and **status** (`AT ENTRY ZONE` / `WAIT FOR PULLBACK` / `POOR R:R`).
- Leverage: liquidation must be ≥ 2× the stop distance away; never size by leverage.

## Step 6 — draw the zones

Write a JSON spec (`references/drawing.md`) and run:

```bash
python3 scripts/draw_zones.py --image chart.png --spec zones.json --out chart_annotated.png
```

Draw: support/demand (green), resistance/supply (red), entry (yellow), stop (red dashed), targets (teal),
trendline if relevant, plus optional FVG (blue). Labels in short English with numbers: `Demand 63,500–63,800`, `SL 62,900`.
Show the annotated image to the user.

## Step 7 — the signal card

```
SYMBOL  BTCUSDT · 1h · swing            Bias: LONG (score 7/10)   [styles: SMC + trend + volume]
Price 64,120 | Trend UP | Structure HH/HL | ADX 27 | RSI 58 | ATR 420
VWAP 63,700 (dist +1.0 ATR) | POC 63,900 | Fib 0.382-0.618: 63,400-64,100

Strategies firing : trend_pullback_ema20 (LONG 7), smc_order_block (LONG 7), my_pullback_v1 (LONG 7)
User strategy note : my_pullback_v1 — all rules true (ema20>ema50, rsi<55, close>open)

Key zones
  Support    : 63,500–63,800 (3 touches) · 62,100–62,400 (2)
  Resistance : 64,800–65,100 (2) · 66,000–66,300 (1)
  FVG (open) : 63,250–63,500 (bull)      Order block: 63,300–63,600 (bull)

Trade plan  — WAIT FOR PULLBACK (price 0.4 ATR from entry)
  Entry zone : 63,500 – 63,800
  Stop loss  : 62,900            (risk 750 = 1.17%)
  TP1 64,800 (1:1.7) · TP2 66,000 (1:3.3) · TP3 68,200 (1:6.0)
  Size (1% of 10,000) : 0.133 BTC → notional 8,470 · max loss 100
  Invalidation : 1h close below 62,900
  Confirmation : bullish engulfing / close back above 63,800 on 15m

Reasons: EMA stack up; HH/HL; 3-touch demand; RSI 58; MACD hist rising; ADX 27; volume confirms.
Warnings: RSI near 70 on 4h; CPI release in 6h.
Not financial advice — check news and use a stop.
```

## Step 8 — journal (optional but recommended)

```bash
python3 scripts/journal.py add --file trades.csv --symbol BTCUSDT --side LONG --timeframe 1h \
  --strategy trend_pullback_ema20 --entry 63500 --stop 62900 --tp1 64800 --size 0.133 --result 1.7 --note "demand retest"
python3 scripts/journal.py stats --file trades.csv   # win rate, expectancy, PF, max DD, per-strategy breakdown
```

## Step 9 — connect to a broker / TradingView / automation (optional)

All of this is optional; the analysis steps above work without any connection. Ask before sending any real order.

### MetaTrader 5 (data + orders) — `references/mt5.md`
- Needs Windows/Wine with a running MT5 terminal + `pip install MetaTrader5`; env `MT5_LOGIN/MT5_PASSWORD/MT5_SERVER`.
- Candles → CSV for the scanner: `python3 scripts/mt5_bridge.py rates EURUSD H1 500 --out data/EURUSD.csv`
  (`info`, `symbols --filter`, `tick` too).
- Orders: `python3 scripts/broker.py --broker mt5 order EURUSD buy 0.10 --sl 1.0830 --tp 1.0990`
  (`account`, `positions`, `modify TICKET --sl --tp`, `close TICKET`, `history`).
- Risk-based lots: `MT5Broker.lots_for_risk(symbol, risk_amount, stop_distance)` (tick value / tick size).

### TradingView — `references/tradingview.md`
- No official personal trading API. Three ways:
  1. **Alerts → webhook**: `python3 scripts/tv_webhook.py --port 8765 --secret SECRET --broker paper|mt5`
     (JSON message: `{"secret":"…","action":"buy|sell|close|close_symbol|close_all|signal","symbol":…,"volume":…,"sl":…,"tp":…}`),
     expose it over HTTPS (VPS + reverse proxy, or `cloudflared tunnel`), then create a TradingView alert with that
     webhook URL. Pine template: `pine/tradingview_alert.pine` (replace `CHANGE_ME`). Optional Telegram notifications.
  2. **Candles → CSV**: `python3 scripts/tv_data.py --symbol AAPL --exchange NASDAQ --interval 1h --bars 500 --out data/AAPL.csv`
     (needs `pip install tvdatafeed`), or TradingView's own CSV export (chart → Export chart data).
  3. Manual chart screenshot analysis + `draw_zones.py`.

### Paper trading broker (no-risk simulation)
`python3 scripts/broker.py --broker paper order BTCUSDT buy 0.05 --sl 62000 --tp 66000 --prices BTCUSDT=63500`
→ state in `paper_state.json` (balance, positions, history, equity). Use it to test any automation before going live.

### Auto-trader bot — `references/automation.md`
Config `configs/bot_config.example.json` → copy to `bot_config.json`:
```bash
python3 scripts/bot.py --config bot_config.json --once                 # dry-run first (dry_run=true default)
python3 scripts/bot.py --config bot_config.json --cycles 20 --interval 60
python3 scripts/bot.py --config bot_config.json --status
```
Per cycle and symbol: load candles (CSV or MT5) → `scan.py` + all strategies → manage open trades
(stop, break-even at 1R, ATR trail, time stop, opposite consensus) → entry if scan score ≥ `min_score` and strategy
consensus is not opposite (or score ≥ `override_score`) → risk-sized market order (stop + TP `rr_target` R) →
journal + log. Capital guards: `risk_pct` 1 %, `max_positions` 3, `max_heat_pct` 5 %, `daily_loss_limit_r` −2R.
`strategy_filter` picks which strategies vote; `user_strategies` loads the user's JSON strategies.

### Safety ladder — always in this order
1. dry-run (log only) → 2. paper broker → 3. MT5 **demo** (risk 0.25 %) → 4. live (risk 0.5–1 %, max 3 positions).
Ask the user before switching `dry_run` off or broker to `mt5`. Never send an order without SL/TP. Remind:
MT5 needs the terminal open; TradingView automation is alerts-only + webhooks; running a bot is the user's responsibility.

## Step 9b — learning loop (stop-loss post-mortem + practice)

Read `references/learning-loop.md`. Every real trade records a **frozen** decision snapshot (price, bias, score,
plan, the 4 agents' verdicts, data hash) in `decisions.jsonl`; recorded decisions are never rewritten after the
outcome is known (no hindsight).

When a trade hits its stop (the bot creates the post-mortem automatically, or manually):

```bash
python3 scripts/feedback.py pending                      # stop-losses waiting for a post-mortem (+ reason codes)
python3 scripts/feedback.py add-sl --decision 1 --symbol BTCUSDT --side LONG --entry 63500 --stop 62900 --exit 62880 --r -1.0
```

1. **Ask the user why the stop was hit** (in words, one question) and classify honestly:
   - user's fault → `--cause user --reason <code>` (`chased`, `late_entry`, `moved_stop`, `oversize`,
     `news_trade`, `no_confirmation`, `revenge`, `fomo`, `ignored_plan`, `early_exit`, …) → the reason is
     appended to the trade's `note` in `trades.csv` + counted in `user_profile.json` (warn the user about
     repeated mistakes before the next signal);
   - analysis' fault → `--cause analysis --reason <code>` (`wrong_bias`, `bad_zone`, `stop_too_tight`,
     `weak_confirmation`, `ignored_htf_conflict`, `structure_misread`, `regime_mismatch`, …) → a lesson is
     added to `lessons.json` / `lessons.md` with the responsible agents.
   ```bash
   python3 scripts/feedback.py postmortem --id 1 --cause user --reason chased --note "entered 2% above the zone"
   python3 scripts/feedback.py postmortem --id 2 --cause analysis --reason stop_too_tight --note "stop inside noise"
   ```
2. **Practice ("train") — only after asking the user's permission** («اجازه میدهید روی دادههای قدیمی تمرین کنم؟»):
   ```bash
   python3 scripts/feedback.py train --data-dir data          # asks: Allow training…? [y/N] → cancels without yes
   python3 scripts/feedback.py train --data-dir data --yes    # after the user said yes
   ```
   Replays all four agents on old data (entry at close, stop 1.5 ATR, target 2R), measures calls / avg R /
   win rate per agent and writes `agent_weights.json` (0.5–1.4, sample-size aware). `agents.py` multiplies each
   agent's confidence by this weight in future debates; open lessons are marked `practiced`.
3. Never rewrite a past decision or claim the loop guarantees profit. Commands: `feedback.py lessons`,
   `user-profile`, `status`.

## Step 9c — the `edge` preset (filtered configuration, v4.4)

Read `references/edge-preset.md`. A 109k-trade pooled study showed the raw pool loses money on 1h (fees) and
against the trend; the filtered configuration is shipped as `--preset edge` (defined in `scripts/preset.py`):

- **direction filter**: LONG only above EMA200, SHORT only below EMA200
- **ADX ≥ 20** gate
- **whitelist per timeframe**: `1d` → `rsi_mean_reversion`, `trend_pullback_ema20`, `donchian_breakout`,
  `ma_ribbon_pullback`, `smc_order_block`; `4h` → `rsi_mean_reversion`; `1h` → disabled
- **4-agent verdict required**, winner `mean_reversion` excluded (no trade)
- min scan score 6.5 · stop 1.5 ATR · target 2R or trail after 1R (1×ATR) · risk 0.5 % · max 3 positions
- caveat from the study: the edge comes mostly from the SHORT side — LONGs need extra confirmation until
  re-tested on a bull-market sample.

```bash
python3 scripts/strategies.py data.csv --timeframe 1d --preset edge
python3 scripts/agents.py run data.csv --symbol X --timeframe 1d --preset edge
python3 scripts/backtest_pro.py data.csv --strategy smc_order_block --preset edge --timeframe 1d --trail-after-r 1.0 --trail-atr 1.0 --cost-report --folds 4 --mc 1000
python3 scripts/backtest_pro.py data.csv --strategy smc_order_block --preset edge --timeframe 1d --json > bt.json
python3 scripts/mc_accounts.py --trades-json bt.json --accounts 5000 --start 1000 --risk 0.5 --trades 50,200,500
# bot_config.json: "preset": "edge", "timeframe": "1d", "risk_pct": 0.5
```

`mc_accounts.py` simulates N accounts sampling trades with replacement (default 5,000 accounts) and writes
CSV + PNG charts + HTML report (median/mean final equity, P(profit), 5–95 % range, P(drawdown ≥ 20 %/50 %)).

## Step 10 — professional toolkit (backtest, portfolio, guardrails, reports, data)

All scripts are standard-library Python (Pillow only for drawing); docs in `references/`.

| Need | Command | Doc |
|---|---|---|
| Pro backtest: costs, next-open entries, Sharpe/Sortino/Calmar/SQN, MAE/MFE, walk-forward, Monte Carlo | `python3 scripts/backtest_pro.py data.csv --strategy ema_cross_trend --folds 4 --mc 1000` | `backtest.md` |
| Parameter lab (in-sample / out-of-sample, sensitivity) | `python3 scripts/optimize.py data.csv --user opt_strategy.json --param rsi_max=50,60,70 --param stop_mult=1.0,1.5` | `backtest.md` |
| Portfolio: correlation, risk-parity weights, historical VaR/ES, stress test | `python3 scripts/portfolio.py corr|weights|var|stress --dir data …` | `portfolio-risk.md` |
| Risk guardrails: daily/weekly loss lock, overtrading, revenge-trade detection, drawdown ladder, kill switch | `python3 scripts/risk_engine.py check --journal trades.csv` · `killswitch --broker paper|mt5` · `ladder --equity 8500 --peak 10000` | `operations.md` |
| HTML report / dashboard | `python3 scripts/report.py --journal trades.csv --out report.html [--positions positions.json]` | `operations.md` |
| Notifications (Telegram/Discord/Slack/email) | `python3 scripts/notify.py --telegram-token T --telegram-chat C --message "…"` | `operations.md` |
| Patterns: zigzag, harmonics (Gartley/Bat/Butterfly/Cypher), double top/bottom, H&S, triangles, channels, flags, Elliott/Wyckoff read | `python3 scripts/patterns.py data.csv` | `patterns.md` |
| Multi-timeframe bias + alignment score | `python3 scripts/mtf.py data.csv --base 1h --targets 4h,1d` | `patterns.md` |
| Order flow: delta/CVD, session VWAP, absorption/climax, divergence | `python3 scripts/orderflow.py data.csv` | `patterns.md` |
| Market data: funding, OI, long/short, Fear&Greed, Deribit IV/OI | `python3 scripts/marketdata.py snapshot --symbol BTCUSDT` | `patterns.md` |
| Data hygiene | `python3 scripts/validate_data.py data.csv --tf 1h` | `operations.md` |
| SQLite candle store | `python3 scripts/datastore.py --db market.db ingest data.csv --symbol BTCUSDT --tf 1h` | `operations.md` |
| Unit tests / Docker | `python3 -m unittest discover -s tests -v` · `docker build -t trading-chart-scanner .` | `operations.md` |

Suggested order for a full professional analysis:
`validate_data` → `scan.py` → `strategies.py` → `agents.py` (4-agent debate) → `mtf.py` → `patterns.py` →
`orderflow.py` → `marketdata.py` (crypto) → `scan.py` plan → `capital.py size` / `portfolio.py` →
`risk_engine.py check` → `draw_zones.py` → signal card → journal → `report.py`.

## Files

- `scripts/scan.py` — indicators, zones, FVG, order blocks, plan, 10-point score; single file or `--dir` batch.
- `scripts/extras.py` — VWAP, volume profile (POC/VAH/VAL), Fibonacci, divergence, candle patterns, Donchian, z-score.
- `scripts/strategies.py` — 16 built-in strategies + user JSON strategies + consensus.
- `scripts/backtest.py` — quick backtest of a built-in or user strategy (win rate, avg R, PF, max DD).
- `scripts/capital.py` — position size, Kelly, risk of ruin (Monte Carlo), drawdown recovery, portfolio heat.
- `scripts/draw_zones.py` — annotate a chart image from a JSON spec (Pillow).
- `scripts/journal.py` — trade journal (CSV) + stats per strategy tag.
- `references/analysis-styles.md` — all analysis schools + the confluence mix.
- `references/strategies.md` — the 30-strategy catalogue.
- `references/user-strategies.md` — how users add their own strategies (words → JSON rules → backtest).
- `references/capital-management.md` — sizing, risk limits, ruin math, review routine.
- `references/playbook.md` — 10-point rubric, setup types, no-trade filters, multi-timeframe.
- `references/drawing.md` — zone spec format, colors, coordinates.
- `references/indicators.md` — what the scanner computes and how to read it.
- `references/risk.md` — quick risk reference.
- `scripts/broker.py` — paper broker (JSON state) + MetaTrader 5 broker (account/order/modify/close/history).
- `scripts/mt5_bridge.py` — MT5 data: info, symbols, candles → CSV.
- `scripts/tv_webhook.py` — TradingView alert receiver → paper/MT5 orders (+ optional Telegram).
- `scripts/tv_data.py` — TradingView candles download (tvdatafeed) → CSV.
- `scripts/bot.py` — auto-trader loop (dry-run / paper / MT5): entry, SL/TP, break-even, trailing, time stop, daily limit.
- `configs/` — `bot_config.example.json`, `tv_alert.example.json`, `positions.example.json`.
- `pine/tradingview_alert.pine` — Pine v5 template that sends JSON webhook alerts.
- `references/mt5.md` · `references/tradingview.md` · `references/automation.md` — connection & bot guides.
- `scripts/agents.py` — 4-agent analysis: independent verdicts → cross-examination → scoring → final verdict (deterministic or LLM verdicts).
- `scripts/backtest_pro.py` — pro backtest (costs, metrics, walk-forward, Monte Carlo); `scripts/optimize.py` — parameter lab with IS/OOS.
- `scripts/portfolio.py` — correlation, risk-parity weights, VaR/ES, stress tests.
- `scripts/risk_engine.py` — risk guardrails (loss locks, revenge/overtrading detection, drawdown ladder, kill switch).
- `scripts/report.py`, `scripts/notify.py` — HTML report/dashboard, Telegram/Discord/Slack/email notifications.
- `scripts/patterns.py`, `scripts/mtf.py`, `scripts/orderflow.py`, `scripts/marketdata.py` — patterns, multi-timeframe, order flow, sentiment/derivatives data.
- `scripts/datastore.py`, `scripts/validate_data.py` — SQLite candle store, data quality checks.
- `tests/test_core.py`, `Dockerfile`, `requirements.txt`, `README.md`.
- `references/agents.md` · `references/backtest.md` · `references/portfolio-risk.md` · `references/patterns.md` · `references/operations.md`.
- `scripts/feedback.py` — learning loop: frozen decision log, stop-loss post-mortem (user vs analysis), user profile, lessons, practice/train on old data → `agent_weights.json`.
- `scripts/preset.py` — `edge` preset (1d focus, EMA200 direction, ADX gate, whitelist, excluded debate winners).
- `scripts/mc_accounts.py` — Monte-Carlo account simulator (5,000 accounts) → CSV + PNG + HTML report.
- `scripts/pool_scan.py` — pooled multi-symbol/multi-TF backtest (bar-by-bar all strategies, cached trade pool with filter features, `--filter` / `--folds` / `--split-date`); presets include `edge` and `edge_pro`.
- `references/edge-preset.md` — the 109k-trade study, the preset rules and the validation checklist.
- `scripts/loop_eval.py` — multi-layer evaluator + stop-condition checker (5 folds, locked OOS, 1×/2×/3× cost, leave-top-2-out, concentration).
- `configs/loop_oos_lock.json` — locked OOS symbols (AVAXUSDT, LINKUSDT, DOGEUSDT) + fold rule.
- `LOOP_REPORT.md` — full history of the v4.6 optimisation loop (hypotheses, metrics, verdicts).
- `references/learning-loop.md` — the loop, reason codes, permission rule, what training changes.
- Author: mikaeil297 — https://github.com/mikaeil297
