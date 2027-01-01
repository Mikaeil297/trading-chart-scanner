# Automation — running the bot

`scripts/bot.py` is the auto-trader. It combines everything: data → `scan.py` analysis → strategies
(built-in + your JSON strategies) → risk-sized orders → trade management → journal.

```
data (CSV / MT5) → scan.analyze() + strategies.evaluate_all() → decision → sizing (risk %) →
broker.order(sl, tp) → manage (BE, trail, time stop, opposite signal) → journal + log
```

## Quick start

```bash
# 1) prepare a folder with data/<SYMBOL>.csv  (or use MT5: see mt5.md)
# 2) copy configs/bot_config.example.json to bot_config.json and edit
# 3) dry-run first — prints what it WOULD do, sends nothing
python3 scripts/bot.py --config bot_config.json --once

# 4) paper trading (simulated account, still zero risk)
#    in bot_config.json: "broker": "paper", "dry_run": false
python3 scripts/bot.py --config bot_config.json --cycles 20 --interval 60

# 5) status
python3 scripts/bot.py --config bot_config.json --status

# 6) later: MT5 demo → live (see mt5.md)
```

Paths in the config (`data_dir`, `paper_state`, `state`, `log`, `journal`, `user_strategies`) are resolved
relative to the config file's folder.

## Config reference (`bot_config.json`)

| Key | Default | Meaning |
|---|---|---|
| `broker` | `paper` | `paper` (simulated) or `mt5` |
| `paper_state` / `paper_balance` | `paper_state.json` / 10000 | paper account file, starting balance |
| `data_source` | `csv` | `csv` (folder `data_dir`) or `mt5` (needs broker mt5) |
| `data_dir` | `./data` | `<SYMBOL>.csv`, `<SYMBOL>_<tf>.csv` or `.json` |
| `symbols` | `[]` | instruments to scan |
| `timeframe` | `1h` | label used in reports; `mt5_timeframe` (`H1`…) for MT5 data |
| `min_score` | 5.0 | minimum scan.py 10-point score to open a trade |
| `min_rr` | 1.5 | reject setups below this R:R |
| `rr_target` | 2.0 | target R multiple (TP = entry ± risk × rr_target) |
| `stop_atr` | 1.5 | fallback stop distance in ATR (when the scan has no plan stop) |
| `risk_pct` | 1.0 | % of balance risked per trade |
| `max_positions` | 3 | maximum simultaneous positions |
| `max_heat_pct` | 5.0 | max sum of open risk % |
| `daily_loss_limit_r` | −2.0 | stop opening new trades for the day after this loss in R |
| `breakeven_at_r` | 1.0 | move SL to break-even when trade is this many R in profit |
| `trail_atr` | 2.0 | ATR trailing distance after break-even |
| `max_bars` | 48 | time stop: close after this many bars/cycles |
| `strategy_filter` | `[]` | list of strategy names used for the consensus (empty = all) |
| `override_score` | 7.5 | scan score high enough to override an opposing strategy consensus |
| `user_strategies` | `""` | file or folder of your JSON strategies |
| `dry_run` | `true` | `true` = log only; `false` = real orders (paper or MT5) |
| `interval` | 60 | seconds between cycles in `--cycles` mode |
| `journal`, `state`, `log` | `trades.csv`, `bot_state.json`, `bot.log` | outputs |

## Decision logic per symbol (each cycle)

1. Load ≥ 80 candles; run `scan.py` + all strategies → `bias`, `score`, `consensus`.
2. If a position is open on that symbol → manage it:
   - stop hit → close;
   - profit ≥ `breakeven_at_r` × risk → SL to break-even, then trail by `trail_atr` × ATR;
   - bars ≥ `max_bars` → time stop;
   - ≥ 3 opposite strategy signals → close.
3. If flat → entry allowed only if **all** capital guards pass (max positions, max heat, daily loss limit) and:
   - scan bias LONG/SHORT with `score ≥ min_score` and consensus not opposite (or `score ≥ override_score`), **or**
   - strategy consensus with ≥ 2 signals and scan bias not opposite.
4. Order: market at the last close; stop from the scan plan (or `stop_atr` × ATR); TP = `rr_target` × risk.
5. Size: paper → `balance × risk% / stop_distance` units; MT5 → `lots_for_risk()` uses tick value / tick size.
6. Dry-run → only the log line. Real → broker order + meta saved in `bot_state.json`.
7. Closed trades → `journal.csv` (with the strategy tag) → `journal.py stats` shows expectancy per strategy.

## State files

- `paper_state.json` — paper account: balance, positions, history, last prices.
- `bot_state.json` — bot metadata: per-ticket strategy/risk, daily R, bar counters.
- `bot.log` — human-readable log of every cycle, order, close, why.
- `trades.csv` — journal (same format as `journal.py`).

Delete `paper_state.json` / `bot_state.json` to reset the paper run.

## Running 24/7

- Windows VPS + MT5 terminal open, or any machine for paper/CSV mode.
- Start: `python scripts/bot.py --config bot_config.json --cycles 100000 --interval 60` in a terminal / as a
  scheduled task (or use the `qw-scheduler` skill to run `--once` every N minutes in the cloud).
- Keep one bot process per account; check `--status` and `bot.log` daily.
- Back up `paper_state.json`, `bot_state.json`, `trades.csv`.

## Safety ladder (do these in order)

1. **dry-run** on the data you will trade for a week → check the signals in the log are sane.
2. **paper broker** (simulated) for a few weeks → `journal.py stats` → positive expectancy?
3. **MT5 demo** account with `risk_pct: 0.25` for a few weeks → compare demo fills to paper.
4. **Live** with `risk_pct: 0.5–1`, `max_positions ≤ 3`, `daily_loss_limit_r: -2` → review weekly.
   Any drawdown −10 % → halve risk; −20 % → stop and re-backtest.
5. Never disable the stop, never run two bots on the same account, never increase risk after losses.

## Limitations (say them to the user)

- Signals come from closed candles of the data you feed; quality depends on the data feed.
- The backtest (backtest.py) and the bot are simplified: fills at close, stop-first rule, no slippage model beyond
  fee bps, one position per symbol, no order-book depth.
- MT5 needs Windows/Wine + a running terminal; the bot cannot trade with the terminal closed.
- TradingView automation works through webhook alerts only (see tradingview.md).
- This is not financial advice; the user is responsible for every order.
