#!/usr/bin/env python3
"""
Multi-timeframe analysis: resample the base candles into higher timeframes and
compare the bias of each timeframe (higher timeframe = direction, lower = entry).

Usage
  python3 mtf.py data.csv --symbol BTCUSDT --base 1h --targets 4h,1d
  python3 mtf.py data.csv --base 15m --targets 1h,4h --json

Timeframe units: m (minutes), h (hours), d (days), w (weeks)  — e.g. 5m 15m 1h 4h 1d.
The alignment score is 0–100: how many timeframes agree with the highest one.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan  # noqa: E402
import strategies as st  # noqa: E402


def tf_minutes(tf):
    tf = tf.strip().lower()
    unit = tf[-1]
    n = float(tf[:-1] or 1)
    return int(n * {"m": 1, "h": 60, "d": 1440, "w": 10080}[unit])


def resample(o, h, l, c, v, t, ratio):
    n = len(c)
    O, H, L, C, V, T = [], [], [], [], [], []
    for i in range(0, n, ratio):
        j = min(n, i + ratio)
        if j - i < max(1, ratio // 2):
            break
        O.append(o[i]); H.append(max(h[i:j])); L.append(min(l[i:j])); C.append(c[j - 1])
        V.append(sum(v[i:j])); T.append(t[i])
    return T, O, H, L, C, V


def analyse_tf(t, o, h, l, c, v, symbol, tf):
    r = scan.analyze(symbol, tf, t, o, h, l, c, v, "swing")
    S = st.build_series(o, h, l, c, v)
    sigs = st.evaluate_all(S, len(c) - 1)
    cons = st.consensus(sigs)
    return {"timeframe": tf, "candles": len(c), "price": c[-1], "bias": r["bias"], "score": r["confidence"],
            "trend": r["trend"], "structure": r["structure"], "rsi": r["indicators"]["rsi14"],
            "adx": r["indicators"]["adx14"], "consensus": cons["bias"],
            "plan": r["plan"]}


def main():
    ap = argparse.ArgumentParser(description="Multi-timeframe bias table")
    ap.add_argument("file"); ap.add_argument("--symbol"); ap.add_argument("--base", default="1h")
    ap.add_argument("--targets", default="4h,1d"); ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    t, o, h, l, c, v = scan.load_any(a.file)
    sym = a.symbol or os.path.splitext(os.path.basename(a.file))[0]
    base_m = tf_minutes(a.base)
    rows = [analyse_tf(t, o, h, l, c, v, sym, a.base)]
    for tgt in [x.strip() for x in a.targets.split(",") if x.strip()]:
        m = tf_minutes(tgt)
        ratio = m // base_m
        if ratio < 2:
            continue
        tt, oo, hh, ll, cc, vv = resample(o, h, l, c, v, t, ratio)
        if len(cc) < 60:
            continue
        rows.append(analyse_tf(tt, oo, hh, ll, cc, vv, sym, tgt))

    # alignment: highest timeframe sets the bias
    htf = rows[-1]["bias"]
    agree = sum(1 for r in rows if r["bias"] == htf and htf != "NEUTRAL")
    alignment = round(100.0 * agree / len(rows)) if htf != "NEUTRAL" else 0

    if a.json:
        print(json.dumps({"symbol": sym, "rows": rows, "htf_bias": htf, "alignment": alignment}, indent=1))
        return
    print("MULTI-TIMEFRAME  %s   base=%s   HTF bias=%s   alignment=%d%%" % (sym, a.base, htf, alignment))
    print("%-6s %-7s %-8s %-6s %-7s %-18s %-8s %s" % ("TF", "candles", "bias", "score", "consensus", "trend/structure", "RSI", "ADX"))
    for r in rows:
        print("%-6s %-7d %-8s %-6.1f %-7s %-18s %-8s %s" % (
            r["timeframe"], r["candles"], r["bias"], r["score"], r["consensus"],
            (str(r["trend"]) + "/" + str(r["structure"]).split()[0])[:18],
            ("%.1f" % r["rsi"]) if r["rsi"] is not None else "-",
            ("%.1f" % r["adx"]) if r["adx"] is not None else "-"))
    print("\nRule: HTF sets direction, LTF sets the entry. Aligned timeframes = full size; "
          "mixed = half size or wait; conflict = no trade.")


if __name__ == "__main__":
    main()
