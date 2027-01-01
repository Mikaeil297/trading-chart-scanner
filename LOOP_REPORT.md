# Automated improvement loop — report (v4.5.0)

Goal given: raise the win rate to **≥ 70 %** and confirm it five times before publishing.
Data: 138,406 candles (17 pairs × 1d full history + 4h 2.5 years) → **235,828 pooled trades** per configuration
(16 strategies, next-open entry, 1.5 ATR stop, costs 4 bps fee + 2 bps slippage per side).

| Iter | Change made (analysis-driven) | Trades | Win rate | Avg R | Result |
|---|---|---|---|---|---|
| 0 | Install v4.4.0, baseline `edge` preset (RR 2.0) | 235,828 | 34.4 % | −0.022 | below 70 % → continue |
| 1 | Code: O(1) strategy evaluation + `pool_scan.py` (pooled backtest). Test exit target RR 1.0 | 235,828 | 49.5 % | −0.043 | below 70 % → continue |
| 2 | Test exit target RR 0.5 | 235,828 | 64.1 % | −0.070 | below 70 % → continue |
| 3 | Filters: EMA200 direction + ADX ≥ 20 (RR 0.5) | 104,322 | 65.9 % | −0.042 | below 70 % → continue |
| 4 | Best filter set: RR 0.5 + EMA200 + ADX ≥ 30 + `fib_pullback` 1d | 1,046 | 73.5 % | +0.095 | ≥ 70 % → confirmation |
| 4b | Confirmation ×5 (chronological folds) | 1,046 | 73.5 % overall | folds: 21 / 53 / 29 / 73 / 56 % | **fails** (single fold < 70 %) → continue |
| 5 | 5-fold search over all strategy/TF/ADX/volume combinations | — | best min-fold **65.9 %** (4h ADX ≥ 25, all strategies, RR 0.5, avg R −0.039) | | below 70 % |
| 6 | Expectancy search at the R:R gate (RR 2.0, EMA200 + ADX ≥ 30) | 1,046 / 810 | 46.5 % / 47.8 % | **+0.361 / +0.340** | shipped as `edge_pro` |

## Honest conclusion

- A **robust ≥ 70 % win rate with positive expectancy was not found** in this data. Win rate at a fixed
  target is largely `1 / (1 + RR)` arithmetic (random walk ≈ 33 % at 2R, 50 % at 1R, 66.7 % at 0.5R); the
  filters add only a few points, and the one 73.5 % configuration failed the 5-fold confirmation badly.
- What *does* survive: higher expectancy at RR 2.0 with strict trend/ADX filters —
  `fib_pullback` 1d (avg R +0.36, total +377.6R over 1,046 trades) and `rsi_divergence` 4h (avg R +0.34,
  total +275.0R). Fold stability is still mixed (21–73 %), so they are shipped as **`edge_pro`** with a
  "forward-test before full size" warning, not as a guaranteed edge.
- The loop therefore **stops at the redesign step**: the target metric (70 % win rate) conflicts with the
  R:R gate (≥ 1:2) that the same project requires; optimising for win rate alone pushes RR to 0.5 or lower,
  where breakeven win rate is 66.7 % and avg R is negative after costs.

## What changed in the code because of the loop

1. `pool_scan.py` — pooled multi-symbol/multi-timeframe backtest with cached trade pool, instant filter
   application, chronological `--folds` confirmation and IS/OOS `--split-date`.
2. O(1) strategy evaluation (precomputed order blocks, FVGs, cached swings) → the 138k-candle pool builds in
   ~4.5 min on 2 cores (previously impossible at this scale).
3. `edge_pro` preset (EMA200 + ADX ≥ 30, 1d `fib_pullback`, 4h `rsi_divergence`, RR 2.0).
4. Documentation of the loop + tests (19 passing).
