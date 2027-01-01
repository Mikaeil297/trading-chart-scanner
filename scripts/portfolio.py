#!/usr/bin/env python3
"""
Portfolio risk toolbox: correlation matrix, risk-parity weights, historical VaR,
expected shortfall and stress scenarios across a set of assets.

Input: a folder with one CSV/JSON per symbol (same format as scan.py reads).
Bars are treated as the return period of the file (use daily data for daily VaR).

Usage
  python3 portfolio.py corr    --dir data
  python3 portfolio.py weights --dir data --method risk_parity | inv_vol | equal
  python3 portfolio.py var     --dir data --weights "BTCUSDT=0.5,ETHUSDT=0.5" --confidence 95
  python3 portfolio.py stress  --dir data --weights "BTCUSDT=0.5,ETHUSDT=0.5" --shock -0.25
  python3 portfolio.py stress  --dir data --weights "BTCUSDT=0.5,ETHUSDT=0.5" --shock-json "{\"BTCUSDT\":-0.3,\"ETHUSDT\":-0.45}"
"""

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan  # noqa: E402


def load_returns(d):
    out = {}
    for f in sorted(os.listdir(d)):
        if not f.lower().endswith((".csv", ".json")):
            continue
        sym = os.path.splitext(f)[0]
        try:
            t, o, h, l, c, v = scan.load_any(os.path.join(d, f))
        except Exception:  # noqa: BLE001
            continue
        if len(c) < 30:
            continue
        rets = [c[i] / c[i - 1] - 1.0 for i in range(1, len(c)) if c[i - 1] > 0]
        out[sym] = rets
    return out


def stats(xs):
    n = len(xs)
    m = sum(xs) / n
    var = sum((x - m) ** 2 for x in xs) / max(1, n - 1)
    return m, math.sqrt(var)


def corr(a, b):
    n = min(len(a), len(b))
    a, b = a[-n:], b[-n:]
    ma, sa = stats(a); mb, sb = stats(b)
    if sa == 0 or sb == 0:
        return 0.0
    cov = sum((a[i] - ma) * (b[i] - mb) for i in range(n)) / (n - 1)
    return cov / (sa * sb)


def percentile(sorted_xs, p):
    if not sorted_xs:
        return 0.0
    k = (len(sorted_xs) - 1) * p / 100.0
    f = int(math.floor(k)); cidx = min(len(sorted_xs) - 1, f + 1)
    return sorted_xs[f] + (sorted_xs[cidx] - sorted_xs[f]) * (k - f)


def aligned(rets, syms):
    n = min(len(rets[s]) for s in syms)
    return {s: rets[s][-n:] for s in syms}, n


def parse_weights(s, syms):
    if not s:
        w = 1.0 / len(syms)
        return {x: w for x in syms}
    out = {}
    for part in s.split(","):
        k, v = part.split("=")
        out[k.strip()] = float(v)
    tot = sum(out.values())
    if tot > 1.5:  # given in percents
        out = {k: v / 100.0 for k, v in out.items()}; tot = sum(out.values())
    return {k: v / tot for k, v in out.items()}


def cmd_corr(a):
    rets = load_returns(a.dir)
    syms = sorted(rets)
    print("CORRELATION MATRIX (%d assets, %d bars each)" % (len(syms), min(len(rets[s]) for s in syms)))
    print("%-12s" % "" + " ".join("%8s" % s[:8] for s in syms))
    for s in syms:
        print("%-12s" % s[:12] + " ".join("%8.2f" % corr(rets[s], rets[x]) for x in syms))
    print("\nHigh correlation (>0.7) means the positions are one bet — size them as one bucket.")


