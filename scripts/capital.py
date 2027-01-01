#!/usr/bin/env python3
"""
Capital management calculator for the trading-chart-scanner skill.

Subcommands
  size     position size from account, risk %, entry and stop (+ optional targets / leverage)
  kelly    optimal fraction from win rate and reward:risk (full Kelly, half Kelly)
  ruin     Monte-Carlo risk of ruin for a fixed-fractional system
  recover  how much gain is needed to recover a drawdown
  heat     total open risk from a positions JSON file

Examples
  python3 capital.py size --account 10000 --risk 1 --entry 63500 --stop 62900 --tp 64800 66000
  python3 capital.py size --account 10000 --risk 1 --scan scan.json --leverage 5
  python3 capital.py kelly --winrate 45 --rr 1.5
  python3 capital.py ruin --risk 1 --winrate 45 --rr 1.5 --trades 200
  python3 capital.py recover --dd 25
  python3 capital.py heat --file positions.json
"""

import argparse
import json
import math
import random


def f(x, nd=2):
    return ("%%.%df" % nd) % x


def cmd_size(a):
    entry, stop = a.entry, a.stop
    tp_list = list(a.tp or [])
    symbol = a.symbol or "?"
    side = "LONG" if (a.side or ("LONG" if stop < entry else "SHORT")) == "LONG" else "SHORT"
    dist = abs(entry - stop)
    if dist <= 0:
        raise SystemExit("entry and stop must differ")

    # optional: take the plan from a scan.py JSON result
    if a.scan:
        with open(a.scan, encoding="utf-8") as fh:
            r = json.load(fh)
        p = r.get("plan")
        if not p:
            raise SystemExit("no plan in %s (bias is %s)" % (a.scan, r.get("bias")))
        symbol = r.get("symbol", symbol)
        side = r.get("bias", side)
        entry = (p["entry_low"] + p["entry_high"]) / 2.0
        stop = p["stop"]
        dist = abs(entry - stop)
        tp_list = p.get("tp", [])

    risk_amount = a.account * a.risk / 100.0
    size = risk_amount / dist
    notional = size * entry
    margin = notional / a.leverage if a.leverage else notional
    pos_pct = notional / a.account * 100.0

    print("POSITION SIZE  %s  %s   account %s  risk %.2f%% (= %s)" % (symbol, side, f(a.account, 2), a.risk, f(risk_amount, 2)))
    print("  Entry %s | Stop %s | distance %s (%.2f%%)" % (f(entry, 6), f(stop, 6), f(dist, 6), dist / entry * 100))
    print("  Size          : %s units" % f(size, 6))
    print("  Notional value: %s  (%.1f%% of account)" % (f(notional, 2), pos_pct))
    if a.leverage:
        print("  Margin at %sx  : %s  (liquidation must stay far beyond the stop)" % (f(a.leverage, 1), f(margin, 2)))
        if a.leverage > 10:
            print("  WARNING: leverage > 10x — a small wick can liquidate before the stop.")
    print("  Max loss      : %s (%.2f%% of account)" % (f(risk_amount, 2), a.risk))
    for i, tp in enumerate(tp_list, 1):
        rr = abs(tp - entry) / dist
        print("  TP%d %s  ->  R:R 1:%s   (+%s)" % (i, f(tp, 6), f(rr, 2), f(risk_amount * rr, 2)))
    if a.risk > 2:
        print("  WARNING: risk per trade above 2% is aggressive (rule: 0.5-1%).")
    if pos_pct > 100 and not a.leverage:
        print("  NOTE: notional is larger than the account — this needs leverage or a smaller size.")
    print()
    print("Rules: total open risk <= 3-5% of account; correlated pairs count as one bucket; after -2R in a day stop.")


def cmd_kelly(a):
    p = a.winrate / 100.0
    q = 1 - p
    b = a.rr
    if b <= 0:
        raise SystemExit("rr must be > 0")
    edge = p * b - q
    kelly = edge / b
    print("KELLY  win rate %.1f%%  R:R 1:%s  ->  edge per trade %+.3f R" % (a.winrate, f(b, 2), edge))
    if kelly <= 0:
        print("  Kelly fraction: %.2f%%  ->  negative edge: do not trade this system." % (kelly * 100))
        return
    print("  Full Kelly    : %.2f%% of account per trade" % (kelly * 100))
    print("  Half Kelly    : %.2f%%  (recommended practical ceiling; use 0.5-1%% regardless)" % (kelly * 50))
    print("  Note: Kelly assumes the win rate and R:R are stable and known — they are not. Cap at 1-2%.")


