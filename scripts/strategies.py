#!/usr/bin/env python3
"""
Strategy evaluator for the trading-chart-scanner skill.

Runs a library of well-known setups (trend-following, breakout, mean reversion,
SMC/ICT, price action, VWAP, Fibonacci...) over one OHLCV file and also evaluates
the user's own strategies written as simple JSON rule files.

Usage
  python3 strategies.py data.csv --symbol BTCUSDT --timeframe 1h
  python3 strategies.py data.csv --json
  python3 strategies.py data.csv --user my_strategy.json            # one user strategy
  python3 strategies.py data.csv --user-dir ./my_strategies         # all *.json there
  python3 strategies.py --list                                      # list built-ins
  python3 strategies.py --template my_strategy.json                 # write an example

User strategy JSON (all expressions are simple one-line rules)
{
  "name": "my_pullback_v1",
  "style": "trend pullback",
  "direction": "long",                       // long | short | both
  "entry":  ["ema20 > ema50", "rsi < 55", "close > ema200"],
  "filters": ["adx > 18"],                    // optional
  "stop":    {"mode": "atr", "mult": 1.5},    // atr | percent | swing
  "targets": [{"r": 1.5}, {"r": 3.0}],
  "min_rr": 1.5,
  "risk_pct": 1.0
}
For "both" give "entry_long": [...] and "entry_short": [...].

Available names inside rules
  open high low close volume
  ema9 ema20 ema50 ema200 rsi macd macd_signal macd_hist atr adx plus_di minus_di
  bb_upper bb_mid bb_lower stoch_k stoch_d vol_ratio zscore
  dist_vwap_atr dist_ema20_atr donchian_high donchian_low
  body range upper_wick lower_wick
  bull_engulfing bear_engulfing hammer shooting_star doji inside_bar
  prev_high prev_low
Operators: > < >= <= == != + - * / ( )
"""

import argparse
import bisect
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan  # noqa: E402  (scan.py lives next to this file)
import preset as pst  # noqa: E402
from extras import (volume_profile, fib_levels, divergence, candle_patterns,  # noqa: E402
                    vwap_series, donchian)

# --------------------------------------------------------------------------- #
#  Series
# --------------------------------------------------------------------------- #

def build_series(o, h, l, c, v):
    n = len(c)
    S = {"o": o, "h": h, "l": l, "c": c, "v": v, "n": n}
    S["ema9"] = scan.ema(c, 9)
    S["ema20"] = scan.ema(c, 20)
    S["ema50"] = scan.ema(c, 50)
    S["ema200"] = scan.ema(c, 200)
    S["rsi"] = scan.rsi(c, 14)
    ml, ms, mh = scan.macd(c)
    S["macd"], S["macd_signal"], S["macd_hist"] = ml, ms, mh
    S["atr"] = scan.atr(h, l, c, 14)
    adx_s, pdi, mdi = scan.adx(h, l, c, 14)
    S["adx"], S["plus_di"], S["minus_di"] = adx_s, pdi, mdi
    S["bb_mid"] = scan.sma(c, 20)
    S["bb_sd"] = scan.stdev(c, 20, S["bb_mid"])
    S["bb_upper"] = [None if (m is None or s is None) else m + 2 * s for m, s in zip(S["bb_mid"], S["bb_sd"])]
    S["bb_lower"] = [None if (m is None or s is None) else m - 2 * s for m, s in zip(S["bb_mid"], S["bb_sd"])]
    k, d = scan.stoch(h, l, c, 14, 3)
    S["stoch_k"], S["stoch_d"] = k, d
    S["vol_avg"] = scan.sma(v, 20)
    S["vol_ratio"] = [None if not va else (v[i] / va if va else None) for i, va in enumerate(S["vol_avg"])]
    dh, dl = [None] * n, [None] * n
    for i in range(20, n):
        dh[i] = max(h[i - 20:i])
        dl[i] = min(l[i - 20:i])
    S["donchian_high"], S["donchian_low"] = dh, dl
    S["zscore"] = [None] * n
    for i in range(19, n):
        m, sd = S["bb_mid"][i], S["bb_sd"][i]
        if m is not None and sd:
            S["zscore"][i] = (c[i] - m) / sd
    S["vwap"] = vwap_series(h, l, c, v, 96)
    S["dist_vwap_atr"] = [None] * n
    S["dist_ema20_atr"] = [None] * n
    for i in range(n):
        a = S["atr"][i]
        if a and S["vwap"][i]:
            S["dist_vwap_atr"][i] = (c[i] - S["vwap"][i]) / a
        if a and S["ema20"][i]:
            S["dist_ema20_atr"][i] = (c[i] - S["ema20"][i]) / a
    S["swings_h"], S["swings_l"] = scan.swings(h, l, 2)
    S["sw_h_idx"] = [p[0] for p in S["swings_h"]]
    S["sw_l_idx"] = [p[0] for p in S["swings_l"]]
    S["ob_events"] = _precompute_obs(S)
    S["ob_idx"] = [e["idx"] for e in S["ob_events"]]
    S["fvg_events"] = _precompute_fvg(S)
    S["fvg_idx"] = [e["idx"] for e in S["fvg_events"]]
    return S


