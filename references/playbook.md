# Playbook — setups, scoring, filters

## 1. The 10-point confluence score

Score the LONG side and the SHORT side separately with the same table. A side needs **≥ 5/10** and must beat the other side by **≥ 1.5** to be a valid bias.

| # | Factor | Points | LONG condition | SHORT condition |
|---|---|---|---|---|
| 1 | Trend (EMA stack) | +2 | EMA20 > EMA50 > EMA200 (or EMA20 > EMA50 if < 200 candles) | EMA20 < EMA50 < EMA200 |
| 2 | Market structure | +2 | Higher highs and higher lows (HH/HL) | Lower highs and lower lows (LH/LL) |
| 3 | Location | +2 | Price inside / at a tested support or demand zone | Price inside / at a tested resistance or supply zone |
| 4 | RSI(14) | +1 | 45–70 (momentum with room); −1 if > 75 | 30–55; −1 if < 25 |
| 5 | MACD histogram | +1 | Above zero and rising | Below zero and falling |
| 6 | ADX(14) + DI | +1 | ADX ≥ 20 and +DI > −DI | ADX ≥ 20 and −DI > +DI |
| 7 | Volume | +1 | Last candle volume ≥ 1.3× the 20-bar average in the direction of the trade | same, on the short side |
| 8 | Imbalance / OB confluence | +1 | Price inside a bullish FVG or bullish order block | Price inside a bearish FVG or order block |

Rules of thumb:
- 7–10 = strong (A setup), 5–6.9 = acceptable (B setup, smaller size), < 5 = no trade.
- Range market (ADX < 18, EMA20/50 flat): only trade the edges of the range, expect less; bias stays NEUTRAL in the middle.
- If the score is driven mostly by location (mean reversion) against a strong trend (ADX > 30 and EMA stack opposite) → reduce size or skip; counter-trend trades need a clear rejection candle.

## 2. Setup types (what a good one looks like)

1. **Trend pullback** — trend up (EMA20>50), price pulls back to EMA20/50 or a demand zone, holds (wick/rejection), RSI cools to 40–55 without going oversold, then a bullish close. Entry on the zone, stop below the zone.
2. **Breakout + retest** — range or swing high broken with volume ≥ 1.5× average; price returns to the broken level (now support) and holds. Do not buy the first breakout candle far from the level.
3. **S/R reversal (range edges)** — price at a 2+ touch zone at the edge of a range, with rejection candle, RSI divergence or double top/bottom. Counter-trend relative to the higher timeframe → small size.
4. **Supply/demand (order block) retest** — impulse away from a base, price returns to the last opposite candle before the impulse; entry at the proximal edge of the OB, stop beyond its far edge.
5. **FVG fill** — 3-candle imbalance; price returns to fill 50–100% of the gap and resumes; stop beyond the gap's far edge.
6. **Liquidity sweep / fakeout** — wick beyond a clear high/low then a close back inside within 1–2 candles; trade back toward the range. Needs fast invalidation (stop beyond the wick).

## 3. Confirmation checklist (say "confirmed" only if true)

- Candle **closed** at/inside the zone in the trade direction (not just a wick).
- Lower timeframe (15m/5m) shows a shift: break of the last minor swing, engulfing candle, or reclaim of the zone.
- Volume on the confirming candle ≥ average.
- No immediate opposing zone within 1R (a target closer than 1R kills the trade).

## 4. No-trade filters (any one is enough to stand aside)

- Score < 5 or opposing scores closer than 1.5.
- R:R to the first target < 1:2 (the R:R gate; override only with `scan.py --min-rr`).
- Price in the middle of a range / between two zones.
- ADX < 18 with flat EMA20/50 (chop).
- Big economic event (CPI, FOMC, NFP, earnings) within the trade's expected holding time.
- Daily/weekly level directly in front of the trade (less than 1R away).
- The stop would be wider than ~3× ATR (risk too large for the structure).
- Data unclear: missing price axis, too few candles (< 60), incomplete chart.

## 5. Multi-timeframe

1. **HTF (1D/4H)**: direction and major zones. Bias follows the HTF unless there is a clear HTF reversal pattern.
2. **MTF (1H/15m)**: the setup itself (pullback, breakout-retest).
3. **LTF (5m/1m)**: entry trigger and tight stop.
If HTF and MTF disagree → either wait, or take only a scalp with half size and a tight invalidation.
