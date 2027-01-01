# Analysis styles — how to analyse a chart from any school

Use the style(s) that fit the chart and the user's question. When the user says "analyze it with everything",
run the **confluence mix** at the bottom (technical + structure + volume + sentiment + fundamental filter).

For every style, first read the chart (Step 1 of SKILL.md). Then apply the style's questions below and turn
the answers into a score (0–10) and a plan (entry / stop / target). If a style cannot be applied (missing data),
say so instead of inventing.

## 1. Technical / indicator analysis
- Trend: EMA 9/20/50/200 stack, price vs EMA50; ADX (+DI/−DI); slope of EMA50.
- Momentum: RSI 14 (50 line, 30/70, divergence), MACD (zero line, histogram, cross), Stochastic (cross in OB/OS).
- Volatility: ATR 14 (stop buffer, zone width), Bollinger 20-2 (squeeze, band walks).
- Volume: volume vs 20-bar average, OBV slope, volume at breakout.
- Tools: `scripts/scan.py` (all of the above + zones), plus `ta-engine` skill for extra indicators (Ichimoku, VWAP, Keltner…).
- Verdict: trend + momentum + volume aligned = trend-following continuation; divergence/extremes = reversal
  candidate; squeeze = breakout pending.

## 2. Price action & market structure (SMC / ICT)
- Structure: HH/HL vs LH/LL; BOS (break of structure) and CHoCH (change of character).
- Liquidity: equal highs/lows, stop hunts / sweeps, wicks beyond obvious levels.
- Zones: order blocks (last opposite candle before the impulse), Fair Value Gaps (3-candle imbalance),
  breaker blocks, mitigation blocks.
- Sessions (crypto/FX): Asian range → London sweep → New York continuation; "killzones".
- Premium/discount: where price sits inside the dealing range (above 50 % = premium → sell zone for shorts).
- Tools: `scan.py` → `order_blocks`, `fvg`, `support_zones`, `resistance_zones`, `structure`;
  `strategies.py` → `smc_order_block`, `fvg_retest`, `liquidity_sweep`.

## 3. Support / resistance & supply-demand
- Find 2–4 zones each side, 0.5–0.7 ATR thick, note touches (≥2 = meaningful).
- Role flip: broken resistance becomes support (and vice versa) — the retest is the trade.
- Round numbers / psychological levels, previous day/week high & low, VWAP, POC / VAH / VAL.

## 4. Trend following & breakout
- Tools: `ema_cross_trend`, `ma_ribbon_pullback`, `trend_pullback_ema20`, `donchian_breakout`.
- Check: ADX ≥ 20, volume ≥ 1.3× average on the break, room to the next zone (≥ 1.5R).
- Failed breakout = sweep → look for the opposite trade.

## 5. Mean reversion / range trading
- Tools: `rsi_mean_reversion`, `bollinger_reversion`, `vwap_fade`, `sr_range_touch`, `stoch_reversal`.
- Use only at range edges or extremes (RSI < 30 / > 70, |z| > 2, distance from VWAP > 2 ATR); stop beyond the extreme;
  target mid-range / VWAP / POC.
- Counter-trend to the higher timeframe → half size.

## 6. Volume profile & VSA (volume spread analysis)
- From `scan.py` extras: `volume_profile.poc / val / vah` (volume traded per price → where the market accepted price).
- Price above VAH = acceptance higher (bullish); rejection back inside = failure.
- VSA: wide-range candle on huge volume after a long trend = climax; narrow range on low volume at a level = absorption.
- Tools: `scan.py` shows POC/VA; use the volume ratio field.

## 7. Fibonacci & harmonic
- `scan.py` extras: `fib` — retracement of the last swing leg (0.236/0.382/0.5/0.618/0.786) and the 0.382–0.618 zone.
- Confluence rule: a fib zone that overlaps a demand/supply zone, FVG or EMA → strongest entries.
- Harmonic patterns (Gartley 0.786 XA, Bat 0.886, Butterfly 1.27, Cypher) — check by eye; give the PRZ zone and invalidation.
- Extensions 1.272 / 1.618 for targets.