def _precompute_obs(S):
    """Order-block events (BOS + last opposite candle) in one O(n) pass, causal (no look-ahead)."""
    o, h, l, c = S["o"], S["h"], S["l"], S["c"]
    sw_h, sw_l = S["swings_h"], S["swings_l"]
    idx_h, idx_l = S["sw_h_idx"], S["sw_l_idx"]
    events = []
    kh = kl = 0
    last_sh = last_sl = None
    for i in range(2, len(c)):
        while kh < len(sw_h) and idx_h[kh] <= i - 2:
            last_sh = sw_h[kh][1]; kh += 1
        while kl < len(sw_l) and idx_l[kl] <= i - 2:
            last_sl = sw_l[kl][1]; kl += 1
        prev = c[i - 1]
        if last_sh is not None and c[i] > last_sh and prev <= last_sh:
            for j in range(i - 1, max(0, i - 12), -1):
                if c[j] < o[j]:
                    events.append({"idx": i, "dir": "bull", "low": l[j], "high": max(o[j], c[j])}); break
        if last_sl is not None and c[i] < last_sl and prev >= last_sl:
            for j in range(i - 1, max(0, i - 12), -1):
                if c[j] > o[j]:
                    events.append({"idx": i, "dir": "bear", "low": min(o[j], c[j]), "high": h[j]}); break
    return events


def _precompute_fvg(S):
    h, l = S["h"], S["l"]
    ev = []
    for i in range(2, len(h)):
        if l[i] > h[i - 2]:
            ev.append({"idx": i, "dir": "bull", "low": h[i - 2], "high": l[i]})
        if h[i] < l[i - 2]:
            ev.append({"idx": i, "dir": "bear", "low": h[i], "high": l[i - 2]})
    return ev


def _candle_flags(o, h, l, c, i):
    """Candlestick flags for bar i using only bars i-1 and i (O(1), no slicing)."""
    pats = set()
    if i < 1:
        return pats
    body = abs(c[i] - o[i])
    rng = h[i] - l[i]
    if rng > 0:
        upper = h[i] - max(o[i], c[i])
        lower = min(o[i], c[i]) - l[i]
        if body <= 0.10 * rng:
            pats.add("doji")
        if lower >= 2 * body and upper <= body:
            pats.add("hammer")
        if upper >= 2 * body and lower <= body:
            pats.add("shooting_star")
        if lower >= 2 * body and upper >= 2 * body:
            pats.add("pin_bar")
        if c[i] > o[i] and c[i - 1] < o[i - 1] and c[i] >= o[i - 1] and o[i] <= c[i - 1]:
            pats.add("bullish_engulfing")
        if c[i] < o[i] and c[i - 1] > o[i - 1] and c[i] <= o[i - 1] and o[i] >= c[i - 1]:
            pats.add("bearish_engulfing")
        if h[i] <= h[i - 1] and l[i] >= l[i - 1]:
            pats.add("inside_bar")
        if body >= 0.85 * rng and c[i] > o[i]:
            pats.add("bullish_marubozu")
        if body >= 0.85 * rng and c[i] < o[i]:
            pats.add("bearish_marubozu")
    return pats


def _divergence_flags(S, i):
    """O(log n) RSI divergence flags from the cached swing list."""
    bull = bear = 0.0
    r = S["rsi"]
    k = bisect.bisect_right(S.get("sw_h_idx", []), i)
    if k >= 2:
        i1, p1 = S["swings_h"][k - 2]
        i2, p2 = S["swings_h"][k - 1]
        if p2 > p1 and r[i1] is not None and r[i2] is not None and r[i2] < r[i1] - 2.0:
            bear = 1.0
    k = bisect.bisect_right(S.get("sw_l_idx", []), i)
    if k >= 2:
        i1, p1 = S["swings_l"][k - 2]
        i2, p2 = S["swings_l"][k - 1]
        if p2 < p1 and r[i1] is not None and r[i2] is not None and r[i2] > r[i1] + 2.0:
            bull = 1.0
    return bull, bear