def cmd_weights(a):
    rets = load_returns(a.dir)
    syms = sorted(rets)
    data, n = aligned(rets, syms)
    vol = {s: stats(data[s])[1] for s in syms}
    if a.method == "equal":
        w = {s: 1.0 / len(syms) for s in syms}
    elif a.method == "inv_vol":
        inv = {s: 1.0 / (vol[s] or 1e-9) for s in syms}
        tot = sum(inv.values())
        w = {s: inv[s] / tot for s in syms}
    else:  # risk parity: equal risk contribution (iterative)
        w = {s: 1.0 / len(syms) for s in syms}
        C = [[corr(rets[s], rets[x]) * vol[s] * vol[x] for x in syms] for s in syms]
        for _ in range(200):
            wv = [w[s] for s in syms]
            # marginal risk contribution = (C w)_i * w_i ; target all equal
            rc = [wv[i] * sum(C[i][j] * wv[j] for j in range(len(syms))) for i in range(len(syms))]
            tot_rc = sum(rc) or 1.0
            target = tot_rc / len(syms)
            new = [wv[i] * (target / rc[i]) ** 0.5 if rc[i] > 0 else wv[i] for i in range(len(syms))]
            ssum = sum(new)
            new = [x / ssum for x in new]
            if max(abs(new[i] - wv[i]) for i in range(len(syms))) < 1e-8:
                wv = new; break
            w = {s: new[i] for i, s in enumerate(syms)}
        w = {s: wv[i] for i, s in enumerate(syms)}
    print("WEIGHTS (%s)" % a.method)
    for s in syms:
        print("  %-12s weight %6.1f%%   vol/bar %.2f%%" % (s, w[s] * 100, vol[s] * 100))
    print("  N bars used: %d" % n)


def cmd_var(a):
    rets = load_returns(a.dir)
    syms = sorted(rets)
    w = parse_weights(a.weights, syms)
    syms = [s for s in syms if s in w]
    data, n = aligned(rets, syms)
    port = [sum(w[s] * data[s][i] for s in syms) for i in range(n)]
    port_sorted = sorted(port)
    var_h = -percentile(port_sorted, 100 - a.confidence)
    tail = [x for x in port_sorted if x <= -var_h]
    es = -sum(tail) / len(tail) if tail else 0.0
    m, sd = stats(port)
    var_p = (1.645 if a.confidence >= 95 else 1.282) * sd - m
    print("PORTFOLIO VaR  weights: " + ", ".join("%s=%.0f%%" % (s, w[s] * 100) for s in syms))
    print("  bars %d | mean %.3f%% | vol %.3f%%" % (n, m * 100, sd * 100))
    print("  Historical VaR %.0f%%: %.2f%% per bar   (Expected Shortfall: %.2f%%)" % (a.confidence, var_h * 100, es * 100))
    print("  Parametric VaR %.0f%%: %.2f%% per bar" % (a.confidence, var_p * 100))


def cmd_stress(a):
    rets = load_returns(a.dir)
    syms = sorted(rets)
    w = parse_weights(a.weights, syms)
    syms = [s for s in syms if s in w]
    if a.shock_json:
        shock = json.loads(a.shock_json)
    else:
        shock = {s: a.shock for s in syms}
    for s in syms:
        shock.setdefault(s, a.shock)
    pnl = sum(w[s] * shock.get(s, a.shock) for s in syms)
    print("STRESS TEST: " + ", ".join("%s %+.0f%%" % (s, shock.get(s, a.shock) * 100) for s in syms))
    print("  portfolio impact: %+.2f%%  (on 10,000 account: %+.0f)" % (pnl * 100, pnl * 10000))
    print("  If this loss is more than your drawdown limit, cut position size before it happens.")


def main():
    ap = argparse.ArgumentParser(description="Portfolio risk toolbox")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("corr", "weights", "var", "stress"):
        sp = sub.add_parser(name)
        sp.add_argument("--dir", required=True)
        if name == "weights":
            sp.add_argument("--method", default="risk_parity", choices=["risk_parity", "inv_vol", "equal"])
        if name in ("var", "stress"):
            sp.add_argument("--weights")
            sp.add_argument("--confidence", type=float, default=95)
        if name == "stress":
            sp.add_argument("--shock", type=float, default=-0.2)
            sp.add_argument("--shock-json")
    a = ap.parse_args()
    {"corr": cmd_corr, "weights": cmd_weights, "var": cmd_var, "stress": cmd_stress}[a.cmd](a)


if __name__ == "__main__":
    main()
