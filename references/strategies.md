# Strategy catalogue — well-known setups

Each strategy lists: idea → market regime → entry rule → stop → target → invalidation.

**Regime filter (v4.3):** every built-in strategy has a regime tag — *trend* strategies only fire when ADX(14) ≥ 20,
*range* strategies only when ADX < 20, *any* always (see `python3 scripts/strategies.py --list` and the table in
`references/backtest.md`).
Names in **bold** are implemented in `scripts/strategies.py` (run them on any OHLCV file, or backtest with
`scripts/backtest.py --strategy <name>`).

---

## A. Trend following

### 1. `ema_cross_trend` — EMA 20/50 cross
- Regime: trending (ADX ≥ 18).
- Entry: EMA20 crosses EMA50 (within the last 2 bars); better when price is on the EMA200 side of the trend.
- Stop: 1.5 ATR or the last swing low/high. Target: 2R / 3.5R or the next zone.
- Invalid: cross fails and price closes back below EMA50.

### 2. `ma_ribbon_pullback` — EMA stack (20 > 50 > 200)
- Regime: strong trend.
- Entry: trend stack aligned and price pulls back near EMA20 (within 1 ATR) with RSI < 60 (long) / > 40 (short).
- Stop: below EMA50 or 1.5 ATR. Target: prior high / extension.
- Classic 200-EMA rule: only longs above EMA200, only shorts below.

### 3. `trend_pullback_ema20` — pullback candle to EMA20
- Regime: trend.
- Entry: candle touches EMA20 and closes back in the trend direction, RSI 38–58 (long).
- Stop: below the candle/EMA20 − 0.5 ATR.

### 4. `donchian_breakout` — 20-bar channel breakout (Turtle style)
- Regime: range compression → expansion.
- Entry: close above the prior 20-bar high (or below the 20-bar low) with volume ≥ 1.2× average.
- Stop: 1.5–2 ATR or back inside the channel. Target: 2R+; trail with the 10-bar low (Turtle exit).
- Invalid: close back inside the channel (false breakout / sweep).

### 5. Moving-average / price channel — Turtle System 2 (manual)
- Entry on the 55-bar breakout; stop 2 ATR; add units every 0.5 ATR; exit on 20-bar opposite breakout.
- Position sizing by ATR (risk 1 % / (2 ATR)).

### 6. Opening Range Breakout (ORB) — intraday (manual)
- Define the range of the first 15/30/60 min of the session; enter on break with volume; stop at the other side;
  target 1–2× range. Best on crypto (no session → use daily open) and index futures.

---

## B. Mean reversion / range

### 7. `rsi_mean_reversion` — RSI 30/70 in the trend direction
- Entry: RSI < 30 above EMA200 (buy dip) or RSI > 70 below EMA200 (sell rally).
- Stop: 1.5 ATR beyond the extreme. Target: EMA20 / mid-range. R:R must be ≥ 1.5.

### 8. `bollinger_reversion` — 2σ band stretch
- Entry: close outside the band with |z| > 2 and RSI extreme; confirmation = next candle closing back inside.
- Target: middle band (SMA20); stop beyond the extreme candle.

### 9. `vwap_fade` — distance from VWAP
- Entry: price ≥ 2 ATR from the 96-bar VWAP with RSI extreme → fade back toward VWAP.
- Stop: 1 ATR beyond; target VWAP.

### 10. `sr_range_touch` — range edges
- Entry: price reaches a 2+ touch support/resistance zone with a rejection candle.
- Stop: beyond the zone + 0.5 ATR; target the opposite edge of the range (≥ 2R).
- Do not trade the middle of the range.

### 11. `stoch_reversal` — stochastic cross from OB/OS
- Entry: K crosses D below 22 (long) or above 78 (short); works best at a zone. Target: midline then opposite band.

---

## C. Momentum / breakout continuation

### 12. `macd_cross` — MACD/signal cross
- Entry: MACD line crosses signal (2 bars window); stronger when the cross happens above/below zero in trend direction.

### 13. `volume_breakout` (manual: use `close > prev_high` + `vol_ratio > 2`)
- Entry: 2× volume and a close above the previous swing high. Stop: below the breakout candle.

