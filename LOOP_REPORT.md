# Automated improvement loop — full report

Goal (v4.6 loop): reach **one** of two proven stop conditions on 138,406 candles (17 pairs; 1d full history +
4h 2.5 years → 235,828 pooled trades per configuration, next-open entry, 1.5 ATR stop, 4 bps fee + 2 bps
slippage per side):

* **Condition A** — net win rate ≥ 70 % in every one of 5 chronological walk-forward folds (each ≥ 200 trades),
  in the locked OOS set, at 2× costs and after leave-top-2-symbols-out, with positive mean R.
* **Condition B** — RR ≥ 2, net mean R ≥ 1.0 in every fold / OOS / 2× costs / leave-top-2-out.

## Locked OOS (set before any v4.6 hypothesis was tested)

`configs/loop_oos_lock.json`: OOS = **AVAXUSDT, LINKUSDT, DOGEUSDT** (entire symbols, never used in filter /
parameter selection). In-sample = the other 14 symbols, split in 5 chronological folds.
*Disclosure:* aggregate all-symbol statistics were already seen in the v4.5 loop; the per-symbol holdout is new
and was locked before the v4.6 hypotheses.

## Results — v4.6 loop iterations

### Iteration 0 — baseline `edge_pro` (RR 2.0, 1× costs)

| Layer | n | win % | mean R | median R | PF | MaxDD | lose streak | Sharpe | Sortino | total R |
|---|---|---|---|---|---|---|---|---|---|---|
| overall | 1,856 | 47.04 | +0.3516 | −1.0030 | 1.665 | 74.9R | 37 | 0.241 | 2.772 | +652.6 |
| costs 2× | 1,856 | 47.04 | +0.3321 | −1.0063 | 1.615 | 78.8R | 37 | 0.228 | 2.519 | +616.4 |
| costs 3× | 1,856 | 47.04 | +0.3126 | −1.0096 | 1.568 | 82.7R | 37 | 0.214 | 2.258 | +580.2 |
| OOS (locked) | 425 | 55.06 | +0.6053 | +1.9580 | 2.347 | 39.7R | 35 | 0.413 | 6.184 | +257.2 |
| leave-top-2-out (drop DOGE, XRP) | 1,498 | 47.26 | +0.3545 | −1.0040 | 1.674 | 53.6R | 30 | 0.243 | 2.580 | +531.1 |
| leave-top-2-out, 2× costs | 1,498 | 47.26 | +0.3335 | −1.0077 | 1.620 | 58.4R | 30 | 0.229 | 2.336 | +499.6 |

5 IS folds (n = 286/286/286/286/287):

| fold | win % | mean R |
|---|---|---|
| 1 | 35.66 | +0.0590 |
| 2 | 37.41 | +0.0819 |
| 3 | 56.99 | +0.5809 |
| 4 | 58.74 | +0.6842 |
| 5 | 34.49 | −0.0234 |
| **min** | **34.49** | **−0.0234** |

Concentration: top-2 symbols 19.3 % (ok). **A = false, B = false** → continue.

### Iteration 1 — hypothesis: multi-strategy consensus reduces single-strategy noise

*Hypothesis:* requiring ≥ 2 independent strategies to fire in the same direction on the same bar removes
one-strategy noise, lifting win rate and worst-fold mean R.
*Test (IS folds, selection on IS only; 4 combinations, total tested so far ≈ 10):*

| variant | n | win % | mean R | min-fold win % | min-fold mean R |
|---|---|---|---|---|---|
| consensus ≥2 + EMA200 | 83,145 | 34.71 | −0.016 | 32.2 | −0.104 |
| consensus ≥2 + EMA200 + ADX ≥ 25 | 47,665 | 34.75 | −0.022 | 29.4 | −0.192 |
| consensus ≥2 + EMA200 + ADX ≥ 30 | 29,479 | 35.85 | +0.002 | 27.8 | −0.240 |
| consensus ≥3 + EMA200 | 34,967 | 34.91 | −0.010 | 32.2 | −0.096 |
| edge_pro + consensus ≥2 | 1,281 | — | — | invalid folds (<200 trades/fold) | — |

**Rejected** — consensus dilutes the edge (mean R falls to ~0, worst fold worsens). No code change kept.

### Iteration 2 — hypothesis: trailing stop (break-even + 1 ATR after +1R) improves RR-2 outcomes

*Hypothesis:* moving the stop to break-even after +1R and trailing 1 ATR turns full −1R losers into scratch
exits and lets winners run, raising win rate/mean R at RR 2.0.
*Code review finding & fix:* stop exits were recorded as exactly −1R even when the stop had been trailed — the
result is now `(stop − entry)/distance − cost` (fixed in `pool_scan.py` and `backtest_pro.py`).
*Test (`pool_scan --trail-after-r 1.0 --trail-atr 1.0`, rr 2.0; 34 files, 235,828 trades):*