def V_at(S, i, candles_cache=None):
    """Scalar snapshot of bar i (names available inside user rules). O(1) per call."""
    g = lambda k: (S[k][i] if i < len(S[k]) else None) if k in S else None  # noqa: E731
    c, o, h, l = S["c"], S["o"], S["h"], S["l"]
    body = abs(c[i] - o[i])
    rng = h[i] - l[i]
    upper = h[i] - max(o[i], c[i])
    lower = min(o[i], c[i]) - l[i]
    pats = _candle_flags(o, h, l, c, i)
    bull_div, bear_div = _divergence_flags(S, i)
    V = {
        "open": o[i], "high": h[i], "low": l[i], "close": c[i], "volume": S["v"][i],
        "body": body, "range": rng, "upper_wick": upper, "lower_wick": lower,
        "prev_high": h[i - 1] if i > 0 else h[i], "prev_low": l[i - 1] if i > 0 else l[i],
        "prev_close": c[i - 1] if i > 0 else c[i],
        "bull_engulfing": 1.0 if "bullish_engulfing" in pats else 0.0,
        "bear_engulfing": 1.0 if "bearish_engulfing" in pats else 0.0,
        "hammer": 1.0 if "hammer" in pats else 0.0,
        "shooting_star": 1.0 if "shooting_star" in pats else 0.0,
        "doji": 1.0 if "doji" in pats else 0.0,
        "inside_bar": 1.0 if "inside_bar" in pats else 0.0,
        "bull_divergence": bull_div,
        "bear_divergence": bear_div,
    }
    for k in ("ema9", "ema20", "ema50", "ema200", "rsi", "macd", "macd_signal", "macd_hist", "atr",
              "adx", "plus_di", "minus_di", "bb_upper", "bb_mid", "bb_lower", "stoch_k", "stoch_d",
              "vol_ratio", "zscore", "dist_vwap_atr", "dist_ema20_atr", "donchian_high", "donchian_low"):
        val = g(k)
        V[k] = float("nan") if val is None else val
    vw = g("vwap")
    V["vwap"] = float("nan") if vw is None else vw
    return V


# --------------------------------------------------------------------------- #
#  Built-in strategies. Each returns dict(dir=-1/0/1, strength 0..10, reason)
# --------------------------------------------------------------------------- #

def _near(a, b, tol):
    return a is not None and b is not None and abs(a - b) <= tol


def _crossed_up(A, B, i, look=1):
    for k in range(1, look + 1):
        if i - k < 0:
            return False
        a0, b0 = A[i - k - 1], B[i - k - 1]
        a1, b1 = A[i - k], B[i - k]
        if None not in (a0, b0, a1, b1) and a0 <= b0 and a1 > b1:
            return True
    return False


def _crossed_down(A, B, i, look=1):
    for k in range(1, look + 1):
        if i - k < 0:
            return False
        a0, b0 = A[i - k - 1], B[i - k - 1]
        a1, b1 = A[i - k], B[i - k]
        if None not in (a0, b0, a1, b1) and a0 >= b0 and a1 < b1:
            return True
    return False


def _out(d, s, reason):
    return {"dir": d, "strength": round(float(s), 1), "reason": reason}


def st_ema_cross(S, i):
    if S["ema20"][i] is None or S["ema50"][i] is None:
        return _out(0, 0, "not enough data")
    if _crossed_up(S["ema20"], S["ema50"], i, 2) and (S["adx"][i] or 0) >= 18:
        return _out(1, 6 + (1 if (S["ema200"][i] and S["c"][i] > S["ema200"][i]) else 0), "EMA20 crossed above EMA50, ADX>=18")
    if _crossed_down(S["ema20"], S["ema50"], i, 2) and (S["adx"][i] or 0) >= 18:
        return _out(-1, 6 + (1 if (S["ema200"][i] and S["c"][i] < S["ema200"][i]) else 0), "EMA20 crossed below EMA50, ADX>=18")
    return _out(0, 0, "no cross")


def st_ma_ribbon(S, i):
    e20, e50, e200, c = S["ema20"][i], S["ema50"][i], S["ema200"][i], S["c"][i]
    r = S["rsi"][i]
    if None in (e20, e50, e200, r):
        return _out(0, 0, "not enough data")
    if e20 > e50 > e200 and r < 60 and abs(c - e20) / (S["atr"][i] or 1) < 1.0:
        return _out(1, 7, "EMA stack up + pullback to EMA20, RSI<60")
    if e20 < e50 < e200 and r > 40 and abs(c - e20) / (S["atr"][i] or 1) < 1.0:
        return _out(-1, 7, "EMA stack down + pullback to EMA20, RSI>40")
    return _out(0, 0, "no trend pullback")


