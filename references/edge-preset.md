# Edge preset (v4.4) — the filtered configuration from the 109k-trade pool study

A pooled backtest of the skill (BTCUSDT + 21 alts, 1h / 4h / 1d, ~109k trades across strategies, the 4-agent
verdict and single-strategy pools) showed that the raw signal pool loses money mostly because of **fees on 1h**
and **trading against the trend**. One filtered configuration survived. It is shipped as the **`edge`** preset.

## Evidence table (from the study)

| Variant | Trades | Avg R |
|---|---|---|
| Strategies pool, all timeframes | 82,879 | −0.052 |
| — 1h | 41,889 | −0.070 |
| — 4h | 28,161 | −0.043 |
| — 1d | 12,829 | −0.017 |
| Direction filter: with EMA200 | 44,434 | −0.017 |
| + ADX ≥ 20 | 32,726 | −0.017 |
| 4h + 1d + EMA200 | 21,332 | **+0.020** |
| **1d + EMA200 + ADX ≥ 20** | 4,734 | **+0.100** (median 50-trade account $1,043 · 69 % profitable) |
| **4-agent final verdict on 1d** | 2,677 | **+0.130** |
| — winner = `trend_momentum` | — | +0.165 |
| — winner = `structure_smc` | — | +0.110 |
| — winner = `mean_reversion` | — | −0.153 → **excluded** |

Caveats recorded in the study (and repeated here):

- The positive expectancy comes **mostly from the SHORT side** (SHORT +0.054 R vs LONG −0.125 R). Treat LONG
  trades with extra confirmation until the filter is re-tested on a bull-market sample (2024–2025).
- **1h is off** — cost drag on the small ATR eats the move. Use 1d (primary) and 4h (secondary only for
  `rsi_mean_reversion`).
- Strategies removed for negative expectancy: `sr_range_touch` 1h, `fvg_retest` 1h, `stoch_reversal`,
  `donchian_breakout` 4h, `candle_at_level` 1d, `ema_cross_trend` 4h.
- Keep only the positive strategy/timeframe pairs (whitelist below).
- Run walk-forward / out-of-sample and a 5,000-account Monte-Carlo **before** going live (`optimize.py`,
  `backtest_pro.py --folds --mc`, `mc_accounts.py`).

## What the preset does

| Rule | Value |
|---|---|
| Direction filter | LONG only above EMA200, SHORT only below EMA200 |
| ADX gate | ADX(14) ≥ 20 |
| Allowed strategies `1d` | `rsi_mean_reversion`, `trend_pullback_ema20`, `donchian_breakout`, `ma_ribbon_pullback`, `smc_order_block` |
| Allowed strategies `4h` | `rsi_mean_reversion` |
| Allowed strategies `1h` | none (disabled) |
| 4-agent verdict | required to agree; winner `mean_reversion` is **excluded** (no trade) |
| Min scan score | 6.5 |
| Risk | stop 1.5 ATR · target 2R (or trail after 1R with 1×ATR) · 0.5 %/trade · max 3 positions · daily loss limit −2R |

Defined in `scripts/preset.py` (`PRESETS["edge"]`) and applied everywhere with `--preset edge`:

```bash
# strategy scan (1d primary / 4h secondary; 1h returns nothing)
python3 scripts/strategies.py data/ETHUSDT_1d.csv --timeframe 1d --preset edge
python3 scripts/strategies.py data/ETHUSDT_4h.csv --timeframe 4h --preset edge

# 4-agent debate with the preset (excluded winner -> NEUTRAL)
python3 scripts/agents.py run data/ETHUSDT_1d.csv --symbol ETHUSDT --timeframe 1d --preset edge

# backtest only whitelisted strategies with EMA200 direction + ADX gate + trailing stop
python3 scripts/backtest_pro.py data/ETHUSDT_1d.csv --strategy smc_order_block --preset edge --timeframe 1d \
        --trail-after-r 1.0 --trail-atr 1.0 --cost-report --folds 4 --mc 1000

# 5,000-account Monte-Carlo from the resulting trades
python3 scripts/backtest_pro.py ... --json > bt.json
python3 scripts/mc_accounts.py --trades-json bt.json --accounts 5000 --start 1000 --risk 0.5 --trades 50,200,500

# bot: bot_config.json ->  "preset": "edge", "timeframe": "1d", "min_score": 6.5, "risk_pct": 0.5
python3 scripts/bot.py --config bot_config.json --once
```

