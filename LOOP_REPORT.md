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

---

# v4.7 — Lever ablation (allowed win-rate levers, tested one by one)

**Measurement rules used in every row:** net of costs (4 bps fee + 2 bps slip/side); win = r > +0.10R,
loss = r < −0.10R, scratch = |r| ≤ 0.10R (the three are listed separately); reference
`E = p·RR − (1−p) − cost`; RR shown per pool; selection only on the 14 in-sample symbols (OOS locked symbols
AVAXUSDT/LINKUSDT/DOGEUSDT); folds are 5 chronological in-sample folds and are INVALID when any fold has < 200 trades.

**Baseline (iteration 0, `edge_pro`, RR 2.0, pool `pool_v47.json`):**
n = 1,856 · win 46.82 % · loss 52.69 % · scratch 0.48 % · mean R **+0.352** · min-fold win 34.49 % /
min-fold mean R −0.0234 · OOS 54.82 % / +0.6053 · 2× costs 46.77 % / +0.3321 · leave-top-2-out 2× 46.93 % / +0.3335.
A = false, B = false.

| Lever | Hypothesis | Variant tested | n | win % | loss % | scratch % | mean R | min-fold win % | min-fold mean R | OOS win % / mean R | 2× cost win % / mean R | LTO 2× win % / mean R | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | multi-condition regime filter (ADX ≥ 30 + EMA200 slope > 0 + ATR mid-band) removes regime noise | slope + ATR 1–6 % | 762 | 37.53 | 62.07 | 0.39 | +0.078 | invalid (<200/fold) | — | 50.35 / +0.4764 | 37.53 / +0.0480 | 38.60 / +0.0784 | rejected — edge collapses |
| 1 |  | slope only | 1,620 | 44.94 | 54.51 | 0.56 | +0.299 | 28.46 | −0.1612 | 52.38 / +0.5389 | 44.88 / +0.2808 | 44.03 / +0.2553 | rejected — worse than baseline |
| 2 | 4h signals aligned with the 1d EMA200 direction are higher quality | edge_pro + htf_align | 1,588 | 46.35 | 53.09 | 0.57 | +0.336 | 31.05 | −0.0968 | 53.76 / +0.5792 | 46.28 / +0.3197 | 46.17 / +0.3127 | rejected — slightly worse |
| 2 |  | 4h only + htf vs 4h only | 14,135 vs 14,403 | 35.17 vs 35.44 | 63.99 vs 63.74 | 0.84 vs 0.83 | +0.015 vs +0.023 | 27.02 vs 28.16 | −0.2088 vs −0.1744 | 39.07 / +0.1054 vs 39.70 / +0.1244 | 35.12 / +0.0021 | 35.55 / +0.0160 | rejected — no gain |
| 3 | passive limit entry (pullback 0.2 ATR, 3-bar wait; unfilled = no trade) gives better fills | edge_pro on limit pool (196,663 trades built vs 235,828; 16.6 % unfilled) | 1,510 | 45.63 | 53.84 | 0.53 | +0.329 | 30.34 | −0.0741 | 52.38 / +0.5416 | 45.63 / +0.3099 | 45.43 / +0.3010 | rejected — fewer trades, slightly lower edge |
| 4 | ≥ 2 independent strategies agreeing reduces noise | (v4.6 iter 1) consensus ≥ 2 + EMA200 | 83,145 | 34.71 | — | — | −0.016 | 32.2 | −0.104 | — | — | — | rejected (v4.6) |
| 5 | partial exit: half at +1R, rest to break-even/target lifts win rate | edge_pro + partial exit | 1,856 | **59.48** | 40.36 | 0.16 | +0.237 | 47.74 | −0.0299 | 65.18 / +0.4525 | 59.43 / +0.2176 | 59.48 / +0.2157 | win +12.7 pp, **mean R −0.115** → rejected (higher win ≠ higher expectancy) |
| 5 |  | edge_pro + BE/trail 1 ATR after +1R | 1,856 | 59.97 | 39.87 | 0.16 | +0.230 | 48.08 | −0.0352 | 65.65 / +0.3804 | 59.91 / +0.2061 | 60.01 / +0.1928 | rejected — same trade-off |
| 6 | weekday filter (avoid weekends / Mondays) | Mon–Fri | 1,347 | 45.88 | 53.75 | 0.37 | +0.336 | 30.92 | −0.1184 | 56.05 / +0.6495 | 45.81 / +0.3157 | 45.16 / +0.2971 | rejected — no gain |
| 6 |  | Tue–Fri | 1,071 | 47.81 | 51.73 | 0.47 | +0.398 | invalid (<200/fold) | — | 58.09 / +0.7153 | 47.71 / +0.3780 | 48.34 / +0.4032 | local edge, sample too small → rejected |
| 7 | correlation filter: one trade per tf/side/date (highest ADX) when several coins signal together | edge_pro + dedupe/day | 732 | 36.89 | 62.84 | 0.27 | +0.074 | invalid (<200/fold) | — | 40.12 / +0.2035 | 36.75 / +0.0576 | 33.08 / −0.0557 | rejected |
| 7 |  | all strategies, ADX ≥ 20, dedupe/day | 6,085 | 33.80 | 65.83 | 0.36 | −0.021 | 29.75 | −0.1263 | 36.73 / +0.0546 | 33.74 / −0.0423 | 34.59 / −0.0102 | rejected |
| 8 | lower RR only if net expectancy stays positive | RR 1.0 + edge_pro | 1,856 | 59.48 | 40.36 | 0.16 | +0.173 | 47.74 | −0.0788 | 65.18 / +0.2912 | 59.43 / +0.1533 | 59.48 / +0.1514 | rejected — mean R drops vs RR 2 |
| 8 |  | RR 0.5 + edge_pro | 1,856 | **71.28** | 28.66 | 0.05 | +0.051 | **64.46** | −0.0666 | 76.24 / +0.1282 | 71.23 / +0.0313 | 70.63 / +0.0197 | **closest to A** — fails min-fold (64.46 < 70), 3/5 folds have mean R ≤ 0, edge only +4 pp above the 66.7 % breakeven → rejected |
| C1 | combination: partial exit + Tue–Fri | | 1,071 | 60.50 | 39.50 | 0.00 | +0.267 | invalid (<200/fold) | — | 65.98 / +0.4994 | 60.41 / +0.2472 | 60.51 / +0.2764 | rejected (sample too small) |
| C2 | combination: partial exit + EMA200 slope | | 1,620 | 58.15 | 41.67 | 0.19 | +0.206 | 46.25 | −0.1011 | 63.59 / +0.4104 | 58.09 / +0.1880 | 56.82 / +0.1633 | rejected |