def st_donchian_breakout(S, i):
    dh, dl, c = S["donchian_high"][i], S["donchian_low"][i], S["c"][i]
    vr = S["vol_ratio"][i] or 0
    if dh is not None and c > dh and vr >= 1.2:
        return _out(1, 6 + min(2.0, vr), "close broke 20-bar high (%.4g) with volume %.1fx" % (dh, vr))
    if dl is not None and c < dl and vr >= 1.2:
        return _out(-1, 6 + min(2.0, vr), "close broke 20-bar low (%.4g) with volume %.1fx" % (dl, vr))
    return _out(0, 0, "no breakout")


def st_rsi_mean_reversion(S, i):
    r = S["rsi"][i]
    if r is None:
        return _out(0, 0, "not enough data")
    e200 = S["ema200"][i]
    if r < 30 and (e200 is None or S["c"][i] > e200):
        return _out(1, 6, "RSI %.1f oversold in a non-bearish market" % r)
    if r > 70 and (e200 is None or S["c"][i] < e200):
        return _out(-1, 6, "RSI %.1f overbought in a non-bullish market" % r)
    return _out(0, 0, "RSI neutral")


def st_bollinger_reversion(S, i):
    lo, up, z, r = S["bb_lower"][i], S["bb_upper"][i], S["zscore"][i], S["rsi"][i]
    if None in (lo, up, z, r):
        return _out(0, 0, "not enough data")
    if S["c"][i] < lo and z < -2 and r < 35:
        return _out(1, 6, "close below lower band, z %.2f, RSI %.1f" % (z, r))
    if S["c"][i] > up and z > 2 and r > 65:
        return _out(-1, 6, "close above upper band, z %.2f, RSI %.1f" % (z, r))
    return _out(0, 0, "price inside the bands")


def st_macd_cross(S, i):
    if S["macd"][i] is None or S["macd_signal"][i] is None:
        return _out(0, 0, "not enough data")
    if _crossed_up(S["macd"], S["macd_signal"], i, 2):
        return _out(1, 6, "MACD crossed above signal")
    if _crossed_down(S["macd"], S["macd_signal"], i, 2):
        return _out(-1, 6, "MACD crossed below signal")
    return _out(0, 0, "no MACD cross")


def st_smc_order_block(S, i):
    """Price back inside a recent order block (causal list precomputed once per series)."""
    ev = S.get("ob_events") or []
    idx = S.get("ob_idx") or []
    if not ev:
        return _out(0, 0, "no order block touch")
    k = bisect.bisect_right(idx, i)          # events formed at or before bar i
    c = S["c"][i]
    A = S["atr"][i] or 1
    for e in reversed(ev[max(0, k - 6):k]):
        if e["dir"] == "bull" and e["low"] - 0.2 * A <= c <= e["high"] + 0.2 * A:
            return _out(1, 7, "price inside bullish order block %.4g-%.4g" % (e["low"], e["high"]))
        if e["dir"] == "bear" and e["low"] - 0.2 * A <= c <= e["high"] + 0.2 * A:
            return _out(-1, 7, "price inside bearish order block %.4g-%.4g" % (e["low"], e["high"]))
    return _out(0, 0, "no order block touch")


def st_fvg_retest(S, i):
    """Price back inside a recent fair value gap (gap must be at least 2 bars old)."""
    ev = S.get("fvg_events") or []
    idx = S.get("fvg_idx") or []
    if not ev:
        return _out(0, 0, "no FVG retest")
    hi_k = bisect.bisect_right(idx, i - 2)
    lo_k = bisect.bisect_left(idx, i - 60)
    c = S["c"][i]
    A = S["atr"][i] or 1
    for e in reversed(ev[lo_k:hi_k]):
        inside = e["low"] - 0.1 * A <= c <= e["high"] + 0.1 * A
        if inside and e["dir"] == "bull":
            return _out(1, 7, "price back inside bullish FVG %.4g-%.4g" % (e["low"], e["high"]))
        if inside and e["dir"] == "bear":
            return _out(-1, 7, "price back inside bearish FVG %.4g-%.4g" % (e["low"], e["high"]))
    return _out(0, 0, "no FVG retest")


def st_liquidity_sweep(S, i):
    h, l, c, o = S["h"], S["l"], S["c"], S["o"]
    if i < 5:
        return _out(0, 0, "not enough data")
    # recent swing before the last 2 bars
    prior_h = [p for idx, p in S["swings_h"] if idx < i - 1][-1] if len(S["swings_h"]) else None
    prior_l = [p for idx, p in S["swings_l"] if idx < i - 1][-1] if len(S["swings_l"]) else None
    if prior_l and l[i] < prior_l and c[i] > prior_l and c[i] > o[i]:
        return _out(1, 7, "wick swept the swing low %.4g and closed back above" % prior_l)
    if prior_h and h[i] > prior_h and c[i] < prior_h and c[i] < o[i]:
        return _out(-1, 7, "wick swept the swing high %.4g and closed back below" % prior_h)
    return _out(0, 0, "no sweep")