## 8. Chart patterns (classical)
- Reversal: double/triple top & bottom, head & shoulders, rounding bottom.
- Continuation: triangles (ascending/descending/symmetrical), flags, pennants, rectangles, cup & handle.
- Measure rule: pattern height projected from the breakout; volume must expand on the breakout.
- Invalid = price closes back inside the pattern.

## 9. Candlestick patterns
- `scan.py` extras: `candles` list (bullish/bearish engulfing, hammer, shooting star, pin bar, doji, inside bar, marubozu).
- Only matter at a level (zone, EMA, fib, VWAP). A hammer in the middle of a range is noise.

## 10. Divergence & momentum
- `scan.py` extras: `divergence` (price vs RSI: HH with lower RSI high = bearish, etc.).
- Best when combined with a zone and a reversal candle.

## 11. Elliott Wave & Dow Theory
- Dow: trend = sequence of HH/HL (bull) or LH/LL (bear); trend persists until a swing fails; volume confirms.
- Elliott: count the impulse (1-2-3-4-5) and correction (A-B-C) by eye; trade wave 3 or wave 5 continuations only
  when the count is clear; always give the invalidation (the origin of the wave). If the count is ambiguous → skip;
  wave counts are subjective — label them as "likely count", never as fact.

## 12. Wyckoff
- Phases: accumulation (spring, test, LPS) / distribution (upthrust, UTAD, LPSY); signs of strength/weakness.
- Trade the spring (accumulation) or upthrust (distribution) with a stop beyond the sweep; volume is the key clue.

## 13. Sentiment & positioning (crypto)
- Funding rate (extreme positive = crowded longs → squeeze risk), open interest trend, long/short ratio,
  Fear & Greed index, liquidation heatmaps. Data via the `crypto-markets` skill when available.
- Rule: sentiment extremes are contrarian only at a technical extreme; never alone.

## 14. On-chain & flows (crypto, optional)
- Exchange netflow, whale transfers, stablecoin inflows, funding+OI divergence. Say "not verified" if no data source.

## 15. Fundamental & macro (stocks / FX / crypto)
- Earnings date, revenue/guidance, valuation (PE vs sector), news events, Central bank rate & CPI/NFP/FOMC calendar,
  DXY, bond yields, risk-on/risk-off. Tools: `global-markets`, `macro-rates-fx`, `web-search`.
- Rule: fundamentals set the bias and the event filter; technicals set the entry. Never hold a leveraged trade
  through a known binary event without saying so.

## 16. Intermarket
- BTC ↔ ETH ↔ total crypto market cap; stocks ↔ VIX ↔ DXY ↔ gold; oil ↔ CAD; yields ↔ tech.
- Use it as a confirmation or warning (e.g. "DXY breaking out = headwind for gold longs").

## 17. Quantitative / statistical
- z-score of price vs 20 SMA, Bollinger %B, ATR percentile, seasonality, win-rate/expectancy from the journal
  (`journal.py stats`), backtest of the rule (`backtest.py`).

---

## The confluence mix ("analyse with everything")

1. **Higher-timeframe bias** — Dow structure + EMA200/50 (weight 30 %).
2. **Location** — S/R, supply-demand, order block, FVG, fib zone, POC/VA (weight 30 %).
3. **Trigger** — candle pattern, BOS/CHoCH, indicator cross, divergence, liquidity sweep (weight 20 %).
4. **Confirmation** — volume, ADX, RSI not extreme against you, sentiment not crowded (weight 10 %).
5. **Context filter** — news/earnings/macro calendar, session, correlation (weight 10 %).

Sum the weighted scores (0–10 each) → **≥ 6.5 = A+ setup**, 5–6.5 = B (half size), < 5 = no trade.
State explicitly which styles you used, and which ones you could not check (missing data).