### 14. `rsi_divergence` — divergence reversal
- Entry: bearish divergence at resistance / bullish divergence at support + reversal candle.
- Stop: beyond the divergence extreme; target the last swing / 2R.

---

## D. SMC / ICT

### 15. `smc_order_block` — order block retest
- Entry: price returns to the last opposite candle before a BOS (bullish OB for longs).
- Stop: beyond the far side of the OB. Target: prior high (BOS level) then 2R/3R.

### 16. `fvg_retest` — fair value gap fill
- Entry: price trades back into an unfilled 3-candle gap (50–100 % fill) and holds.
- Stop: beyond the gap's far edge. Target: the origin of the impulse.

### 17. `liquidity_sweep` — stop hunt / fakeout
- Entry: wick beyond a swing high/low and close back inside within 1–2 candles.
- Stop: beyond the wick + buffer. Target: opposite side of the range (min 2R).

### 18. BOS / CHoCH continuation (manual)
- BOS: close beyond the last swing high/low in a trend → trade the retest of the broken level.
- CHoCH: first break against the trend after an extended move → wait for the retest and trade the reversal with
  the HTF zone. Invalidation = reclaim of the broken level.

### 19. ICT Killzone model (manual, crypto/FX)
- Asian range → London open sweep of the range high or low → reversal toward the daily bias during NY.
- Entry after the sweep with a 15m CHoCH; stop beyond the sweep wick.

---

## E. Price action & classical

### 20. `candle_at_level` — reversal candles at zones
- Bullish engulfing / hammer / pin bar at support → long; bearish at resistance → short.
- Stop beyond the candle; target 2R / next zone.

### 21. Breakout–retest (manual)
- After a breakout, wait for the retest of the broken level, enter on the hold; stop below the retest low.

### 22. Chart patterns (manual): double top/bottom, H&S, triangles, flags
- Entry on the neckline/trendline break with volume; target = pattern height; stop = other side of the pattern.

### 23. Fibonacci pullback (`fib_pullback`)
- Uptrend pullback into the 0.382–0.618 retracement of the last leg (ideally overlapping a zone/FVG) → long.

### 24. Wyckoff spring / upthrust (manual)
- Spring: sweep of the accumulation low with immediate recovery on volume → long, stop below the spring low.
- Upthrust (UTAD): sweep above distribution highs then close back inside → short.

### 25. Harmonic patterns (manual): Gartley, Bat, Butterfly, Cypher
- Identify X-A-B-C-D; enter in the PRZ (0.786 / 0.886 / 1.27 / 1.618 retracement), stop beyond X or D,
  targets 0.382 and 0.618 of AD.

### 26. Elliott Wave (manual)
- Trade wave 3 (strongest) or wave 5 continuation; invalidation at the start of the wave; corrective ABC as counter-trend only.

---

## F. Portfolio / systematic (not single-trade)

### 27. Turtle / Donchian portfolio — many markets, fixed 1 % risk, ATR sizing, pyramid up to 4 units.

### 28. Dual momentum / trend filter (for investing) — hold if price > 200-day SMA and momentum positive, rotate to cash otherwise.

### 29. Mean-variance / risk parity — allocate by inverse volatility; rebalance monthly. Needs several assets.

### 30. Grid / DCA (range-bound or long-term accumulation)
- Grid: equal-spaced buy orders in a range with a fixed take-profit per grid; danger in a downtrend.
- DCA: fixed amount on a schedule; no stop, but a maximum allocation rule (e.g. never more than X % in one asset).

---

## G. Sentiment / event

### 31. Funding-rate squeeze (crypto)
- Extreme positive funding + rising OI + resistance = long squeeze risk → short bias; mirror for negative funding.
- Data: `crypto-markets` skill (funding rate, open interest, long/short ratio).

### 32. News / earnings drift (stocks)
- Trade after the event (gap and go / gap fade) rather than before; check the calendar first.

---

## How to combine

- A signal is strongest when 2–3 **independent** strategies agree (trend + location + trigger).
- `strategies.py` prints all firing set-ups + a consensus line. Use it as a second opinion, not as an oracle.
- For any strategy, the plan still goes through the 10-point rubric (`playbook.md`) and the capital rules
  (`capital-management.md`).
- Before trusting a strategy on the current market, backtest it: `backtest.py data.csv --strategy <name>`.
