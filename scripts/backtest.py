#!/usr/bin/env python3
"""
Tiny bar-by-bar backtester for the trading-chart-scanner skill.

Tests a built-in strategy OR one of the user's own strategies (JSON rules) on an
OHLCV file and prints win rate, expectancy (avg R), profit factor and max drawdown.

Usage
  python3 backtest.py data.csv --strategy ema_cross_trend --rr 1.5
  python3 backtest.py data.csv --user my_strategy.json
  python3 backtest.py data.csv --strategy donchian_breakout --json

Rules of the simulation (deliberately simple and conservative)
  - Signal is evaluated on the close of bar i (no look-ahead).
  - Entry at the close of bar i.
  - Stop  = ATR * mult below/above entry  (from the strategy; default 1.5 ATR)
  - Target = RR * risk (first target in the strategy's "targets" list, default 1.5R)
  - If a bar touches both the stop and the target -> counted as a loss.
  - Fees + slippage are subtracted from each trade in R.
  - One position at a time, no pyramiding.
This is a quick sanity check of an idea, not a production-grade backtester.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan  # noqa: E402
import strategies as st  # noqa: E402

TRADE_COLS = ["#", "side", "entry_bar", "exit_bar", "entry", "stop", "target", "exit", "result", "reason"]


def stop_distance(spec, S, i, entry, direction):
    sp = (spec or {}).get("stop") or {"mode": "atr", "mult": 1.5}
    mode = sp.get("mode", "atr")
    a = S["atr"][i] or (entry * 0.01)
    if mode == "atr":
        return a * float(sp.get("mult", 1.5))
    if mode == "percent":
        return entry * float(sp.get("value", 1.0)) / 100.0
    if mode == "swing":
        look = int(sp.get("look", 20))
        if direction == 1:
            return max(entry - min(S["l"][max(0, i - look):i + 1]), a * 0.25)
        return max(max(S["h"][max(0, i - look):i + 1]) - entry, a * 0.25)
    return a * 1.5


def target_r(spec, default_rr):
    tg = (spec or {}).get("targets")
    if tg:
        try:
            return float(tg[0].get("r", default_rr))
        except Exception:  # noqa: BLE001
            return default_rr
    return default_rr


def run_backtest(S, sig_fn, spec, rr=1.5, max_bars=60, fee_bps=4.0, warmup=60):
    o, h, l, c = S["o"], S["h"], S["l"], S["c"]
    n = len(c)
    trades = []
    i = max(warmup, 1)
    while i < n - 1:
        r = sig_fn(S, i)
        d = r["dir"]
        if not d:
            i += 1
            continue
        entry = c[i]
        dist = stop_distance(spec, S, i, entry, d)
        stop = entry - d * dist
        tg = target_r(spec, rr)
        target = entry + d * dist * tg
        cost_r = (2 * fee_bps / 10000.0) * entry / dist
        exit_i, exit_p, result, why = None, None, None, None
        for j in range(i + 1, min(n, i + 1 + max_bars)):
            if d == 1:
                if l[j] <= stop:
                    exit_i, exit_p, result, why = j, stop, -1.0 - cost_r, "stop"
                    break
                if h[j] >= target:
                    exit_i, exit_p, result, why = j, target, tg - cost_r, "target"
                    break
            else:
                if h[j] >= stop:
                    exit_i, exit_p, result, why = j, stop, -1.0 - cost_r, "stop"
                    break
                if l[j] <= target:
                    exit_i, exit_p, result, why = j, target, tg - cost_r, "target"
                    break
        if exit_i is None:
            j = min(n - 1, i + max_bars)
            exit_i, exit_p = j, c[j]
            move = (exit_p - entry) * d
            result = move / dist - cost_r
            why = "time"
        trades.append({"side": "LONG" if d == 1 else "SHORT", "entry_bar": i, "exit_bar": exit_i,
                       "entry": round(entry, 6), "stop": round(stop, 6), "target": round(target, 6),
                       "exit": round(exit_p, 6), "result": round(result, 3), "reason": why})
        i = exit_i + 1
    return trades


def stats(trades):
    if not trades:
        return {"trades": 0}
    rs = [t["result"] for t in trades]
    wins = [x for x in rs if x > 0]
    losses = [x for x in rs if x <= 0]
    gp, gl = sum(wins), abs(sum(x for x in losses))
    eq, peak, mdd = 0.0, 0.0, 0.0
    for x in rs:
        eq += x; peak = max(peak, eq); mdd = max(mdd, peak - eq)
    return {
        "trades": len(rs),
        "win_rate": round(100.0 * len(wins) / len(rs), 1),
        "avg_r": round(sum(rs) / len(rs), 3),
        "total_r": round(sum(rs), 2),
        "profit_factor": round(gp / gl, 2) if gl else None,
        "max_dd_r": round(mdd, 2),
        "best": round(max(rs), 2), "worst": round(min(rs), 2),
        "avg_bars": round(sum(t["exit_bar"] - t["entry_bar"] for t in trades) / len(trades), 1),
    }


def main():
    ap = argparse.ArgumentParser(description="Backtest a built-in or user strategy on OHLCV data.")
    ap.add_argument("file")
    ap.add_argument("--strategy", help="built-in strategy name (see strategies.py --list)")
    ap.add_argument("--user", help="user strategy JSON file")
    ap.add_argument("--rr", type=float, default=2.0, help="target R multiple for built-ins (default 1.5)")
    ap.add_argument("--max-bars", type=int, default=60)
    ap.add_argument("--fee-bps", type=float, default=4.0, help="fee+slip per side in bps (default 4)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    if not a.strategy and not a.user:
        ap.error("give --strategy <name> or --user <file>")
    t, o, h, l, c, v = scan.load_any(a.file)
    if len(c) < 80:
        raise SystemExit("need at least 80 candles")
    S = st.build_series(o, h, l, c, v)

    spec, name = None, None
    if a.user:
        spec = st.load_user_specs(a.user)[0]
        sig_fn = lambda SS, i: st.eval_user_spec(spec, SS, i)  # noqa: E731
        name = spec.get("name")
    else:
        if a.strategy not in st.BUILTINS:
            raise SystemExit("unknown strategy %r. Run: strategies.py --list" % a.strategy)
        fn = st.BUILTINS[a.strategy][1]
        sig_fn = lambda SS, i: fn(SS, i)  # noqa: E731
        name = a.strategy

    trades = run_backtest(S, sig_fn, spec, rr=a.rr, max_bars=a.max_bars, fee_bps=a.fee_bps)
    stt = stats(trades)

    if a.json:
        print(json.dumps({"strategy": name, "symbol": os.path.basename(a.file), "stats": stt, "trades": trades},
                         indent=1, ensure_ascii=False))
        return

    print("BACKTEST  %s   file=%s   candles=%d   fee=%.1fbps/side" % (name, os.path.basename(a.file), len(c), a.fee_bps))
    if not stt.get("trades"):
        print("No trades generated on this data."); return
    print("  trades %d | win rate %.1f%% | avg R %+.3f | total R %+.2f | PF %s | max DD %.2fR | avg bars %.1f" % (
        stt["trades"], stt["win_rate"], stt["avg_r"], stt["total_r"], stt["profit_factor"], stt["max_dd_r"], stt["avg_bars"]))
    print("  best %+.2fR | worst %.2fR" % (stt["best"], stt["worst"]))
    print()
    print("%-4s %-6s %-10s %-8s %-10s %-10s %-10s %-8s %s" % ("#", "SIDE", "ENTRY_BAR", "EXIT_BAR", "ENTRY", "STOP", "EXIT", "RESULT", "WHY"))
    for k, tr in enumerate(trades[:15], 1):
        print("%-4d %-6s %-10d %-8d %-10.4g %-10.4g %-10.4g %+-8.2f %s" % (
            k, tr["side"], tr["entry_bar"], tr["exit_bar"], tr["entry"], tr["stop"], tr["exit"], tr["result"], tr["reason"]))
    if len(trades) > 15:
        print("  ... %d more trades" % (len(trades) - 15))
    print("\nSimple simulation: entry at signal close, stop first when both hit, fees included. Not financial advice.")


if __name__ == "__main__":
    main()
