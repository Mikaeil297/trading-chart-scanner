#!/usr/bin/env python3
"""
MetaTrader 5 data bridge: pull candles for any symbol on your MT5 terminal and
save them in the CSV format that scan.py / strategies.py / backtest.py read.

Requires: Windows (or Wine) with a running MT5 terminal + `pip install MetaTrader5`.
Connection: pass --login/--password/--server or set MT5_LOGIN / MT5_PASSWORD /
MT5_SERVER / MT5_PATH (the terminal must be logged in at least once).

Usage
  python3 mt5_bridge.py info
  python3 mt5_bridge.py symbols --filter EUR
  python3 mt5_bridge.py rates EURUSD H1 500 --out data/EURUSD.csv
  python3 mt5_bridge.py rates BTCUSD M15 1000 --out data/BTCUSD_15m.csv
  python3 mt5_bridge.py account
  python3 mt5_bridge.py tick XAUUSD

Timeframes: M1 M5 M15 M30 H1 H4 D1 W1 MN1
"""

import argparse
import csv
import json
import os
import sys

TF_MAP = {
    "M1": "TIMEFRAME_M1", "M5": "TIMEFRAME_M5", "M15": "TIMEFRAME_M15", "M30": "TIMEFRAME_M30",
    "H1": "TIMEFRAME_H1", "H4": "TIMEFRAME_H4", "D1": "TIMEFRAME_D1", "W1": "TIMEFRAME_W1", "MN1": "TIMEFRAME_MN1",
}


def get_mt5():
    try:
        import MetaTrader5 as mt5
    except Exception as e:  # noqa: BLE001
        raise SystemExit("MetaTrader5 package is not installed (pip install MetaTrader5 on Windows/Wine). %s" % e)
    return mt5


def connect(mt5, a):
    kw = {}
    if a.login:
        kw["login"] = int(a.login)
    if a.password:
        kw["password"] = a.password
    if a.server:
        kw["server"] = a.server
    if a.path:
        kw["path"] = a.path
    ok = mt5.initialize(**kw) if kw else mt5.initialize()
    if not ok:
        raise SystemExit("mt5.initialize failed: %s" % (mt5.last_error(),))


def main():
    ap = argparse.ArgumentParser(description="MT5 data bridge")
    ap.add_argument("--login"); ap.add_argument("--password"); ap.add_argument("--server"); ap.add_argument("--path")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info")
    s = sub.add_parser("symbols"); s.add_argument("--filter", default=""); s.add_argument("--limit", type=int, default=200)
    r = sub.add_parser("rates"); r.add_argument("symbol"); r.add_argument("timeframe", choices=list(TF_MAP))
    r.add_argument("count", type=int, nargs="?", default=500); r.add_argument("--out", required=True)
    sub.add_parser("account")
    t = sub.add_parser("tick"); t.add_argument("symbol")
    a = ap.parse_args()

    mt5 = get_mt5()
    connect(mt5, a)

    if a.cmd == "info":
        ti = mt5.terminal_info()
        ai = mt5.account_info()
        print(json.dumps({"terminal": ti._asdict() if ti else None, "account": ai._asdict() if ai else None},
                         indent=1, default=str))
    elif a.cmd == "account":
        ai = mt5.account_info()
        print(json.dumps(ai._asdict() if ai else None, indent=1, default=str))
    elif a.cmd == "symbols":
        syms = mt5.symbols_get() or []
        names = [s.name for s in syms if a.filter.lower() in s.name.lower()][:a.limit]
        print("\n".join(names))
    elif a.cmd == "tick":
        t = mt5.symbol_info_tick(a.symbol)
        print(json.dumps(t._asdict() if t else None, indent=1, default=str))
    elif a.cmd == "rates":
        tf = getattr(mt5, TF_MAP[a.timeframe])
        rates = mt5.copy_rates_from_pos(a.symbol, tf, 0, a.count)
        if rates is None or len(rates) == 0:
            raise SystemExit("no rates for %s %s: %s" % (a.symbol, a.timeframe, mt5.last_error()))
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["time", "open", "high", "low", "close", "volume"])
            for row in rates:
                w.writerow([int(row["time"]), row["open"], row["high"], row["low"], row["close"], row["tick_volume"]])
        print("saved %d candles -> %s" % (len(rates), a.out))
    mt5.shutdown()


if __name__ == "__main__":
    main()