def cmd_ruin(a):
    random.seed(a.seed)
    p = a.winrate / 100.0
    ruin_level = a.account * (1 - a.ruin_dd / 100.0)
    hits, ends, dds = 0, [], []
    for _ in range(a.sims):
        eq = a.account
        peak = eq
        mdd = 0.0
        ruined = False
        for _t in range(a.trades):
            r = a.rr if random.random() < p else -1.0
            eq *= (1 + (a.risk / 100.0) * r)
            peak = max(peak, eq)
            mdd = max(mdd, 1 - eq / peak)
            if eq <= ruin_level:
                ruined = True
                break
        hits += 1 if ruined else 0
        ends.append(eq)
        dds.append(mdd * 100)
    ends.sort(); dds.sort()
    n = len(ends)
    print("RISK OF RUIN (Monte Carlo, %d sims, seed %d)" % (a.sims, a.seed))
    print("  System: win rate %.1f%%, R:R 1:%s, risk %.2f%%/trade, %d trades" % (a.winrate, f(a.rr, 2), a.risk, a.trades))
    print("  Ruin level: -%.0f%% (equity <= %s)" % (a.ruin_dd, f(ruin_level, 2)))
    print("  Probability of hitting ruin : %.2f%%" % (100.0 * hits / n))
    print("  Median ending equity        : %s  (start %s)" % (f(ends[n // 2], 2), f(a.account, 2)))
    print("  5th / 95th percentile       : %s / %s" % (f(ends[int(n * 0.05)], 2), f(ends[int(n * 0.95)], 2)))
    print("  Median max drawdown        : %.1f%%  (95th pct: %.1f%%)" % (dds[n // 2], dds[int(n * 0.95)]))
    print("  Interpretation: keep this number small (<5%). Cut risk % or R:R if it is high.")


def cmd_recover(a):
    dd = a.dd / 100.0
    if dd >= 1:
        raise SystemExit("dd must be < 100")
    print("RECOVER  drawdown -%.1f%%  ->  required gain +%.1f%%  (formula: dd / (1 - dd))" % (a.dd, dd / (1 - dd) * 100))
    for x in (5, 10, 20, 30, 40, 50, 70, 90):
        print("  -%2d%%  ->  +%5.1f%%" % (x, (x / 100.0) / (1 - x / 100.0) * 100))


def cmd_heat(a):
    with open(a.file, encoding="utf-8") as fh:
        pos = json.load(fh)
    if isinstance(pos, dict):
        pos = pos.get("positions", [])
    total = 0.0
    buckets = {}
    print("PORTFOLIO HEAT")
    for p in pos:
        r = float(p.get("risk_pct", 0))
        total += r
        b = p.get("bucket") or p.get("symbol", "?")
        buckets[b] = buckets.get(b, 0) + r
        print("  %-10s %-6s risk %.2f%%  bucket %s" % (p.get("symbol", "?"), p.get("side", ""), r, b))
    print("  TOTAL HEAT: %.2f%%" % total)
    for b, r in buckets.items():
        if r > 2.0:
            print("  WARNING: bucket %s carries %.2f%% (correlated positions count as one bet)" % (b, r))
    if total > 5:
        print("  WARNING: total heat above 5% — reduce or hedge.")
    elif total > 3:
        print("  NOTE: total heat is 3-5% — at the upper limit.")
    else:
        print("  OK: within the 3-5% guideline.")


def main():
    ap = argparse.ArgumentParser(description="Capital management tools.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("size"); s.add_argument("--account", type=float, required=True)
    s.add_argument("--risk", type=float, default=1.0); s.add_argument("--entry", type=float)
    s.add_argument("--stop", type=float); s.add_argument("--tp", nargs="*", type=float)
    s.add_argument("--leverage", type=float); s.add_argument("--symbol"); s.add_argument("--side")
    s.add_argument("--scan", help="scan.py JSON output to take the plan from")

    k = sub.add_parser("kelly"); k.add_argument("--winrate", type=float, required=True); k.add_argument("--rr", type=float, required=True)
    r = sub.add_parser("ruin"); r.add_argument("--risk", type=float, default=1.0); r.add_argument("--winrate", type=float, required=True)
    r.add_argument("--rr", type=float, required=True); r.add_argument("--trades", type=int, default=200)
    r.add_argument("--account", type=float, default=10000); r.add_argument("--ruin-dd", type=float, default=50)
    r.add_argument("--sims", type=int, default=5000); r.add_argument("--seed", type=int, default=1)
    d = sub.add_parser("recover"); d.add_argument("--dd", type=float, required=True)
    h = sub.add_parser("heat"); h.add_argument("--file", required=True)

    a = ap.parse_args()
    {"size": cmd_size, "kelly": cmd_kelly, "ruin": cmd_ruin, "recover": cmd_recover, "heat": cmd_heat}[a.cmd](a)


if __name__ == "__main__":
    main()