def st_sr_range(S, i):
    """Support/resistance touch using clustered swing zones (cached swings within the last 150 bars)."""
    if i < 30:
        return _out(0, 0, "not enough data")
    A = S["atr"][i] or 1
    idx_h, idx_l = S.get("sw_h_idx") or [], S.get("sw_l_idx") or []
    kh_hi = bisect.bisect_right(idx_h, i - 2); kh_lo = bisect.bisect_left(idx_h, i - 150)
    kl_hi = bisect.bisect_right(idx_l, i - 2); kl_lo = bisect.bisect_left(idx_l, i - 150)
    sh = S["swings_h"][kh_lo:kh_hi]
    sl = S["swings_l"][kl_lo:kl_hi]
    if not sh and not sl:
        return _out(0, 0, "no swings in range")
    sup = scan.cluster_zones([(p, j) for j, p in sl], A * 0.7)
    res = scan.cluster_zones([(p, j) for j, p in sh], A * 0.7)
    px = S["c"][i]
    for z in sup:
        if z["touches"] >= 2 and z["low"] - 0.3 * A <= px <= z["high"] + 0.3 * A:
            return _out(1, 6 + min(2, z["touches"] - 2), "price at %d-touch support %.4g-%.4g" % (z["touches"], z["low"], z["high"]))
    for z in res:
        if z["touches"] >= 2 and z["low"] - 0.3 * A <= px <= z["high"] + 0.3 * A:
            return _out(-1, 6 + min(2, z["touches"] - 2), "price at %d-touch resistance %.4g-%.4g" % (z["touches"], z["low"], z["high"]))
    return _out(0, 0, "price not at a tested zone")


def st_vwap_fade(S, i):
    d, r = S["dist_vwap_atr"][i], S["rsi"][i]
    if d is None or r is None:
        return _out(0, 0, "not enough data")
    if d <= -2 and r < 35:
        return _out(1, 6, "price %.1f ATR below VWAP, RSI %.1f" % (d, r))
    if d >= 2 and r > 65:
        return _out(-1, 6, "price %.1f ATR above VWAP, RSI %.1f" % (d, r))
    return _out(0, 0, "near VWAP")


def st_fib_pullback(S, i):
    if i < 60:
        return _out(0, 0, "not enough data")
    fib = fib_levels(S["h"][:i + 1], S["l"][:i + 1], 120)
    c = S["c"][i]
    zlo, zhi = fib["zone_0382_0618"]
    if fib["direction"] == "up" and zlo <= c <= zhi and (S["ema50"][i] or 0) and S["ema20"][i] and S["ema20"][i] > S["ema50"][i]:
        return _out(1, 7, "uptrend pullback into 38.2-61.8%% fib (%.4g-%.4g)" % (zlo, zhi))
    if fib["direction"] == "down" and zlo <= c <= zhi and S["ema20"][i] and S["ema50"][i] and S["ema20"][i] < S["ema50"][i]:
        return _out(-1, 7, "downtrend bounce into 38.2-61.8%% fib (%.4g-%.4g)" % (zlo, zhi))
    return _out(0, 0, "price outside the fib zone")


def st_trend_pullback(S, i):
    c, o = S["c"][i], S["o"][i]
    e20, e50 = S["ema20"][i], S["ema50"][i]
    r = S["rsi"][i]
    if None in (e20, e50, r) or i < 2:
        return _out(0, 0, "not enough data")
    if e20 > e50 and 38 <= r <= 58 and S["l"][i] <= e20 <= S["h"][i] and c > o and c > e20:
        return _out(1, 7, "uptrend pullback: candle reclaimed EMA20, RSI %.1f" % r)
    if e20 < e50 and 42 <= r <= 62 and S["l"][i] <= e20 <= S["h"][i] and c < o and c < e20:
        return _out(-1, 7, "downtrend pullback: candle rejected EMA20, RSI %.1f" % r)
    return _out(0, 0, "no pullback trigger")


def st_stoch_reversal(S, i):
    k, d = S["stoch_k"][i], S["stoch_d"][i]
    if k is None or d is None:
        return _out(0, 0, "not enough data")
    if k < 22 and _crossed_up(S["stoch_k"], S["stoch_d"], i, 1):
        return _out(1, 6, "Stochastic crossed up from oversold (%.1f)" % k)
    if k > 78 and _crossed_down(S["stoch_k"], S["stoch_d"], i, 1):
        return _out(-1, 6, "Stochastic crossed down from overbought (%.1f)" % k)
    return _out(0, 0, "no stochastic signal")


