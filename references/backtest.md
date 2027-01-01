# Professional backtest, walk-forward and optimisation

## `backtest_pro.py` — realistic single-strategy backtest

```bash
python3 scripts/backtest_pro.py data.csv --strategy ema_cross_trend --rr 1.5
python3 scripts/backtest_pro.py data.csv --user strategies/my_pullback_v1.json
python3 scripts/backtest_pro.py data.csv --strategy donchian_breakout --folds 4 --mc 2000 --dd-limit 20
python3 scripts/backtest_pro.py data.csv --strategy ema_cross_trend --json
```

What it models:
- entry at the **next bar open** (no look-ahead), conservative stop-first if a bar touches stop and target;
- costs: `--fee-bps`, `--slip-bps`, `--spread-bps` per side, deducted in R;
- fixed-fractional compounding (`--risk-pct`, default 1 %);
- time stop `--max-bars`.

Metrics (`--json` → `stats`):

| Metric | Meaning |
|---|---|
| `trades`, `win_rate` | sample size and hit rate |
| `avg_r` / `expectancy_r` | average R per trade — the core edge number |
| `avg_win_r`, `avg_loss_r`, `payoff` | reward vs risk behaviour |
| `profit_factor` | gross wins / gross losses (>1.5 healthy) |
| `total_r`, `total_return_pct` | result in R and compounded % |
| `max_dd_r`, `max_dd_pct` | worst peak-to-trough |
| `sharpe_per_trade`, `sortino_per_trade` | mean/std of trade R (downside only for Sortino) |
| `calmar` | total return / max DD |
| `sqn` | System Quality Number (√n × mean/std) — >2 good, >3 excellent |
| `exposure_pct` | % of bars in a trade |
| `avg_mae_r` / `avg_mfe_r` | average adverse / favourable excursion — shows how much heat trades take and how far they run (for stop/target tuning) |
| `best_r`, `worst_r` | tails |

Walk-forward stability (`--folds N`): the data is split into N consecutive slices and the strategy is
reported separately on each slice. A strategy that works only in one fold is fragile.

Monte Carlo (`--mc N`): reshuffles the trade sequence N times → distribution of final return, median and
95th-percentile max drawdown, probability of hitting `--dd-limit` drawdown, probability of profit.
If P(DD ≥ 20 %) is more than a few percent, lower the risk per trade.

## `optimize.py` — parameter lab with in-sample / out-of-sample split

Put `{placeholders}` in a user strategy JSON:

```json
{"name": "rsi_pullback_opt", "direction": "long",
 "entry": ["ema20 > ema50", "rsi < {rsi_max}", "close > ema200"],
 "stop": {"mode": "atr", "mult": "{stop_mult}"},
 "targets": [{"r": "{rr}"}]}
```

```bash
python3 scripts/optimize.py data.csv --user opt_strategy.json \
    --param rsi_max=50,60,70 --param stop_mult=1.0,1.5 --param rr=1.5,2.5 \
    --metric avg_r --is-pct 70 --top 10 --out best_strategy.json
```

Output: table of every combination with in-sample and out-of-sample (trades, metric, total R, PF), a
sensitivity summary per parameter, and the best combination written to `best_strategy.json`.
Rule: if the out-of-sample result collapses versus in-sample → overfit; prefer the simpler, stabler set.

## Using `backtest.py` (v1 simple) vs `backtest_pro.py`

`backtest.py` is the quick check (entry at signal close, no costs unless given). Use `backtest_pro.py` for
decisions. Both support built-ins (`strategies.py --list`) and user JSON strategies.

## Honest limits

- Bar-close simulation cannot see inside a bar; stop-first is conservative but real fills can be worse.
- Gaps, news spikes, funding costs (perps), swap (FX) and borrow fees are not modelled unless you add them
  as extra `--fee-bps`.
- Past performance does not guarantee future results. A backtest is a filter for bad ideas, not proof.

## Regime filter (v4.3)

`strategies.py` tags every built-in strategy with a market regime:

| Regime | Fires when | Strategies |
|---|---|---|
| `trend` | ADX(14) ≥ 20 | `ema_cross_trend`, `ma_ribbon_pullback`, `trend_pullback_ema20`, `donchian_breakout`, `fib_pullback`, `smc_order_block`, `fvg_retest` |
| `range` | ADX(14) < 20 | `rsi_mean_reversion`, `bollinger_reversion`, `stoch_reversal`, `vwap_fade`, `sr_range_touch` |
| `any` | always | `macd_cross`, `liquidity_sweep`, `rsi_divergence`, `candle_at_level` |

- `strategies.py` shows `regime=trend/range (ADX x.x)` in the header and marks blocked strategies
  `regime mismatch`.
- Flags: `--no-regime-filter` (old behaviour), `--adx-trend 25` (stricter trend regime).
- `backtest_pro.py` applies the same filter for built-in strategies (`--no-regime-filter` to disable) —
  this is what stops breakout / SMC setups from bleeding in chop and mean-reversion from fighting strong trends.

## Cost report and limit entries (v4.3)

```bash
python3 scripts/backtest_pro.py data.csv --strategy donchian_breakout --cost-report
python3 scripts/backtest_pro.py data.csv --strategy donchian_breakout --entry-mode limit --limit-bps 10 --limit-wait 2
```

- `--cost-report` re-runs the same trades with zero fees/slippage and prints the **cost drag per trade in R**.
  If the drag is larger than ~0.2R per trade, the edge is being eaten by costs: use fewer/bigger setups
  (swing on 4h/1d), better (limit) entries, or a broker with lower fees.
- `--entry-mode limit --limit-bps N --limit-wait K` places a passive limit `N` bps better than the signal close
  and fills only if the next K bars trade through it (unfilled orders are skipped). Compare with the default
  next-open entry to see whether passive entries help.

## How much data?

| Timeframe | Minimum history for a decision |
|---|---|
| 1h | 2–3 years |
| 4h | 2–3 years |
| 1d | 5 years |

Three months of 1h data is noise. Split with `optimize.py --is-pct 70`, check `--folds 4` and `--mc 1000`,
and accept a parameter set only when the out-of-sample column and the folds hold up.
