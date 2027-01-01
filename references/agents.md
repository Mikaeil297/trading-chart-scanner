# 4-agent debate — how analysis is cross-examined and scored

`scripts/agents.py` runs four analyst personas on the same market snapshot. Each produces an independent
verdict, then they challenge each other, the challenged verdicts lose confidence (or are dropped), and a
judge picks the single best verdict for the user. If two strong verdicts still conflict, the result is
**NEUTRAL / no trade** instead of forcing a trade.

## The four agents

| Agent | School | Inputs |
|---|---|---|
| `trend_momentum` | Trend & momentum | EMA stack 20/50/200, ADX + DI, MACD histogram, RSI, structure (HH/HL, LH/LL) |
| `structure_smc` | SMC / ICT & S-R | order blocks, FVG, liquidity sweeps, support/resistance zones (touches), structure |
| `mean_reversion` | Mean reversion | RSI extremes, Bollinger/z-score, distance from VWAP, Fibonacci 0.382–0.618 zone |
| `volume_risk` | Volume & risk | volume ratio, OBV slope, ATR % (volatility), R:R feasibility, chase distance |

Each verdict: `{agent, bias (LONG/SHORT/NEUTRAL), confidence 0-10, plan{entry, stop, targets, rr}, claims[], warnings[]}`.

## The debate (deterministic rules)

Challenges that cost confidence:

| Challenge | Penalty |
|---|---|
| stop on the wrong side of the entry / no targets / zero risk | −1.5 each |
| chasing: price > 1.8 ATR from EMA20 in the trade direction | −1.5 |
| RSI ≥ 75 for a LONG or ≤ 25 for a SHORT (buying the top / selling the bottom) | −2.0 |
| trend call against EMA200 | −1.5 |
| ADX < 18 when the trend agent claims a trend | −2.0 |
| volume < 0.6× average on momentum/breakout claims | −1.0 |
| mean-reversion call against a strong trend (ADX ≥ 30) | −1.5 |
| structure entry zone > 2.5 ATR away from price | −1.0 |

Revision: `confidence_after = confidence − penalties`. A directional verdict with `confidence_after < 3.5`
becomes NEUTRAL (dropped out).

Judge:
- score = `confidence_after + 0.5 × (number of other agents with the same bias)`
- the highest score wins; if the runner-up has the opposite bias and is within 1.5 points → **NEUTRAL**
  ("strong conflict — no trade until resolved").
- the final plan is the winner's plan (validated: stop on the correct side, R:R ≥ 1.5), else the scanner plan.

## Running it

Deterministic local agents (no LLM needed):

```bash
python3 scripts/agents.py run data.csv --symbol BTCUSDT --timeframe 1h
python3 scripts/agents.py run data.csv --json > debate.json
```

### LLM sub-agents (4 real sub-agents each analysing the chart)

For image charts, real 4-agent analysis works like this inside the host agent (e.g. QwenWork / Claude):

1. `python3 scripts/agents.py prompts data.csv --symbol BTCUSDT --timeframe 1h --out agent_briefs`
   writes `prompt_trend_momentum.md`, `prompt_structure_smc.md`, `prompt_mean_reversion.md`,
   `prompt_volume_risk.md`, `verdict_schema.json` and `context.json`.
2. Spawn **4 sub-agents** in parallel; give each one its prompt file plus the chart screenshot (if any) and the
   `scan.py` / `strategies.py` JSON. Each writes `agent_briefs/verdict_<agent>.json` using the schema.
3. `python3 scripts/agents.py vote --dir agent_briefs`
   → applies the same cross-examination, penalties, scoring and final verdict; prints the report (or `--json`).

Recommended extra round (optional): after round 1, give each sub-agent the other three verdicts and ask it to
challenge them (write a `challenges` list); the judge in `agents.py vote` already penalises invalid claims
automatically — the LLM round adds context-aware critique on top.

## Trained weights (learning loop)

`feedback.py train` (after the user's permission) measures each agent's historical expectancy and writes
`agent_weights.json`. `agents.py` multiplies each agent's confidence by its weight (0.5–1.4) in the judge
step, so agents that were right more often on old data carry more weight in future debates. The report
shows `(trained weight 1.31)` next to the winner. Past decisions are never changed by training.

## Reading the output

```
ROUND 1 — independent verdicts         (bias, confidence, 2 claims each)
ROUND 2 — cross-examination            (who challenged what, penalty)
REVISED VERDICTS                       (confidence before → after, survived / dropped out)
FINAL VERDICT: LONG  score 8.5/10      (winner, agreement x/4)
PLAN: entry … stop … targets … R:R …
```

Send the user: the final verdict, the plan, the surviving reasons, the dissenting view (if any) and the
warnings. Never hide a conflict — "no trade" is a valid, valuable answer.
