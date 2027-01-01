#!/usr/bin/env python3
"""
TradingView data downloader (optional). Uses the community package `tvdatafeed`
(pip install tvdatafeed) to export candles in the CSV format the scanner reads.

Usage
  python3 tv_data.py --symbol AAPL --exchange NASDAQ --interval 1h --bars 500 --out data/AAPL.csv
  python3 tv_data.py --symbol BTCUSD --exchange BITSTAMP --interval 15m --bars 1000 --out data/BTCUSD_15m.csv

Intervals: 1 3 5 15 30 45 1h 2h 3h 4h 1D 1W 1M

Note: this uses TradingView's public chart data via an unofficial library.
It is fine for analysis; for trading automation use TradingView alerts → tv_webhook.py
(TradingView has no official personal trading API).
"""

import argparse
import csv
import os
import sys


def main():
    ap = argparse.ArgumentParser(description="Download OHLCV from TradingView into a CSV for scan.py")
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--exchange", required=True, help="e.g. NASDAQ, NYSE, BINANCE, BITSTAMP, OANDA, FX_IDC")
    ap.add_argument("--interval", default="1h")
    ap.add_argument("--bars", type=int, default=500)
    ap.add_argument("--out", required=True)
    ap.add_argument("--username", default=os.environ.get("TV_USERNAME"))
    ap.add_argument("--password", default=os.environ.get("TV_PASSWORD"))
    a = ap.parse_args()

    try:
        from tvDatafeed import TvDatafeed, Interval
    except Exception as e:  # noqa: BLE001
        raise SystemExit(
            "tvdatafeed is not installed. Run: pip install --upgrade tvdatafeed\n"
            "Alternative: export the chart candles from TradingView (CSV) or use mt5_bridge.py.\n(%s)" % e)

    intervals = {"1": Interval.in_1_minute, "3": Interval.in_3_minute, "5": Interval.in_5_minute,
                 "15": Interval.in_15_minute, "30": Interval.in_30_minute, "45": Interval.in_45_minute,
                 "1h": Interval.in_1_hour, "2h": Interval.in_2_hour, "3h": Interval.in_3_hour,
                 "4h": Interval.in_4_hour, "1D": Interval.in_daily, "1W": Interval.in_weekly, "1M": Interval.in_monthly}
    if a.interval not in intervals:
        raise SystemExit("interval must be one of: %s" % " ".join(intervals))

    tv = TvDatafeed(a.username, a.password) if a.username else TvDatafeed()
    df = tv.get_hist(symbol=a.symbol, exchange=a.exchange, interval=intervals[a.interval],
                     n_bars=a.bars, extended_session=False)
    if df is None or len(df) == 0:
        raise SystemExit("no data returned (check symbol/exchange, or TradingView rate limit)")
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["time", "open", "high", "low", "close", "volume"])
        for idx, row in df.iterrows():
            w.writerow([str(idx), row["open"], row["high"], row["low"], row["close"], row.get("volume", 0)])
    print("saved %d candles -> %s" % (len(df), a.out))


if __name__ == "__main__":
    main()
