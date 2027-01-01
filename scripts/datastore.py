#!/usr/bin/env python3
"""
Tiny SQLite candle store (standard library only) — cache the CSVs you scan so the
same data can be reused by the scanner, the bot and the backtester.

Tables: candles(symbol, tf, time, open, high, low, close, volume, PRIMARY KEY(symbol, tf, time))

Usage
  python3 datastore.py init   --db market.db
  python3 datastore.py ingest data/BTCUSDT.csv --symbol BTCUSDT --tf 1h --db market.db
  python3 datastore.py export --symbol BTCUSDT --tf 1h --out data/BTCUSDT.csv --db market.db
  python3 datastore.py list   --db market.db
  python3 datastore.py delete --symbol BTCUSDT --tf 1h --db market.db
"""

import argparse
import csv
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan  # noqa: E402

SCHEMA = """CREATE TABLE IF NOT EXISTS candles(
 symbol TEXT NOT NULL, tf TEXT NOT NULL, time TEXT NOT NULL,
 open REAL, high REAL, low REAL, close REAL, volume REAL,
 PRIMARY KEY(symbol, tf, time))"""


def conn(db):
    c = sqlite3.connect(db)
    c.execute(SCHEMA)
    return c


def cmd_init(a):
    conn(a.db).close()
    print("datastore ready:", a.db)


def cmd_ingest(a):
    t, o, h, l, c, v = scan.load_any(a.file)
    cdb = conn(a.db)
    rows = [(a.symbol, a.tf, str(t[i]), o[i], h[i], l[i], c[i], v[i]) for i in range(len(c))]
    cdb.executemany("INSERT OR REPLACE INTO candles VALUES(?,?,?,?,?,?,?,?)", rows)
    cdb.commit()
    n = cdb.execute("SELECT COUNT(*) FROM candles WHERE symbol=? AND tf=?", (a.symbol, a.tf)).fetchone()[0]
    print("ingested %d candles for %s %s (total in store: %d)" % (len(rows), a.symbol, a.tf, n))
    cdb.close()


def cmd_export(a):
    cdb = conn(a.db)
    rows = cdb.execute("SELECT time, open, high, low, close, volume FROM candles WHERE symbol=? AND tf=? ORDER BY time",
                       (a.symbol, a.tf)).fetchall()
    if not rows:
        raise SystemExit("no candles for %s %s" % (a.symbol, a.tf))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(["time", "open", "high", "low", "close", "volume"]); w.writerows(rows)
    print("exported %d candles -> %s" % (len(rows), a.out))
    cdb.close()


def cmd_list(a):
    cdb = conn(a.db)
    for sym, tf, n, t0, t1 in cdb.execute(
            "SELECT symbol, tf, COUNT(*), MIN(time), MAX(time) FROM candles GROUP BY symbol, tf ORDER BY symbol, tf"):
        print("%-12s %-5s %6d candles  %s .. %s" % (sym, tf, n, t0, t1))
    cdb.close()


def cmd_delete(a):
    cdb = conn(a.db)
    cdb.execute("DELETE FROM candles WHERE symbol=? AND tf=?", (a.symbol, a.tf)); cdb.commit()
    print("deleted", a.symbol, a.tf)
    cdb.close()


def main():
    ap = argparse.ArgumentParser(description="SQLite candle store")
    ap.add_argument("--db", default="market.db")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    i = sub.add_parser("ingest"); i.add_argument("file"); i.add_argument("--symbol", required=True); i.add_argument("--tf", default="1h")
    e = sub.add_parser("export"); e.add_argument("--symbol", required=True); e.add_argument("--tf", default="1h"); e.add_argument("--out", required=True)
    sub.add_parser("list")
    d = sub.add_parser("delete"); d.add_argument("--symbol", required=True); d.add_argument("--tf", default="1h")
    a = ap.parse_args()
    {"init": cmd_init, "ingest": cmd_ingest, "export": cmd_export, "list": cmd_list, "delete": cmd_delete}[a.cmd](a)


if __name__ == "__main__":
    main()