def st_divergence(S, i):
    if i < 30:
        return _out(0, 0, "not enough data")
    dv = divergence(S["h"][:i + 1], S["l"][:i + 1], S["c"][:i + 1])
    for d in dv:
        if d["type"] == "bullish_divergence":
            return _out(1, 7, d["note"])
        if d["type"] == "bearish_divergence":
            return _out(-1, 7, d["note"])
    return _out(0, 0, "no divergence")


def st_candle_at_level(S, i):
    if i < 30:
        return _out(0, 0, "not enough data")
    pats = set(candle_patterns(S["o"][:i + 1], S["h"][:i + 1], S["l"][:i + 1], S["c"][:i + 1]))
    bull = pats & {"bullish_engulfing", "hammer", "bullish_marubozu"}
    bear = pats & {"bearish_engulfing", "shooting_star", "bearish_marubozu"}
    if bull and S["rsi"][i] is not None and S["rsi"][i] < 45:
        return _out(1, 6, "reversal candle %s with RSI %.1f" % ("/".join(bull), S["rsi"][i]))
    if bear and S["rsi"][i] is not None and S["rsi"][i] > 55:
        return _out(-1, 6, "reversal candle %s with RSI %.1f" % ("/".join(bear), S["rsi"][i]))
    return _out(0, 0, "no reversal candle")


# Market-regime tag per strategy. "trend" strategies only fire when ADX >= adx_trend_threshold,
# "range" strategies only when ADX < threshold, "any" always. Prevents trend/breakout entries in chop
# and mean-reversion entries in strong trends (see references/backtest.md, "Regime filter").
REGIME = {
    "ema_cross_trend": "trend", "ma_ribbon_pullback": "trend", "trend_pullback_ema20": "trend",
    "donchian_breakout": "trend", "fib_pullback": "trend", "smc_order_block": "trend", "fvg_retest": "trend",
    "rsi_mean_reversion": "range", "bollinger_reversion": "range", "stoch_reversal": "range",
    "vwap_fade": "range", "sr_range_touch": "range",
    "macd_cross": "any", "liquidity_sweep": "any", "rsi_divergence": "any", "candle_at_level": "any",
}
ADX_TREND_THRESHOLD = 20.0


def market_regime(S, i, adx_trend_threshold=ADX_TREND_THRESHOLD):
    """Return 'trend' when ADX(i) >= threshold, 'range' otherwise ('unknown' when ADX missing)."""
    try:
        a = S["adx"][i]
    except (KeyError, IndexError):
        return "unknown"
    if a is None:
        return "unknown"
    return "trend" if a >= adx_trend_threshold else "range"


def regime_ok(S, i, name, adx_trend_threshold=ADX_TREND_THRESHOLD):
    """True when the strategy's regime tag matches the current market regime."""
    tag = REGIME.get(name, "any")
    if tag == "any":
        return True
    reg = market_regime(S, i, adx_trend_threshold)
    return reg == "unknown" or reg == tag


BUILTINS = {
    "ema_cross_trend": ("Trend following", st_ema_cross),
    "ma_ribbon_pullback": ("Trend following", st_ma_ribbon),
    "donchian_breakout": ("Breakout", st_donchian_breakout),
    "trend_pullback_ema20": ("Trend pullback", st_trend_pullback),
    "rsi_mean_reversion": ("Mean reversion", st_rsi_mean_reversion),
    "bollinger_reversion": ("Mean reversion", st_bollinger_reversion),
    "macd_cross": ("Momentum", st_macd_cross),
    "stoch_reversal": ("Momentum", st_stoch_reversal),
    "smc_order_block": ("SMC / ICT", st_smc_order_block),
    "fvg_retest": ("SMC / ICT", st_fvg_retest),
    "liquidity_sweep": ("SMC / ICT", st_liquidity_sweep),
    "sr_range_touch": ("Support / resistance", st_sr_range),
    "vwap_fade": ("VWAP", st_vwap_fade),
    "fib_pullback": ("Fibonacci", st_fib_pullback),
    "rsi_divergence": ("Divergence", st_divergence),
    "candle_at_level": ("Price action", st_candle_at_level),
}


# --------------------------------------------------------------------------- #
#  User strategies (JSON rules)
# --------------------------------------------------------------------------- #

_RULE_OK = re.compile(r"^[0-9a-zA-Z_\.\s<>=!+\-*/()]+$")


def eval_rule(expr, V):
    if not _RULE_OK.match(expr):
        raise ValueError("illegal characters in rule: %r" % expr)
    try:
        return bool(eval(expr, {"__builtins__": {}}, V))  # noqa: S307 (sanitised, no builtins)
    except Exception:  # noqa: BLE001
        return False


def eval_rule_value(expr, V):
    if not _RULE_OK.match(expr):
        raise ValueError("illegal characters in rule: %r" % expr)
    return eval(expr, {"__builtins__": {}}, V)  # noqa: S307