| Selection | n | win % | mean R | median R | PF | MaxDD | streak | Sharpe | Sortino | total R |
|---|---|---|---|---|---|---|---|---|---|---|
| all strategies (trail) | 235,828 | 49.79 | −0.0088 | −0.4615 | 0.983 | 2,799.2R | 48 | −0.008 | −0.142 | −2,072.3 |
| **edge_pro + trail** | **1,856** | **60.08** | **+0.2303** | +0.4795 | 1.571 | 60.1R | 22 | 0.206 | 2.647 | +427.4 |
| edge_pro + trail, 2× costs | 1,856 | 60.08 | +0.2061 | +0.4452 | 1.500 | 63.4R | 22 | 0.184 | 2.212 | +382.4 |
| edge_pro + trail, OOS | 425 | 65.65 | +0.3804 | +0.5920 | 2.101 | 31.0R | 22 | 0.341 | 5.801 | +161.7 |
| edge_pro + trail, leave-top-2-out | 1,498 | 60.21 | +0.2192 | +0.4545 | 1.545 | 42.0R | 22 | 0.198 | 2.396 | +328.4 |

5 IS folds of edge_pro + trail (n = 286/286/286/286/287):

| fold | win % | mean R |
|---|---|---|
| 1 | 50.00 | +0.0641 |
| 2 | 53.85 | +0.0105 |
| 3 | 64.34 | +0.2123 |
| 4 | 75.87 | +0.6777 |
| 5 | 48.08 | −0.0352 |
| **min** | **48.08** | **−0.0352** |

**Rejected** by the loop rule: win rate rises 47.0 % → 60.1 %, but mean R falls +0.3516 → +0.2303; the folds
still fail 70 % (min 35.9 %) and mean R ≥ 1. Trailing code path fixed (bug) is kept; no preset change.

## Status after 3 iterations

**Neither condition A nor B is met.** Tested combinations so far: ≈ 15 filter/structural variants on the
235,828-trade pool (+ earlier v4.5 loop ≈ 40). Best numbers reached:

| Metric | Required (A or B) | Best observed |
|---|---|---|
| min-fold win % (5 folds, ≥200 each) | ≥ 70 % | 48.08 % (edge_pro + trail) / 34.49 % (edge_pro) |
| OOS win % | ≥ 70 % | 65.65 % |
| win % at 2× costs | ≥ 70 % | 60.08 % |
| mean R (any layer) | ≥ 1.0 (B) / > 0 (A) | +0.6053 (OOS, edge_pro) |
| min-fold mean R | ≥ 1.0 | −0.0234 |

## Quantitative proof of the ceiling

1. For a fixed R-multiple target, `mean R = (1 + RR)·w − 1 − c`. With RR = 2 and cost drag c ≈ 0.031R
   (measured: 0.3516 → 0.3321 at 2×) this gives:
   * mean R ≥ 1.0 (condition B) ⇒ w ≥ (2 + c)/3 ≈ **67.7 %** in *every* fold;
   * so condition B is arithmetically as hard as condition A (≈ 70 % win rate everywhere).
2. The pool's win rate at RR 2 is 34–48 % without trailing and 60 % with trailing; the IS-fold worst window is
   34.5–48.1 %. To hit 70 % in the worst of 5 folds the fold-level edge would have to be ≈ +1.1R/trade — roughly
   3× the best edge found (mean R ≈ +0.35 overall, +0.60 OOS in a single symbol subset).
3. Earlier v4.5 sweep over RR ∈ {2.0, 1.0, 0.5}: win rate rises only as `1/(1+RR)` predicts (34 % → 49.5 % →
   64 %) and mean R turns negative as RR shrinks — win-rate targets and positive-expectancy targets pull in
   opposite directions below ~RR 1.5.
4. Leave-top-2-out, cost-2× and OOS checks all pass **for the edge itself** (mean R stays positive: +0.33 at
   2×, +0.35 leave-top-2-out, +0.61 OOS) — the *expectancy* is relatively robust, the *70 % win rate* is not.

## What would be needed to reach A or B

* A genuinely different information source (order-flow/tick delta, funding/OI, options skew, cross-sectional
  momentum on a broad universe) — candle-only OHLCV at 1d/4h has no 70 %-win-at-RR2 signal at this sample size.
* Longer history (10+ years / more symbols) to give every fold ≥ 200 trades after filtering to high-conviction
  regimes; our 1d folds of the best filtered configs have only ~286 trades and vary 35–77 % fold to fold.
* Or a change of the objective: the system's real strength is expectancy at RR 2 (`edge_pro`: mean R +0.35,
  OOS +0.61, 2× costs +0.33); the loop rules correctly forbid trading that for a higher win rate.

## Loop artefacts

* `scripts/loop_eval.py` — multi-layer evaluator + condition A/B checker (overall, 5 folds, locked OOS,
  1×/2×/3× costs, leave-top-2-out, concentration, warning when >50 % of trades sit in ≤ 2 symbols).
* `configs/loop_oos_lock.json` — locked OOS symbol set.
* `scripts/pool_scan.py` — pooled backtester (`--trail-after-r/--trail-atr` added in v4.6).
* Fix: trailing-stop exit result now `(stop − entry)/distance − cost` (was −1R) in `pool_scan.py` and
  `backtest_pro.py`.
* Tests: 21 passing (`loop_eval` condition tests added).
