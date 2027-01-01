# MetaTrader 5 connection

Two scripts talk to MT5:

- `scripts/mt5_bridge.py` — data only: terminal/account info, symbol list, candles → CSV for `scan.py`.
- `scripts/broker.py --broker mt5` — orders: account, positions, order, modify SL/TP, close, history.
- `scripts/bot.py` with `"broker": "mt5"` — the auto-trader on your MT5 account.

## Requirements

| Item | Detail |
|---|---|
| OS | Windows (or Wine / a Windows VPS). The `MetaTrader5` Python package is Windows-only. |
| Package | `pip install MetaTrader5` |
| Terminal | MT5 terminal installed and logged in at least once; **Algo Trading** button enabled (green). |
| Account | Start with a **DEMO** account. Live later, with tiny size. |
| Credentials | Env vars `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER` (and optional `MT5_PATH` to the terminal exe), or pass `--login --password --server`. |

Never paste credentials into a chat or a file that is committed. Use environment variables.

## Data: candles → CSV

```bash
python3 scripts/mt5_bridge.py info
python3 scripts/mt5_bridge.py symbols --filter EUR
python3 scripts/mt5_bridge.py rates EURUSD H1 500 --out data/EURUSD.csv
python3 scripts/mt5_bridge.py rates XAUUSD M15 1000 --out data/XAUUSD_15m.csv
python3 scripts/mt5_bridge.py tick XAUUSD
```

Timeframes: `M1 M5 M15 M30 H1 H4 D1 W1 MN1`. The CSV has columns time, open, high, low, close, volume
(tick volume) — exactly what `scan.py`, `strategies.py`, `backtest.py` and `bot.py` read.

Symbol names must match the broker's names: `EURUSD` vs `EURUSD.a`, `XAUUSD` vs `GOLD`, crypto CFD names
(`BTCUSD`, `ETHUSD`), indices (`US30`, `NAS100`) — check with `symbols --filter`.

## Orders: broker CLI

```bash
python3 scripts/broker.py --broker mt5 account
python3 scripts/broker.py --broker mt5 positions
python3 scripts/broker.py --broker mt5 order EURUSD buy 0.10 --sl 1.0830 --tp 1.0990 --comment "scan long"
python3 scripts/broker.py --broker mt5 modify 123456789 --sl 1.0850 --tp 1.0990
python3 scripts/broker.py --broker mt5 close 123456789
python3 scripts/broker.py --broker mt5 history --days 30
```

- Order type: market (`TRADE_ACTION_DEAL`, IOC filling), magic number 260101, deviation 20 points.
- `--sl`/`--tp` are price levels, not pips.
- Volume is in **lots**. For risk-based lots use the bot (`lots_for_risk` uses the symbol's tick value) or compute:
  `lots = risk_amount / (stop_distance_in_price × tick_value / tick_size)`.
- The broker allows only one order per call — the bot loops over symbols.

## Running the bot on MT5

1. `bot_config.json`: `"broker": "mt5"`, `"data_source": "mt5"`, `"mt5_timeframe": "H1"`,
   `"symbols": ["EURUSD", "XAUUSD"]`, `"dry_run": true` first — read the log for a few cycles.
2. `"dry_run": false` on a **demo** account, tiny `risk_pct` (0.25–0.5 %).
3. Only after a few weeks of demo results → live, 0.5–1 % risk, `max_positions` ≤ 3.

Keep the terminal open on a VPS (Windows Server) with a stable connection; MT5 closes positions when the
terminal is shut down (market orders with SL/TP stay on the server, but the bot needs the terminal to manage).

## Troubleshooting

| Symptom | Fix |
|---|---|
| `mt5.initialize failed` | terminal not installed / wrong path (`MT5_PATH`), wrong login/server, or the terminal is not logged in. |
| `symbol XXX not found` | wrong symbol name for this broker → `symbols --filter`. |
| `order failed retcode=10016` (invalid stops) | SL/TP too close to price (broker's stops level) — widen or send without SL then modify. |
| `retcode=10027` (AutoTrading disabled) | press the **Algo Trading** button in the terminal. |
| `retcode=10030` (unsupported filling) | change `type_filling` to `ORDER_FILLING_FOK` or `ORDER_FILLING_RETURN` in `broker.py`. |
| `retcode=10019` (not enough money) | reduce volume / leverage; check `lots_for_risk`. |
| No candles | symbol not in Market Watch → `mt5.symbol_select(symbol, True)` is called automatically by `rates`. |

## Safety

- `dry_run: true` logs signals only — nothing is sent.
- `paper` broker is fully simulated (`paper_state.json`) — use it to test the whole loop without any risk.
- The bot never sends an order without SL and TP.
- The bot stops for the day after `daily_loss_limit_r` (default −2R).
- Always keep a manual stop-loss on the account level as a last resort.
