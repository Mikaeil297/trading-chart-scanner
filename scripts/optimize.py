#!/usr/bin/env python3
"""
Strategy lab: parameter optimisation with an in-sample / out-of-sample split.

Write your strategy JSON with {placeholders}, e.g.

{
  "name": "rsi_pullback_opt",
  "direction": "long",
  "entry": ["ema20 > ema50", "rsi < {rsi_max}", "close > ema200"],
  "stop": {"mode": "atr", "mult": "{stop_mult}"},
  "targets": [{"r": "{rr}"}],
  "min_rr": 1.5
}

then:

python3 optimize.py data.csv --user my_strategy.json \
    --param rsi_max=25,30,35,40 --param stop_mult=1.0,1.5,2.0 --param rr=1.5,2,3 \
    --metric avg_r --is-pct 70 --top 15 --out best_strategy.json

For every combination it runs backtest_pro on the in-sample part (first 70 % by default)
and then on the out-of-sample part. The table is sorted by the in-sample metric, and the
out-of-sample column shows whether the parameter choice holds up or is overfitted.
A quick sensitivity summary (best/worst value per parameter) is printed at the end.

Metrics: avg_r (default), total_r, profit_factor, win_rate, sqn, calmar.
"""

import argparse
import copy
import itertools
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan  # noqa: E402
import strategies as st  # noqa: E402
import backtest_pro as bp  # noqa: E402


def fill(obj, combo):
    if isinstance(obj, str):
        try:
            s = obj.format(**combo)
        except (KeyError, IndexError, ValueError):
            return obj
        try:
            return float(s)
        except ValueError:
            return s
    if isinstance(obj, list):
        return [fill(x, combo) for x in obj]
    if isinstance(obj, dict):
        return {k: fill(v, combo) for k, v in obj.items()}
    return obj


def run_spec(S, spec, start, end, rr, max_bars, fee, slip, spread):
    sig = lambda SS, i: st.eval_user_spec(spec, SS, i)  # noqa: E731
    tr = bp.simulate(S, sig, spec, rr=rr, max_bars=max_bars, fee_bps=fee, slip_bps=slip, spread_bps=spread,
                     start=start, end=end, warmup=max(start, 60))
    return bp.metrics(tr, 10000.0, 1.0)


def main():
    ap = argparse.ArgumentParser(description="Parameter optimisation with in-sample / out-of-sample check.")
    ap.add_argument("file")
    ap.add_argument("--user", required=True, help="strategy JSON containing {placeholders}")
    ap.add_argument("--param", action="append", required=True, help="name=v1,v2,v3 (repeatable)")
    ap.add_argument("--metric", default="avg_r", choices=["avg_r", "total_r", "profit_factor", "win_rate", "sqn", "calmar"])
    ap.add_argument("--is-pct", type=float, default=70.0, help="in-sample percent of bars")
    ap.add_argument("--rr", type=float, default=1.5)
    ap.add_argument("--max-bars", type=int, default=60)
    ap.add_argument("--fee-bps", type=float, default=4.0)
    ap.add_argument("--slip-bps", type=float, default=2.0)
    ap.add_argument("--spread-bps", type=float, default=0.0)
    ap.add_argument("--min-trades", type=int, default=3)
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--out", help="write the best strategy JSON (placeholders filled) here")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    with open(a.user, encoding="utf-8") as fh:
        base = json.load(fh)
    grid = {}
    for p in a.param:
        if "=" not in p:
            raise SystemExit("--param must look like name=v1,v2,v3")
        k, vals = p.split("=", 1)
        grid[k.strip()] = [x.strip() for x in vals.split(",") if x.strip()]
    names = list(grid)
    combos = list(itertools.product(*[grid[n] for n in names]))

    t, o, h, l, c, v = scan.load_any(a.file)
    n = len(c)
    S = st.build_series(o, h, l, c, v)
    is_end = max(80, int(n * a.is_pct / 100.0))

    rows = []
    for combo in combos:
        params = dict(zip(names, combo))
        spec = fill(copy.deepcopy(base), params)
        try:
            m_is = run_spec(S, spec, 0, is_end, a.rr, a.max_bars, a.fee_bps, a.slip_bps, a.spread_bps)
            m_oos = run_spec(S, spec, is_end, n, a.rr, a.max_bars, a.fee_bps, a.slip_bps, a.spread_bps)
        except Exception as e:  # noqa: BLE001
            print("combo %s failed: %s" % (params, e), file=sys.stderr); continue
        if not m_is.get("trades") or m_is["trades"] < a.min_trades:
            continue
        rows.append({"params": params, "is": m_is, "oos": m_oos, "spec": spec})

    if not rows:
        raise SystemExit("no combination produced enough trades — relax the rules or lower --min-trades")

    def val(m, key):
        x = m.get(key)
        return -1e9 if x is None else x

    rows.sort(key=lambda r: val(r["is"], a.metric), reverse=True)

    if a.json:
        print(json.dumps([{"params": r["params"], "is": r["is"], "oos": r["oos"]} for r in rows[:a.top]],
                         indent=1, ensure_ascii=False))
    else:
        print("OPTIMIZE  %s   combos=%d  valid=%d   IS=%d bars / OOS=%d bars   metric=%s" % (
            os.path.basename(a.file), len(combos), len(rows), is_end, n - is_end, a.metric))
        print("%-34s | %-38s | %s" % ("PARAMS", "IN-SAMPLE", "OUT-OF-SAMPLE"))
        print("%-34s | %-38s | %s" % ("", "trades  metric  totalR  PF", "trades  metric  totalR  PF"))
        for r in rows[:a.top]:
            p = " ".join("%s=%s" % (k, v) for k, v in r["params"].items())
            mi, mo = r["is"], r["oos"]
            print("%-34s | %5d  %7.2f  %+6.2f  %-4s | %5d  %7.2f  %+6.2f  %-4s" % (
                p[:34], mi["trades"], mi[a.metric], mi["total_r"], mi["profit_factor"],
                mo.get("trades", 0), mo.get(a.metric, 0) or 0, mo.get("total_r", 0) or 0, mo.get("profit_factor")))
        print()
        print("SENSITIVITY (in-sample %s: mean and best per value)" % a.metric)
        for name in names:
            agg = {}
            for r in rows:
                agg.setdefault(r["params"][name], []).append(r["is"][a.metric])
            summary = ", ".join("%s: mean %.2f (n=%d)" % (k, sum(v) / len(v), len(v)) for k, v in sorted(agg.items(), key=lambda kv: -(sum(kv[1]) / len(kv[1]))))
            print("  %-12s %s" % (name, summary))
        best = rows[0]
        print()
        print("BEST (in-sample): %s  ->  IS %s %+.2f | OOS trades %d %s %+.2f" % (
            best["params"], a.metric, val(best["is"], a.metric), best["oos"].get("trades", 0),
            a.metric, best["oos"].get(a.metric, 0) or 0))
        print("If the out-of-sample number collapses, the parameters are overfitted — prefer a simpler set.")
        print("Not financial advice. Past results do not guarantee future returns.")

    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(rows[0]["spec"], fh, indent=1, ensure_ascii=False)
        print("best strategy written to", a.out)


if __name__ == "__main__":
    main()
