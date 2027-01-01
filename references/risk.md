# Risk and trade management

## 1. Position size

```
Risk amount   = Account × risk%          (risk% = 0.5–1% per trade, never > 2%)
Risk per unit = |Entry − Stop|           (use the entry zone mid, or the worse edge of the zone)
Position size = Risk amount / Risk per unit
Notional      = Position size × Entry
```

Example: account 10,000, risk 1% → risk 100. Entry 63,650 (zone 63,500–63,800), stop 62,900 → risk per unit 750.
Size = 100 / 750 = **0.1333 BTC**; notional ≈ 8,485.

Variants:
- **Futures / leveraged**: size the *position* by risk first, then leverage only reduces margin — never size by leverage. Liquidation price must be far beyond the stop (at least 2× the stop distance).
- **Forex**: risk per unit = stop distance in quote currency × lot conversion; quote the size in lots (1 standard lot = 100,000 units).
- **Multiple entries**: split the zone into halves; total risk must stay ≤ the planned risk%.

## 2. Stop loss placement

- Long: below the demand zone / swing low − buffer. Short: above the supply zone / swing high + buffer.
- Buffer: `0.5 × ATR(14)` for swing, `0.3 × ATR(14)` for scalp.
- If the required stop is wider than ~3 ATR, the setup is too extended → wait for a pullback or skip.
- Move to break-even only after TP1 is reached and price has closed beyond it; trail the rest behind the last swing.

## 3. Targets and R:R

- TP1 = first opposing zone that is ≥ 2R away (the R:R gate). TP2 = next zone / measured move. TP3 = extension (≥ 2.5R).
- If TP1 is < 1R away → no trade; the level is in the way.
- Scale-out example: 50% at TP1, 30% at TP2, 20% runner with stop trailed.
- RR shown in the signal card is `|TP − entry| / |entry − stop|`, computed from the zone mid.

## 4. Risk rules that keep an account alive

1. Never risk more than 1% on one idea; total open risk ≤ 3–5%.
2. One correlated bucket counts as one trade (BTC + ETH + SOL longs are one bet).
3. After 2 consecutive losses in a day → stop trading for the day; review.
4. No averaging down against the stop. Adding is only allowed in the direction of the trade with the stop moved to break-even.
5. Cut before the event if a high-impact news release lands inside the holding window.
6. Loss limits: daily −2R, weekly −5R → stop and review the journal.

## 5. Journal review

```bash
python3 scripts/journal.py add --file trades.csv --symbol BTCUSDT --side LONG --timeframe 1h \
  --entry 63500 --stop 62900 --tp1 64800 --size 0.133 --result 1.7 --note "demand retest"
python3 scripts/journal.py stats --file trades.csv
```

`stats` prints: number of trades, win rate, average R (expectancy), average win/loss, profit factor, total R, max drawdown in R, best/worst trade.

How to read it:
- Expectancy = average R per trade. Positive over ≥ 30 trades = the process has an edge.
- Profit factor = gross wins / gross losses; > 1.5 is healthy.
- If win rate is high but expectancy is negative → losses are bigger than wins: fix stops/targets, not entries.
- Review by setup type (`--note` tag) to find which playbook setup actually pays.

## 6. Wording rules for the assistant

- Always state the invalidation level and the risk per trade.
- Never say "guaranteed", "risk-free", "sure", "100%". Say "the setup is valid while price holds X".
- End every signal with: "Not financial advice — check news and use a stop."
- If the user asks for leverage or "all-in", refuse the specific number and explain the 1% rule instead.