## Reading the output

- `strategies.py` shows `preset=edge_v2` in the header; blocked strategies carry a reason beginning with
  `preset:` (whitelist, ADX gate, EMA200 direction).
- `agents.py` prints `preset:` in the verdict reason when the winner is excluded or fights EMA200.
- `backtest_pro.py` refuses a strategy that is not whitelisted for that timeframe.
- `mc_accounts.py` prints median / mean final equity, P(profit), 5–95 % range, P(drawdown ≥ 20 % / ≥ 50 %)
  and writes `*_mc_results.csv`, `*_equity_hist.png`, `*_equity_curve.png`, `*_report.html`.

## Next validation before live

1. Walk-forward on 1d (3–5 years) for every whitelisted pair with `--folds 4 --mc 1000 --cost-report`.
2. Test on symbols **not** used to build the filter (e.g. majors vs alts, plus 2024–2025 bull sample).
3. `mc_accounts.py --accounts 5000 --risk 0.5 --trades 50,200,500` — keep the version where
   P(drawdown ≥ 20 %) is small.
4. Only then: dry-run → paper → demo MT5 → live with 0.5 % risk.

## Loop results (v4.5, 138k candles / 236k pooled trades)

An automated improvement loop (pooled backtest on 17 symbols, 1d full history + 4h 2.5 y, EMA200 direction
filter active in every row) searched for a **win rate ≥ 70 %** configuration:

| Iteration | Change | Pool | Trades | Win rate | Avg R |
|---|---|---|---|---|---|
| 0 | baseline `edge` preset, RR 2.0 | all | 235,828 | 34.4 % | −0.022 |
| 0b | `edge` preset filters | 1d | 18,263 | 34.1 % | −0.017 |
| 1 | target RR 1.0 | all | 235,828 | 49.5 % | −0.043 |
| 2 | target RR 0.5 | all | 235,828 | 64.1 % | −0.070 |
| 2b | RR 0.5 + EMA200 + ADX ≥ 20 | all | 104,322 | 65.9 % | −0.042 |
| 3 | RR 0.5 + EMA200 + ADX ≥ 30 + `fib_pullback` 1d | 1d | 1,046 | 73.5 % | +0.095 |
| 4 | 5 chronological folds of that config | 1d | 1,046 | 73.5 % overall | folds: 21, 53, 29, 73, 56 → **fails** |

Conclusion: a robust 70 % win rate was **not reachable** with a positive expectancy. At RR 2 the same pool
gives 34–48 % win rate; win rate is largely 1/(1+RR) breakeven arithmetic (random ≈ 33 % at 2R, 50 % at 1R,
66.7 % at 0.5R) and the filters only add a few points. The **best expectancy** combinations found:

| Config (EMA200 + ADX ≥ 30) | Trades | Win rate | Avg R | Total R |
|---|---|---|---|---|
| `fib_pullback` 1d (RR 2.0) | 1,046 | 46.5 % | **+0.361** | +377.6 |
| `rsi_divergence` 4h (RR 2.0) | 810 | 47.8 % | +0.340 | +275.0 |
| `ema_cross_trend` all TFs (RR 2.0) | 374 | 46.0 % | +0.316 | +118.3 |
| `rsi_divergence` 4h (RR 1.0, volume ≥ 1x) | 1,730 | 55.4 % | +0.067 | +116.6 (folds 51–60 %, stable) |

These are shipped as the **`edge_pro`** preset (`--preset edge_pro`). Fold stability is mixed — forward-test
before full size. A 70 % win rate with a positive edge was not found; do not chase the metric — chase
expectancy (avg R) and keep the R:R gate.