### Lever conclusions (v4.7)

* **No lever or combination reached condition A or B.** Best worst-fold win rate: 48.08 % (BE/trail) vs the
  70 % requirement; best worst-fold mean R: −0.0234 (baseline) vs the 1.0 requirement.
* **Win-rate lift ≠ edge.** Partial exits / break-even trailing raise win rate by ~13 pp (46.8 → 59.5–60.0 %)
  but cut mean R from +0.352 to +0.23; RR 0.5 lifts win rate to 71.3 % but the edge shrinks to +0.051
  (only ~4 pp above the 66.7 % breakeven, and three of five folds are ≤ 0).
* **Filters that raise expectancy slightly (Tue–Fri +0.398, slope +0.299) shrink the sample below the 200-trade
  per-fold validity floor** — local edges, not usable as proven improvements.
* **Limit entry (lever 3) does not improve expectancy on this data** (16.6 % unfilled, mean R 0.329 vs 0.352).
* **Baseline `edge_pro` (RR 2.0, EMA200 + ADX ≥ 30) remains the best expectancy configuration**:
  +0.352 R/trade overall, OOS +0.605 R, 2× costs +0.332 R, leave-top-2-out +0.334 R.
* What would be needed for A/B: a different information source (order-flow, funding/OI, options skew) or
  a much larger sample per fold; candle-only OHLCV 1d/4h does not contain a 70 %-win, RR-2 signal.
