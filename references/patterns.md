# Patterns, multi-timeframe, order flow, market data

## `patterns.py` — algorithmic pattern candidates

```bash
python3 scripts/patterns.py data.csv --symbol BTCUSDT --timeframe 1h
python3 scripts/patterns.py data.csv --json
python3 scripts/patterns.py data.csv --zigzag-pct 2.5     # default 0 = auto from ATR
```

| Part | What it does |
|---|---|
| Zigzag pivots | percentage-reversal pivots (auto threshold = 2.5 × ATR%) |
| Harmonics | Gartley (B .56–.68 / D .74–.83), Bat (.36–.52 / .84–.92), Butterfly (.73–.82 / 1.23–1.33), Cypher (.36–.68 / .74–.83) with a PRZ zone |
| Chart patterns | double top/bottom (equal peaks ±2 %), head & shoulders / inverse (invalidated if price breaks the head), triangles (symmetrical/ascending/descending), channels, flags/pennants |
| Elliott | zigzag-based impulse/corrective **subjective** read + invalidation level |
| Wyckoff | range / markup / markdown heuristic from range width and volume trend |

Everything is a **candidate** — confirm on the chart. Elliott and Wyckoff labels are subjective; never state
them as fact.

## `mtf.py` — multi-timeframe alignment

```bash
python3 scripts/mtf.py data.csv --symbol BTCUSDT --base 1h --targets 4h,1d
python3 scripts/mtf.py data.csv --base 15m --targets 1h,4h --json
```

Resamples the base candles into higher timeframes (m/h/d/w), runs the scanner on each, prints the bias table
and an **alignment score** (how many timeframes agree with the highest one).
Rule: HTF sets direction, LTF sets the entry. Aligned = full size; mixed = half size or wait; conflict = no trade.

## `orderflow.py` — order flow from OHLCV (approximation)

```bash
python3 scripts/orderflow.py data.csv --symbol BTCUSDT --json
```

- **delta** per bar: volume × (2 × (close − low)/(high − low) − 1); **CVD** = cumulative delta; 20-bar CVD slope in
  % of volume.
- **session VWAP** (anchored per calendar day, UTC if timestamps are unix) and distance from it.
- **effort vs result**: last bar volume vs 20-bar average (effort) and range vs average (result) →
  `absorption` (high volume, small range) or `climax` (high volume, big range).
- **price / CVD divergence** over 20-bar windows.

True delta/footprint needs tick data (MT5 ticks / exchange trades); this is the candle-level estimate.

## `marketdata.py` — crypto derivatives, sentiment and options (public APIs, no keys)

```bash
python3 scripts/marketdata.py snapshot --symbol BTCUSDT
python3 scripts/marketdata.py funding   --symbol BTCUSDT
python3 scripts/marketdata.py oi        --symbol BTCUSDT
python3 scripts/marketdata.py longshort --symbol BTCUSDT
python3 scripts/marketdata.py feargreed
python3 scripts/marketdata.py options   --currency BTC
```

| Field | Source | Read |
|---|---|---|
| funding rate, basis, mark/index | Binance Futures | extreme positive = crowded longs (squeeze risk) |
| open interest + 24h change | Binance Futures | OI ↑ with price ↑ = new longs; OI ↓ = closing |
| long/short ratio (accounts & top traders) | Binance Futures | > 2 retail long = contrarian warning |
| Fear & Greed (value + 7-day history) | alternative.me | extremes are contrarian only at technical extremes |
| ATM IV, put/call OI, near-ATM put vs call IV | Deribit | high IV = expensive options; put IV > call IV = downside fear |

These are context/confirmation inputs — never a signal on their own. If the network is unavailable the tool
reports the error instead of failing.
