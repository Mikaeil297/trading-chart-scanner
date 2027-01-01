# Indicators computed by `scan.py`

All values are computed on the candles you pass in (closed candles only — drop the still-forming candle before running).
Pure standard library; no numpy/pandas needed.

## Trend and momentum

| Indicator | Parameters | How to read it |
|---|---|---|
| EMA 9 / 20 / 50 / 200 | EMA | Trend stack: 20 > 50 > 200 = up; reverse = down; tangled = range. Price above EMA50 = bullish bias. |
| RSI 14 | Wilder | > 70 overbought, < 30 oversold. In trends RSI 40–60 is a healthy pullback zone. Divergence at extremes = warning. |
| MACD 12/26/9 | EMA | Histogram > 0 and rising = bullish momentum; < 0 and falling = bearish. Zero cross = shift. |
| Stochastic 14/3 | %K, %D | > 80 overbought, < 20 oversold; useful for timing entries inside a range, not for trend direction. |
| ADX 14 (+DI / −DI) | Wilder | ADX < 18 chop / range; 20–40 trending; > 50 exhaustion risk. Direction from +DI vs −DI. |

## Volatility

| Indicator | Parameters | How to read it |
|---|---|---|
| ATR 14 | Wilder | Size of a normal candle. Used for zone thickness (0.5–0.7 ATR), stop buffer (0.3–0.5 ATR) and "do not chase" distance (2 ATR). |
| Bollinger 20, 2σ | SMA ± 2 std | Price at the upper/lower band = stretched; band squeeze = breakout pending. |

## Volume

| Field | How to read it |
|---|---|
| `vol_last`, `vol_avg20`, `vol_ratio` | Ratio ≥ 1.3 confirms a breakout/impulse; < 0.5 means no participation. |
| `obv_slope20` | 20-bar % change of On-Balance Volume — should confirm the price trend; divergence = weakening. |

## Structure detected

| Item | Meaning |
|---|---|
| `swings` / `structure` | Fractal swing highs and lows (2 candles each side). HH/HL = bullish structure, LH/LL = bearish. |
| `support_zones`, `resistance_zones` | Swing levels clustered within 0.7 ATR → zone `low`–`high` with `touches` (strength). Zones are filtered to be at/below price (support) or at/above price (resistance). |
| `fvg` | Fair Value Gaps: candle-3 low above candle-1 high (bull) or candle-3 high below candle-1 low (bear), still unfilled. |
| `order_blocks` | Last opposite-colour candle before a break of structure (bullish / bearish). |

## Output fields

- `score_long`, `score_short` (0–10) — the rubric in `playbook.md`.
- `bias` — LONG / SHORT / NEUTRAL; `confidence` — the winning score.
- `plan` — `entry_low`, `entry_high`, `entry_ref`, `stop`, `risk_per_unit`, `tp[]`, `rr[]`, `status` (`AT ENTRY ZONE` / `WAIT FOR PULLBACK` / `POOR R:R`), `distance_to_entry_atr`.
- `flags` — warnings (weak ADX, overbought RSI, far entry, poor R:R …).

## Notes on accuracy

- Needs ≥ 60 candles; 200+ gives a meaningful EMA200.
- The scanner is deterministic: same data → same output. The final call combines it with the chart reading (candles, patterns, multi-timeframe context).
- For an independent indicator series (Ichimoku, VWAP, custom), the built-in `ta-engine` skill can be used if present.

## Extras (from `extras.py`, shown in `scan.py` output under `extra`)

| Field | Meaning |
|---|---|
| `vwap96`, `dist_vwap_atr` | rolling 96-bar VWAP and distance of price from it in ATR |
| `volume_profile` | `poc` (most traded price), `val` / `vah` (70 % value area low/high) over the last 200 bars |
| `fib` | Fibonacci retracement of the last swing leg (`direction`, `swing_low`, `swing_high`, levels 0.236–0.786, `zone_0382_0618`) |
| `divergence` | list of RSI divergences on the last two swings (bullish / bearish) |
| `candles` | candlestick patterns on the last bar: doji, hammer, shooting_star, pin_bar, bullish/bearish_engulfing, inside_bar, marubozu |
| `donchian` | previous 20-bar high/low and whether the close broke out (`breakout_up` / `breakout_down`) |
| `zscore20` | (close − SMA20) / stdev20 — stretch from the mean (|z| > 2 = extreme) |
| `dist_ema20_atr` | distance of price from EMA20 in ATR units |
