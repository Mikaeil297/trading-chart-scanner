#!/usr/bin/env python3
"""
Simple trade journal (CSV) for the trading-chart-scanner skill.

Usage
  python3 journal.py add   --file trades.csv --symbol BTCUSDT --side LONG --timeframe 1h \
                           --entry 63500 --stop 62900 --tp1 64800 --tp2 66000 --size 0.05 \
                           --result 1.5 --note "pullback at demand, closed at TP1"
  python3 journal.py stats --file trades.csv
  python3 journal.py list  --file trades.csv [--last 10]

Columns: date,symbol,side,timeframe,entry,stop,tp1,tp2,size,rr_planned,result_r,note
  rr_planned = |tp1-entry| / |entry-stop|        (computed automatically)
  result_r   = the result in R multiples: +2 = 2R won, -1 = full stop, 0 = breakeven
"""

import argparse
import csv
import os
import statistics
from datetime import datetime

COLS = ["date", "symbol", "side", "timeframe", "strategy", "entry", "stop", "tp1", "tp2",
        "size", "rr_planned", "result_r", "note"]


def num(s, default=0.0):
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


def read_rows(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def cmd_add(a):
    new_file = not os.path.exists(a.file) or os.path.getsize(a.file) == 0
    rr = ""
    if a.stop is not None and a.tp1 is not None and a.entry is not None and abs(a.entry - a.stop) > 0:
        rr = round(abs(a.tp1 - a.entry) / abs(a.entry - a.stop), 2)
    row = {
        "date": a.date or datetime.now().strftime("%Y-%m-%d %H:%M"),
        "symbol": a.symbol, "side": a.side.upper(), "timeframe": a.timeframe, "strategy": a.strategy or "",
        "entry": a.entry, "stop": a.stop, "tp1": a.tp1, "tp2": a.tp2 or "",
        "size": a.size or "", "rr_planned": rr, "result_r": a.result if a.result is not None else "",
        "note": a.note or "",
    }
    with open(a.file, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        if new_file:
            w.writeheader()
        w.writerow(row)
    print("added:", row["date"], row["symbol"], row["side"], "result_r=%s" % (row["result_r"] or "open"))


def cmd_list(a):
    rows = read_rows(a.file)
    rows = rows[-a.last:] if a.last else rows
    print("%-17s %-10s %-6s %-6s %-18s %-8s %-8s %s" % ("DATE", "SYMBOL", "SIDE", "TF", "STRATEGY", "RR_PLAN", "RESULT_R", "NOTE"))
    for r in rows:
        print("%-17s %-10s %-6s %-6s %-18s %-8s %-8s %s" % (
            r.get("date", "")[:16], r.get("symbol", ""), r.get("side", ""), r.get("timeframe", ""),
            (r.get("strategy") or "-")[:18],
            r.get("rr_planned", "") or "-", r.get("result_r", "") or "open", (r.get("note") or "")[:40]))


def cmd_stats(a):
    rows = [r for r in read_rows(a.file) if str(r.get("result_r", "")).strip() != ""]
    if not rows:
        print("No closed trades with result_r yet."); return
    rs = [num(r["result_r"]) for r in rows]
    wins = [x for x in rs if x > 0]
    losses = [x for x in rs if x < 0]
    be = [x for x in rs if x == 0]
    n = len(rs)
    avg = statistics.mean(rs)
    gp = sum(wins); gl = abs(sum(losses))
    pf = (gp / gl) if gl else float("inf")
    # equity curve / max drawdown (in R)
    eq, peak, mdd = 0.0, 0.0, 0.0
    for x in rs:
        eq += x; peak = max(peak, eq); mdd = max(mdd, peak - eq)
    print("Trades            : %d  (win %d / loss %d / breakeven %d)" % (n, len(wins), len(losses), len(be)))
    print("Win rate          : %.1f%%" % (100.0 * len(wins) / n))
    print("Average R         : %+.2f  (expectancy per trade)" % avg)
    print("Avg win / avg loss: %+.2fR / %.2fR" % (statistics.mean(wins) if wins else 0, statistics.mean(losses) if losses else 0))
    print("Profit factor     : %s" % ("%.2f" % pf if pf != float("inf") else "inf"))
    print("Total R           : %+.2f" % sum(rs))
    print("Max drawdown (R)  : %.2f" % mdd)
    print("Best / worst trade: %+.2fR / %.2fR" % (max(rs), min(rs)))
    # by strategy tag
    tags = {}
    for r in rows:
        tags.setdefault(r.get("strategy") or "-", []).append(num(r["result_r"]))
    if len(tags) > 1 or "-" not in tags:
        print()
        print("By strategy:")
        for t, vals in sorted(tags.items(), key=lambda kv: -sum(kv[1])):
            w = sum(1 for x in vals if x > 0)
            print("  %-24s trades %2d  win %5.1f%%  avgR %+.2f  totalR %+.2f" % (
                t[:24], len(vals), 100.0 * w / len(vals), statistics.mean(vals), sum(vals)))


def main():
    ap = argparse.ArgumentParser(description="Trade journal: add trades, list them, see stats.")
    ap.add_argument("cmd", choices=["add", "list", "stats"])
    ap.add_argument("--file", default="trades.csv")
    ap.add_argument("--symbol"); ap.add_argument("--side", default="LONG")
    ap.add_argument("--timeframe", default="1h")
    ap.add_argument("--strategy", help="setup / strategy tag (e.g. ema_cross_trend, my_pullback_v1)")
    ap.add_argument("--entry", type=float); ap.add_argument("--stop", type=float)
    ap.add_argument("--tp1", type=float); ap.add_argument("--tp2", type=float)
    ap.add_argument("--size", type=float); ap.add_argument("--result", type=float)
    ap.add_argument("--note"); ap.add_argument("--date")
    ap.add_argument("--last", type=int, default=10)
    a = ap.parse_args()
    if a.cmd == "add":
        cmd_add(a)
    elif a.cmd == "list":
        cmd_list(a)
    else:
        cmd_stats(a)


if __name__ == "__main__":
    main()