def default_user_spec():
    return {
        "name": "my_pullback_v1",
        "description": "Buy the first pullback to EMA20 in an uptrend when volume confirms.",
        "style": "trend pullback",
        "direction": "long",
        "entry": ["ema20 > ema50", "close > ema200", "rsi < 55", "dist_ema20_atr < 0.8", "close > open"],
        "filters": ["adx > 18"],
        "stop": {"mode": "atr", "mult": 1.5},
        "targets": [{"r": 2.0}, {"r": 3.5}],
        "min_rr": 2.0,
        "risk_pct": 1.0,
    }


def load_user_specs(path):
    specs = []
    if os.path.isdir(path):
        for f in sorted(os.listdir(path)):
            if f.lower().endswith(".json"):
                with open(os.path.join(path, f), encoding="utf-8") as fh:
                    specs.append(json.load(fh))
    else:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        specs = data if isinstance(data, list) else [data]
    for s in specs:
        if "name" not in s or ("entry" not in s and "entry_long" not in s and "entry_short" not in s):
            raise SystemExit("user strategy %r needs 'name' and 'entry' (or entry_long/entry_short)" % s.get("name"))
    return specs


def eval_user_spec(spec, S, i):
    V = V_at(S, i)
    direction = str(spec.get("direction", "both")).lower()
    rules_ok = lambda rules: all(eval_rule(r, V) for r in rules)  # noqa: E731
    filters = spec.get("filters") or []
    if filters and not rules_ok(filters):
        return _out(0, 0, "filter failed")
    if direction in ("long", "both"):
        rules = spec.get("entry_long") if direction == "both" else spec.get("entry")
        if rules and rules_ok(rules):
            return _out(1, float(spec.get("score", 7)), "all entry rules true: " + "; ".join(rules))
    if direction in ("short", "both"):
        rules = spec.get("entry_short") if direction == "both" else spec.get("entry")
        if rules and rules_ok(rules):
            return _out(-1, float(spec.get("score", 7)), "all entry rules true: " + "; ".join(rules))
    return _out(0, 0, "conditions not met")


# --------------------------------------------------------------------------- #
#  Public API
# --------------------------------------------------------------------------- #

def evaluate_all(S, i, user_specs=None, only=None, regime_filter=True, adx_trend_threshold=ADX_TREND_THRESHOLD,
                 direction_filter=None, allowed=None):
    """Returns list of {name, style, dir, strength, reason}. With regime_filter=True a strategy only fires
    in its own market regime (ADX >= threshold for trend strategies, ADX < threshold for range strategies).
    direction_filter="ema200": LONG signals only above EMA200, SHORT only below it.
    allowed=[names]: whitelist of built-in strategies (others are reported as blocked)."""
    out = []
    reg = market_regime(S, i, adx_trend_threshold)
    for name, (style, fn) in BUILTINS.items():
        if only and name not in only:
            continue
        if allowed is not None and name not in allowed:
            out.append({"name": name, "style": style, "dir": 0, "strength": 0,
                        "reason": "not in allowed list for this timeframe/preset"})
            continue
        if regime_filter and not regime_ok(S, i, name, adx_trend_threshold):
            out.append({"name": name, "style": style, "dir": 0, "strength": 0,
                        "reason": "regime mismatch: ADX says %s, strategy needs %s" % (reg, REGIME.get(name, "any"))})
            continue
        r = fn(S, i)
        d = r["dir"]
        reason = r["reason"]
        if d and direction_filter == "ema200":
            e200 = S["ema200"][i] if S.get("ema200") else None
            close = S["c"][i]
            if e200 is not None and ((d == 1 and close < e200) or (d == -1 and close > e200)):
                d, reason = 0, "direction filter: %s against EMA200" % ("LONG" if r["dir"] == 1 else "SHORT")
        out.append({"name": name, "style": style, "dir": d, "strength": r["strength"] if d else 0, "reason": reason})
    for spec in (user_specs or []):
        r = eval_user_spec(spec, S, i)
        out.append({"name": spec.get("name", "user"), "style": spec.get("style", "user"), "dir": r["dir"],
                    "strength": r["strength"], "reason": r["reason"], "user": True})
    return out


def consensus(signals):
    longs = [s for s in signals if s["dir"] == 1]
    shorts = [s for s in signals if s["dir"] == -1]
    ws = sum(s["strength"] for s in longs)
    ws_s = sum(s["strength"] for s in shorts)
    bias = "NEUTRAL"
    if len(longs) >= 2 and ws > ws_s * 1.3 and len(longs) > len(shorts):
        bias = "LONG"
    elif len(shorts) >= 2 and ws_s > ws * 1.3 and len(shorts) > len(longs):
        bias = "SHORT"
    return {"bias": bias, "long_signals": len(longs), "short_signals": len(shorts),
            "long_weight": round(ws, 1), "short_weight": round(ws_s, 1)}


