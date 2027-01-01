# Changelog

All notable changes to **trading-chart-scanner** are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) · [Semantic Versioning](https://semver.org/).

## [4.7.0] — 2027-01-01

### Added — win-rate lever ablation (8 levers, one by one + combinations)
- `pool_scan.py`: new per-trade features `ema200_slope` (20-bar % slope), `htf_up` (1d EMA200 direction for 4h
  signals), `weekday`; new entry mode `--entry-mode limit --limit-offset-atr 0.2 --limit-wait 3`; new exit mode
  `--exit-mode partial` (half at +1R, rest to break-even/target); new filter keys `ema200_slope`, `htf_align`,
  `weekdays`.
- `loop_eval.py`: three-way outcome breakdown (win r > +0.10R / loss r < −0.10R / scratch |r| ≤ 0.10R) in every
  metrics row, fold line and report.
- Lever ablation results (baseline edge_pro 46.82 % win / 52.69 % loss / 0.48 % scratch / mean R +0.352):
  * L1 multi-condition regime (slope + ATR band): rejected (+0.078R, folds invalid)
  * L2 HTF 1d alignment: rejected (+0.336R, min-fold 31.05 %)
  * L3 limit entry: rejected (+0.329R, 1,510 trades)
  * L4 consensus ≥ 2: rejected (v4.6)
  * L5 partial exit: win 59.48 % but mean R +0.237 (win ↑, expectancy ↓) → rejected
  * L6 weekday: Tue–Fri +0.398R but folds invalid (<200 trades) → local edge, rejected
  * L7 correlation dedupe/day: rejected (+0.074R)
  * L8 RR 0.5: win 71.28 %, mean R +0.051, min-fold win 64.46 % → closest to A, fails fold gate; rejected
  * Combinations (partial + Tue–Fri, partial + slope): rejected
- **Neither condition A nor B reached**; full ablation tables in `LOOP_REPORT.md` (v4.7 section).
- Tests: 24 passing (new filter keys, three-way breakdown, limit/partial builders).

## [4.6.0] — 2027-01-01

### Added — loop evaluation toolkit + v4.6 loop results (conditions A/B not met)
- `loop_eval.py`: multi-layer evaluator — overall metrics (win %, mean/median R, PF, MaxDD, losing streak,
  Sharpe/Sortino), 5 chronological walk-forward folds (valid only if n ≥ 200), locked OOS symbols, 1×/2×/3×
  cost sensitivity (cost recomputed per trade from entry/stop distance), leave-top-2-out, concentration report
  (warns when > 50 % of trades sit in ≤ 2 symbols) and automatic stop-condition checker (A: win ≥ 70 %;
  B: RR ≥ 2 with mean R ≥ 1.0).
- `configs/loop_oos_lock.json`: OOS locked before testing — AVAXUSDT, LINKUSDT, DOGEUSDT.
- `pool_scan.py --trail-after-r / --trail-atr`: trailing-stop simulation in the pooled backtester.
- Bug fix: trailing-stop exits were booked as −1R; now `(stop − entry)/distance − cost` (also in `backtest_pro.py`).
- v4.6 loop (3 iterations): baseline edge_pro 47.04 % win / +0.3516R; consensus hypothesis rejected (dilutes
  edge); trailing hypothesis: win 60.08 % but mean R +0.2303 (falling) and min-fold 35.9 % → rejected.
  **Neither condition A nor B met** — quantitative ceiling proof in `LOOP_REPORT.md`.
- Tests: 21 passing.

## [4.5.0] — 2026-12-31

### Added — pooled backtest tool + loop findings
- `pool_scan.py`: pooled multi-symbol / multi-timeframe backtest. Builds a trade pool once (every firing
  strategy signal, next-open entry, ATR stop, R target, costs) with filter features (ADX, RSI, EMA200 side,
  ATR %, volume ratio, distribution to EMA20) and then applies any filter combination instantly
  (`--filter`, `--folds` chronological confirmation, `--split-date` IS/OOS, `--workers`).
- O(1) strategy evaluation: order blocks / FVGs / S-R zones are precomputed once per series
  (`_precompute_obs`, `_precompute_fvg`, cached swings) — full 5,480-bar series × 16 strategies now runs
  ~22 s instead of minutes; the 34-file (138k candles) pool builds in ~4.5 min on 2 cores.
- New `edge_pro` preset: 1d `fib_pullback` + 4h `rsi_divergence` with EMA200 + ADX ≥ 30, RR 2.0
  (best expectancy combinations from a 236k-trade pooled study: avg R +0.36 / +0.34, total +377.6R / +275.0R).
- Documented loop outcome in `references/edge-preset.md`: a robust ≥ 70 % win rate with positive expectancy
  was not found (RR 2 → 34-48 %, RR 1 → ~50 %, RR 0.5 → ~66 %, best 5-fold min 65.9 %). Win rate is mostly
  1/(1+RR) arithmetic; prioritise expectancy + the R:R gate.

## [4.4.0] — 2026-12-31

### Added — the `edge` preset and Monte-Carlo account simulation (from the 109k-trade study)
- `preset.py`: preset registry with `edge` — EMA200 direction filter, ADX ≥ 20 gate, per-timeframe strategy
  whitelist (1d: rsi_mean_reversion, trend_pullback_ema20, donchian_breakout, ma_ribbon_pullback, smc_order_block;
  4h: rsi_mean_reversion; 1h: off), excluded debate winner `mean_reversion`, required 4-agent verdict,
  min score 6.5, risk 0.5 %.
- `strategies.py`: `--preset edge`, `--direction-filter ema200` (blocked signals show `preset:` reasons).
- `agents.py`: `--preset edge` — excluded winner or EMA200 conflict → NEUTRAL (`preset_reason`).
- `backtest_pro.py`: `--preset`, `--timeframe`, `--direction-filter ema200`, `--trail-after-r` + `--trail-atr`
  (break-even + ATR trailing after 1R).
- `bot.py`: `"preset": "edge"` in config → whitelist, EMA200 direction, ADX gate, requires the 4-agent verdict.
- `mc_accounts.py`: 5,000-account Monte Carlo (trades sampled with replacement, compounded at risk %) →
  `*_mc_results.csv`, `*_equity_hist.png`, `*_equity_curve.png`, `*_report.html`.
- `references/edge-preset.md` — evidence table, preset rules, validation checklist.
- Tests: 18 passing (preset filters + Monte-Carlo accounts).

## [4.3.0] — 2026-12-31

### Added — cost-aware & regime-aware analysis
- **Market-regime filter** (`strategies.py`): every built-in strategy has a regime tag (`trend` needs ADX ≥ 20,
  `range` needs ADX < 20, `any` always). `evaluate_all` / CLI / `backtest_pro.py` skip strategies in the wrong
  regime (reason "regime mismatch"); flags `--no-regime-filter`, `--adx-trend N`.
- **Cost report** (`backtest_pro.py --cost-report`): same trades with vs without costs → cost drag per trade in R.
- **Limit entries** (`--entry-mode limit --limit-bps 10 --limit-wait 2`): passive limit order instead of next-open.
- New strategy templates: `strategies/trend_pullback_4h.json` + `strategies/trend_pullback_4h_opt.json`
  (placeholders ready for `optimize.py`; 4h trend pullback with ADX/RSI filters, ATR stop, 2R target).
- `bot.py` / config example: `min_score` default raised to 6.5 (only higher-quality signals).
- Docs: regime filter + cost report + "how much data" guidance in `references/backtest.md` and `SKILL.md`.
- Performance: `strategies.V_at` is now O(1) per bar (cached swing lists, no slicing) — `optimize.py` over 6 600 4h bars runs in ~3 s.

## [4.2.0] — 2026-12-31

### Changed — higher R:R by design (R:R gate)
- `scan.py` trade plan rebuilt: entry sits 35 % inside the zone from the proximal edge (better price, smaller
  risk), and the first target is the first opposing zone that is **at least `--min-rr` (default 2.0R) away**.
  A nearer opposing zone that would cap the trade below the gate now sets `status = POOR R:R` and blocks the
  trade instead of emitting a ~1:1 setup. New fields: `plan.rr1`, `plan.pass_rr`, `plan.min_rr`, `plan.rr_note`,
  `rr_check`, CLI `--min-rr`.
- `agents.py`: R:R quality gate in `check_plan` (plan with first target < 1.5R is rejected) and a judge bonus
  for clean R:R (≥ 2R: +0.5; < 1.5R: −1.0). Fallback targets moved to 2.0R / 3.2R.
- Defaults raised: `bot.py` `min_rr` 2.0, `rr_target` 2.5; `backtest.py`, `backtest_pro.py`, `optimize.py`
  default `--rr` 2.0; example strategies target 2.0R / 3.5R.
- Docs (SKILL.md, playbook, capital management, risk, user strategies) updated to the 2R rule.

## [4.1.0] — 2026-12-31

### Added — learning loop
- `feedback.py`: stop-loss post-mortems (ask the user **why** the stop hit), user-fault reasons written
  into the journal, analysis-fault lessons (`lessons.json` / `lessons.md`), user mistake profile,
  practice on old data (`train`) after the user's permission, calibrated agent weights (`agent_weights.json`).
- Frozen decision log (`decisions.jsonl`) — past decisions are never rewritten after the outcome is known.
- `references/learning-loop.md`, SKILL step 9b.

## [4.0.0] — 2026-12-31

### Added — 4-agent debate and the professional toolkit
- `agents.py`: four analyst personas (trend & momentum, SMC structure, mean reversion, volume & risk),
  cross-examination with penalties, judge scoring, "conflict → NEUTRAL" rule; LLM sub-agent prompt pack + `vote`.
- `backtest_pro.py`: next-open entries, costs, full metric set (Sharpe, Sortino, Calmar, SQN, MAE/MFE),
  walk-forward folds, Monte Carlo. `optimize.py`: parameter lab with IS/OOS split and sensitivity.
- `portfolio.py`: correlation matrix, risk-parity weights, historical VaR / ES, stress tests.
- `risk_engine.py`: daily/weekly loss locks, overtrading and revenge-trade detection, drawdown ladder, kill switch.
- `report.py` (HTML dashboard), `notify.py` (Telegram / Discord / Slack / email).
- `patterns.py` (zigzag, harmonics, chart patterns, Elliott/Wyckoff read), `mtf.py` (multi-timeframe),
  `orderflow.py` (delta/CVD, session VWAP), `marketdata.py` (funding, OI, long/short, Fear & Greed, options IV).
- `datastore.py` (SQLite candle cache), `validate_data.py` (data hygiene), `tests/test_core.py`, `Dockerfile`.

## [3.0.0] — 2026-12-31

### Added — connections and automation
- `broker.py` (paper broker + MetaTrader 5), `mt5_bridge.py` (MT5 candles → CSV).
- `tv_webhook.py` (TradingView alert receiver → orders), `tv_data.py` (TradingView candles),
  `pine/tradingview_alert.pine`, optional Telegram notifications.
- `bot.py`: risk-guarded auto-trader (dry-run → paper → MT5), break-even, ATR trailing, time stop,
  daily loss limit, journal + log.

## [2.0.0] — 2026-12-31

### Added
- 17 analysis styles (`references/analysis-styles.md`), 30-strategy catalogue (`references/strategies.md`).
- `strategies.py` (16 built-in strategies + user JSON strategies + consensus), `backtest.py`.
- `capital.py` (position size, Kelly, risk of ruin, drawdown recovery, portfolio heat).
- User-defined strategies (`references/user-strategies.md`), `extras.py` (VWAP, volume profile, Fibonacci,
  divergence, candlestick patterns, Donchian, z-score).

## [1.0.0] — 2026-12-31

### Added
- Initial release: `scan.py` (indicators, S/R zones, FVG, order blocks, 10-point score, trade plan),
  `draw_zones.py` (chart annotation), `journal.py`, references (playbook, drawing, risk, indicators).
