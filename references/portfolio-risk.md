# Portfolio risk

`scripts/portfolio.py` works on a folder with one CSV/JSON per symbol (same format as `scan.py`).
Returns are per bar of the data — use **daily** data for daily VaR.

## Commands

```bash
python3 scripts/portfolio.py corr    --dir data
python3 scripts/portfolio.py weights --dir data --method risk_parity      # or inv_vol | equal
python3 scripts/portfolio.py var     --dir data --weights "BTCUSDT=40,ETHUSDT=35,SOLUSDT=25" --confidence 95
python3 scripts/portfolio.py stress  --dir data --weights "..." --shock-json '{"BTCUSDT":-0.3,"ETHUSDT":-0.45,"SOLUSDT":-0.5}'
python3 scripts/capital.py heat --file positions.json
```

## What each gives

- **Correlation matrix** — pairs above 0.7 behave like one position; size them as one bucket
  (`capital.py heat` warns when a bucket exceeds 2 % risk).
- **Weights** —
  - `equal`: 1/N;
  - `inv_vol`: weight ∝ 1/volatility (naive risk parity);
  - `risk_parity`: iterative solution where every asset contributes the same risk (uses the correlation matrix).
- **VaR (95/99 %)** — historical percentile of the weighted portfolio return + Expected Shortfall (average loss
  beyond VaR) + a parametric estimate (z × σ − μ).
- **Stress test** — apply a shock (single `--shock` or per-asset `--shock-json`) and see the portfolio impact
  in % and money. If the stress loss exceeds your drawdown limit → reduce size before the market does it.

## How to use it in the workflow

1. Before opening a new position, check correlation with what is already open and the bucket heat.
2. Weekly: run `weights --method risk_parity` to see whether current allocation is balanced by risk.
3. After a volatility spike: re-run VaR and compare with the risk budget (e.g. "1-day 95 % VaR ≤ 2 % of
   the account").
4. Stress-test the portfolio against −30 % / −45 % scenarios once a month.

## Example risk budget

| Item | Limit |
|---|---|
| Risk per trade | 0.5–1 % |
| Total open heat | ≤ 3–5 % |
| Single bucket (e.g. crypto) | ≤ 2–3 % |
| 1-day 95 % VaR of the portfolio | ≤ 2–3 % of equity |
| Stress (−30 % crypto crash) loss | ≤ 10 % of equity |
| Drawdown ladder | −5 % → risk ×0.75 · −10 % → ×0.5 · −15 % → stop & review · −20 % → back to paper |
