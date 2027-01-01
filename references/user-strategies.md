# User strategies — the user's own rules

The user can add personal strategies in two ways: **plain language** or **a JSON rule file**.
Either way, store them in the project folder `strategies/<name>.json` so they can be reused and backtested.

## 1. From plain language to rules

The user says something like: "I buy when RSI is under 40, price is above EMA200 and a bullish engulfing candle
forms; stop 1.5 ATR, target 3R, risk 1 %."

Turn it into a JSON file with this checklist:

| Their sentence | Rule field |
|---|---|
| when to enter | `entry` (list of conditions, ALL must be true — treat "and" as a list item) |
| "or" between conditions | write `(a or b)` inside one condition string |
| must-have filters | `filters` (e.g. `adx > 18`, `volume > 0`) |
| long / short / both | `direction` (+ `entry_long` / `entry_short` for **both**) |
| stop | `stop` → `atr`+`mult`, `percent`+`value`, or `swing`+`look` |
| targets | `targets` → `[{"r": 2.0}, {"r": 3.5}]` |
| minimum R:R | `min_rr` (default 1.5) |
| risk % | `risk_pct` (default 1) |

If a sentence is ambiguous ("when it looks strong") — ask one clarifying question, then write the rule.

## 2. JSON rule format

```json
{
  "name": "my_pullback_v1",
  "description": "Buy the first pullback to EMA20 in an uptrend when volume confirms.",
  "style": "trend pullback",
  "direction": "long",
  "entry":   ["ema20 > ema50", "close > ema200", "rsi < 55", "dist_ema20_atr < 0.8", "close > open"],
  "filters": ["adx > 18"],
  "stop":    {"mode": "atr", "mult": 1.5},
  "targets": [{"r": 2.0}, {"r": 3.5}],
  "min_rr": 2.0,
  "risk_pct": 1.0
}
```

For both directions:

```json
{
  "name": "my_breakout_both",
  "direction": "both",
  "entry_long":  ["close > donchian_high", "vol_ratio > 1.5"],
  "entry_short": ["close < donchian_low",  "vol_ratio > 1.5"],
  "stop": {"mode": "atr", "mult": 2.0},
  "targets": [{"r": 2.0}]
}
```

Create a starter file: `python3 scripts/strategies.py --template strategies/my_strategy.json`.

## 3. Names available inside rules (values of the current bar)

**Price**: `open high low close volume body range upper_wick lower_wick prev_high prev_low prev_close`

**Indicators**: `ema9 ema20 ema50 ema200 rsi macd macd_signal macd_hist atr adx plus_di minus_di`
`bb_upper bb_mid bb_lower stoch_k stoch_d vol_ratio zscore`
`dist_vwap_atr dist_ema20_atr donchian_high donchian_low vwap`

**Candle flags** (1 or 0): `bull_engulfing bear_engulfing hammer shooting_star doji inside_bar`
**Divergence flags** (1 or 0): `bull_divergence bear_divergence`

**Operators**: `> < >= <= == != + - * / ( )` — e.g. `(rsi < 35 or rsi > 65)`, `close > ema20 * 1.002`,
`atr < close * 0.02`, `volume > vol_avg` (use `vol_ratio > 1.5` instead).

Rules are sanitised (only letters, digits, `_ . + - * / ( ) < > = !` and spaces) and run without builtins.

## 4. Run and evaluate

```bash
# signal on the latest bar (with your strategies in the table)
python3 scripts/strategies.py data.csv --symbol BTCUSDT --timeframe 1h --user strategies/my_pullback_v1.json
python3 scripts/strategies.py data.csv --user-dir strategies          # all JSON files in the folder

# sanity check the idea on history first
python3 scripts/backtest.py data.csv --user strategies/my_pullback_v1.json
```

`backtest.py` prints: trades, win rate, avg R (expectancy), total R, profit factor, max drawdown in R, avg bars,
and the trade list. Treat fewer than ~30 trades as "not enough evidence".

## 5. Rules of thumb when writing personal strategies

- 3–5 conditions max; every extra condition cuts the number of trades.
- Always include one **location** condition (a zone / distance from EMA / Fibonacci) — indicator-only rules trade everywhere.
- Always include a **time/volatility filter** (`adx > 18` for trends, `adx < 20` for ranges; `atr` for stops).
- One stop definition, one target definition. Don't mix.
- Version the name (`_v1`, `_v2`) and keep the file; the journal tag uses this name, so you can compare them.
- Log every trade with `journal.py add --strategy my_pullback_v1`; after ≥ 20 trades run `journal.py stats`
  to see whether the personal strategy actually pays.