# --------------------------------------------------------------------------- #
#  CLI
# --------------------------------------------------------------------------- #

def main():
    ap = argparse.ArgumentParser(description="Run built-in + user strategies on OHLCV data.")
    ap.add_argument("file", nargs="?")
    ap.add_argument("--symbol"); ap.add_argument("--timeframe", default="1h")
    ap.add_argument("--user", help="user strategy JSON file")
    ap.add_argument("--user-dir", help="folder with user strategy JSON files")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-regime-filter", action="store_true", help="evaluate strategies in every market regime")
    ap.add_argument("--adx-trend", type=float, default=ADX_TREND_THRESHOLD, help="ADX threshold between ranging and trending")
    ap.add_argument("--direction-filter", choices=["none", "ema200"], default="none", help="trade only with the EMA200 direction")
    ap.add_argument("--preset", help="apply a preset from preset.py (e.g. 'edge') — whitelist per timeframe, EMA200 direction, ADX gate, excluded agent winners")
    ap.add_argument("--list", action="store_true", help="list built-in strategies")
    ap.add_argument("--template", help="write an example user strategy JSON here")
    a = ap.parse_args()

    if a.list:
        print("Built-in strategies (regime: trend needs ADX >= %.0f, range needs ADX < %.0f):" % (ADX_TREND_THRESHOLD, ADX_TREND_THRESHOLD))
        for name, (style, _) in BUILTINS.items():
            print("  %-24s %-22s regime=%s" % (name, style, REGIME.get(name, "any")))
        return
    if a.template:
        with open(a.template, "w", encoding="utf-8") as fh:
            json.dump(default_user_spec(), fh, indent=1, ensure_ascii=False)
        print("template written:", a.template)
        return
    if not a.file:
        ap.print_help(); return

    t, o, h, l, c, v = scan.load_any(a.file)
    if len(c) < 60:
        raise SystemExit("need at least 60 candles")
    S = build_series(o, h, l, c, v)
    i = len(c) - 1
    specs = []
    if a.user:
        specs += load_user_specs(a.user)
    if a.user_dir:
        specs += load_user_specs(a.user_dir)
    pre = pst.get_preset(a.preset) if a.preset else None
    allowed = pst.allowed_for(pre, a.timeframe) if pre else None
    direction_filter = (pre or {}).get("direction_filter") if pre else (None if a.direction_filter == "none" else a.direction_filter)
    adx_thresh = (pre or {}).get("adx_min", a.adx_trend) if pre else a.adx_trend
    sigs = evaluate_all(S, i, specs, regime_filter=not a.no_regime_filter, adx_trend_threshold=adx_thresh,
                        direction_filter=direction_filter, allowed=allowed)
    if pre:
        sigs = pst.filter_signals(sigs, S, i, a.timeframe, pre, adx=adx_thresh)
    cons = consensus(sigs)
    symbol = a.symbol or os.path.splitext(os.path.basename(a.file))[0]

    if a.json:
        print(json.dumps({"symbol": symbol, "timeframe": a.timeframe, "price": c[-1], "consensus": cons, "signals": sigs},
                         indent=1, ensure_ascii=False))
        return

    print("STRATEGY SCAN  %s  %s   price %s  (%d candles)   regime=%s (ADX %.1f)%s%s" % (
        symbol, a.timeframe, c[-1], len(c), market_regime(S, i, adx_thresh),
        (S["adx"][i] if S["adx"][i] is not None else float("nan")),
        "" if not a.no_regime_filter else "  [regime filter OFF]",
        ("  preset=%s" % pre["name"]) if pre else ""))
    print("%-24s %-20s %-6s %-9s %s" % ("STRATEGY", "STYLE", "SIGNAL", "STRENGTH", "WHY"))
    active = 0
    for s in sigs:
        d = {1: "LONG", -1: "SHORT", 0: "–"}[s["dir"]]
        if s["dir"]:
            active += 1
        if s["dir"] or s["strength"]:
            print("%-24s %-20s %-6s %-9s %s" % (s["name"], s["style"][:20], d, s["strength"], s["reason"]))
    print("-" * 78)
    print("CONSENSUS: %s   (long signals: %d, weight %.1f | short signals: %d, weight %.1f)" % (
        cons["bias"], cons["long_signals"], cons["long_weight"], cons["short_signals"], cons["short_weight"]))
    print("Only setups that fired are listed. Combine with scan.py plan + capital.py sizing.")
    print("Not financial advice — use a stop.")


if __name__ == "__main__":
    main()
