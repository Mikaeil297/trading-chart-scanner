# Capital management (risk & money management)

The edge is in the rules, not in the signal. Apply these on every trade and show the numbers in the signal card.

## 1. The numbers that matter

| Rule | Value |
|---|---|
| Risk per trade | **0.5–1 %** of account (never > 2 %) |
| Total open risk (portfolio heat) | **≤ 3–5 %** of account |
| Correlated positions | count as **one** bucket (BTC + ETH + SOL longs = one bet) |
| Minimum R:R | **1:2** (hard gate in `scan.py --min-rr`; a plan with TP1 below the gate is POOR R:R → no trade) |
| Daily loss limit | **−2 R** → stop for the day |
| Weekly loss limit | **−5 R** → review the journal, reduce size by half |
| Max drawdown before reducing size | −10 % → halve risk; −20 % → stop and re-test the system |
| Leverage | only as margin; liquidation price must be **≥ 2× stop distance** away |

## 2. Position size — the formula

```
risk_amount   = account × risk% / 100
risk_per_unit = |entry − stop|
size          = risk_amount / risk_per_unit          (units of the asset)
notional      = size × entry
margin        = notional / leverage  (if futures / CFD)
```

Example: account 10 000, risk 1 % → 100. Entry 63 650 (zone 63 500–63 800), stop 62 900 → distance 750.
Size = 100 / 750 = **0.1333 BTC**; notional ≈ 8 485; max loss 100 (1 %).

Tool: `python3 scripts/capital.py size --account 10000 --risk 1 --entry 63500 --stop 62900 --tp 64800 66000`
(also `--scan scan.json` to read the plan straight from the scanner output, `--leverage 5` to see margin).

### Position sizing methods

| Method | Formula | When |
|---|---|---|
| Fixed fractional (default) | size = (account × r%) / stop distance | always |
| Volatility (ATR) sizing | size = (account × r%) / (ATR × mult) | stops defined by ATR, different assets |
| Fixed monetary | same lot every trade | beginners, one market |
| Kelly (capped) | f = (p·b − q)/b, use ≤ ½ Kelly and cap at 1–2 % | only with a long, verified track record |
| Risk parity (portfolio) | weight ∝ 1 / volatility | multi-asset allocation |

`python3 scripts/capital.py kelly --winrate 45 --rr 1.5` shows full/half Kelly.
`python3 scripts/capital.py heat --file positions.json` sums the open heat and warns per bucket.

## 3. Stop-loss placement

- Structure first: below the demand zone / swing low (long), above the supply zone / swing high (short).
- Buffer: 0.5 × ATR (swing) / 0.3 × ATR (scalp).
- If the stop must be wider than ~3 ATR → the entry is late → wait for a pullback or skip.
- Never widen a stop. If you need to move it, the trade idea was wrong → exit.

## 4. Targets, scaling and trailing

- TP1 = the first opposing zone that is at least `min_rr` (default 2R) away; TP2 = next zone / measured move; TP3 = extension (≥ 2.5R). A nearer opposing zone that would cap TP1 below 2R blocks the trade instead of giving a 1:1 setup.
- Scale out: 50 % at TP1, 30 % at TP2, 20 % runner with the stop trailed behind the last swing.
- Move the stop to break-even only after TP1 is reached **and** price closes beyond it.
- Partials must still respect the 2R gate on the whole trade.

## 5. Risk of ruin and drawdown math

- `python3 scripts/capital.py ruin --risk 1 --winrate 45 --rr 1.5 --trades 200`
  Monte-Carlo: probability of hitting a −50 % drawdown, median ending equity, median max drawdown.
  With a real edge and 1 % risk this should be < 5 %. If not → lower risk %.
- Recovery math: a −25 % drawdown needs +33.3 % to recover; −50 % needs +100 %.
  `python3 scripts/capital.py recover --dd 25` prints the whole table.
- Drawdown control ladder: −5 % → risk 0.75 %; −10 % → risk 0.5 %; −15 % → stop, review; −20 % → back to demo.

## 6. Leverage and liquidation

- Position size is defined by the stop, not by leverage. Leverage only changes the margin used.
- Check the liquidation price: it must be at least **2× the stop distance** from the entry, otherwise reduce leverage.
- High leverage (>10×) + tight stop = one wick = total loss. Refuse to size "all-in" or by leverage.

## 7. Building an equity curve (journal)

```bash
python3 scripts/journal.py add --file trades.csv --symbol BTCUSDT --side LONG --timeframe 1h \
  --strategy trend_pullback_ema20 --entry 63500 --stop 62900 --tp1 64800 --size 0.133 --result 1.7 \
  --note "demand retest"
python3 scripts/journal.py stats --file trades.csv
```

`stats` gives: trades, win rate, average R (expectancy), avg win/avg loss, profit factor, total R,
max drawdown in R, best/worst, and a breakdown **per strategy tag** (so you can see which of your
strategies actually pays).

Reading the numbers:
- Expectancy = average R per trade. Positive over ≥ 30 trades → the process has an edge.
- Profit factor = gross win / gross loss; > 1.5 is healthy.
- High win rate with negative expectancy → losses are bigger than wins: fix stops/targets, not entries.
- Backtest a strategy before trading it: `python3 scripts/backtest.py data.csv --strategy <name>`.

## 8. Routine

1. **Before the trade**: check the event calendar, the higher timeframe bias, the heat, the R:R.
2. **At entry**: set the stop and the alerts for TP1/TP2 in advance. No stop = no trade.
3. **During**: no moving the stop away; no averaging down; no adding beyond the plan.
4. **After**: log the trade with its strategy tag and result in R.
5. **Weekly**: run `journal.py stats`; review the worst strategy; adjust size per the drawdown ladder.
6. **Monthly**: re-test the best strategies with `backtest.py`; drop the ones with negative expectancy.

## 9. Wording rules (what you tell the user)

- Always state: entry zone, stop, risk %, position size, R:R, invalidation.
- Never promise profit; never say "guaranteed", "risk-free", "sure".
- If the user asks to risk more than 2 % or to use high leverage — warn once, show the math (ruin), then respect
  their decision but keep the warning visible.
- End every card with: "Not financial advice — check news and use a stop."
