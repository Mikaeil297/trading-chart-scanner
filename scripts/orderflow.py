#!/usr/bin/env python3
"""
Order-flow approximation from OHLCV candles: buy/sell volume split (delta),
cumulative volume delta (CVD), session VWAP, and simple effort-vs-result flags.

Uses only the standard library. With candles only, delta is estimated by where the
close sits inside each candle's range (close near the high = buyers dominated).
For true delta / footprint you need tick data from your broker or exchange.

Usage
  python3 orderflow.py data.csv --symbol BTCUSDT --timeframe 1h
  python3 orderflow.py data.csv --json
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan  # noqa: E402


def day_key(tval):
    """Group bars into sessions. Handles unix seconds/ms, ISO strings and plain dates."""
    s = str(tval)
    if s.isdigit():
        v = int(s)
        if v > 1e12:
            v //= 1000
        if v > 1e9:
            return datetime.fromtimestamp(v, tz=timezone.utc).strftime("%Y-%m-%d")
    if len(s) >= 10:
        return s[:10]
    return "session"


def compute(o, h, l, c, v, t):
    n = len(c)
    delta = []
    cvd = []
    acc = 0.0
    for i in range(n):
        rng = h[i] - l[i]
        buy_frac = 0.5 if rng <= 0 else (c[i] - l[i]) / rng
        d = v[i] * (2 * buy_frac - 1)
        delta.append(d)
        acc += d
        cvd.append(acc)
    # session VWAP (anchored per calendar day) and current-session vwap
    sess = {}
    for i in range(n):
        k = day_key(t[i]) if t else "all"
        tp = (h[i] + l[i] + c[i]) / 3.0
        a = sess.setdefault(k, [0.0, 0.0])
        a[0] += tp * v[i]; a[1] += v[i]
    last_key = day_key(t[-1]) if t else "all"
    atp, av = sess[last_key]
    vwap_session = atp / av if av else c[-1]
    # CVD slope over 20 bars (in % of total 20-bar volume)
    k = min(20, n - 1)
    cvd_chg = cvd[-1] - cvd[-1 - k]
    vol_sum = sum(v[-1 - k:]) or 1.0
    cvd_pct = cvd_chg / vol_sum * 100.0
    # effort vs result on the last bar
    rng_avg = sum(h[i] - l[i] for i in range(max(0, n - 20), n)) / min(20, n) or 1e-9
    vol_avg = sum(v[max(0, n - 20):]) / min(20, n) or 1e-9
    last_rng = h[-1] - l[-1]
    effort = v[-1] / vol_avg
    result = last_rng / rng_avg
    absorption = effort >= 1.5 and result <= 0.7
    climax = effort >= 2.0 and result >= 1.5
    # price / CVD divergence: last 20 bars vs previous 20 bars
    div = None
    if n >= 45:
        p_hi1, p_hi2 = max(c[-20:]), max(c[-40:-20])
        c_hi1, c_hi2 = max(cvd[-20:]) - cvd[-40], max(cvd[-40:-20]) - cvd[-60]
        if p_hi1 > p_hi2 and cvd[-1] < cvd[-21]:
            div = "bearish_divergence(price higher, CVD lower)"
        if min(c[-20:]) < min(c[-40:-20]) and cvd[-1] > cvd[-21]:
            div = "bullish_divergence(price lower, CVD higher)"
    return {
        "bars": n,
        "delta_last": round(delta[-1], 2),
        "delta_ratio_last": round(delta[-1] / (v[-1] or 1), 3),
        "cvd_last": round(cvd[-1], 2),
        "cvd_slope20_pct": round(cvd_pct, 2),
        "vwap_session": round(vwap_session, 6),
        "dist_vwap_pct": round((c[-1] / vwap_session - 1) * 100, 3) if vwap_session else None,
        "effort_ratio": round(effort, 2),
        "result_ratio": round(result, 2),
        "absorption": absorption,
        "climax": climax,
        "divergence": div,
        "delta_series_last10": [round(x, 1) for x in delta[-10:]],
        "cvd_series_last10": [round(x, 1) for x in cvd[-10:]],
    }


def main():
    ap = argparse.ArgumentParser(description="Order-flow approximation from candles")
    ap.add_argument("file"); ap.add_argument("--symbol"); ap.add_argument("--timeframe", default="1h")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    t, o, h, l, c, v = scan.load_any(a.file)
    sym = a.symbol or os.path.splitext(os.path.basename(a.file))[0]
    r = compute(o, h, l, c, v, t)
    if a.json:
        print(json.dumps(r, indent=1)); return
    print("ORDER FLOW (candle approximation)  %s %s  price %.6g" % (sym, a.timeframe, c[-1]))
    print("  delta last bar      : %+.2f (%.0f%% of volume)" % (r["delta_last"], r["delta_ratio_last"] * 100))
    print("  CVD 20-bar slope    : %+.2f%% of volume" % r["cvd_slope20_pct"])
    print("  session VWAP        : %.6g  (price %+.2f%% away)" % (r["vwap_session"], r["dist_vwap_pct"] or 0))
    print("  effort vs result    : effort %.2fx  result %.2fx  → %s" % (
        r["effort_ratio"], r["result_ratio"],
        "ABSORPTION" if r["absorption"] else ("CLIMAX" if r["climax"] else "normal")))
    print("  divergence          : %s" % (r["divergence"] or "none"))
    print("  Note: delta is estimated from candle position — confirm with real tick data when possible.")


if __name__ == "__main__":
    main()
