#!/usr/bin/env python3
"""
Market data: crypto derivatives positioning + sentiment + options (all public APIs,
no keys needed; internet required; failures are reported, never fatal).

Commands
  python3 marketdata.py snapshot --symbol BTCUSDT
  python3 marketdata.py funding --symbol BTCUSDT
  python3 marketdata.py oi --symbol BTCUSDT
  python3 marketdata.py longshort --symbol BTCUSDT
  python3 marketdata.py feargreed
  python3 marketdata.py options --currency BTC
  ... add --json for machine-readable output

Sources
  funding / open interest / long-short ratio : Binance Futures public REST
  Fear & Greed index                         : alternative.me
  Options IV / open interest                 : Deribit public REST
"""

import argparse
import json
import math
import sys
import urllib.request
from datetime import datetime, timezone

HDRS = {"User-Agent": "trading-chart-scanner/4.0"}


def get_json(url, timeout=15):
    req = urllib.request.Request(url, headers=HDRS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def funding(symbol):
    d = get_json("https://fapi.binance.com/fapi/v1/premiumIndex?symbol=%s" % symbol)
    return {
        "symbol": symbol,
        "funding_rate_pct": round(float(d["lastFundingRate"]) * 100, 4),
        "next_funding": datetime.fromtimestamp(d["nextFundingTime"] / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "mark_price": float(d.get("markPrice", 0)),
        "index_price": float(d.get("indexPrice", 0)),
        "basis_pct": round((float(d.get("markPrice", 0)) / float(d.get("indexPrice", 1)) - 1) * 100, 4),
        "read": "extreme positive funding = crowded longs (squeeze risk); extreme negative = crowded shorts" if abs(float(d["lastFundingRate"])) > 0.0005 else "funding normal",
    }


def oi(symbol):
    now = get_json("https://fapi.binance.com/fapi/v1/openInterest?symbol=%s" % symbol)
    hist = get_json("https://fapi.binance.com/futures/data/openInterestHist?symbol=%s&period=1h&limit=24" % symbol)
    cur = float(now["openInterest"])
    first = float(hist[0]["sumOpenInterest"]) if hist else cur
    chg = (cur / first - 1) * 100 if first else 0.0
    return {"symbol": symbol, "open_interest": round(cur, 2), "unit": "contracts",
            "change_24h_pct": round(chg, 2),
            "read": "OI rising with price up = new longs; OI rising with price down = new shorts; OI falling = closing/squeeze"}


def longshort(symbol):
    d = get_json("https://fapi.binance.com/futures/data/globalLongShortAccountRatio?symbol=%s&period=1h&limit=1" % symbol)
    top = get_json("https://fapi.binance.com/futures/data/topLongShortPositionRatio?symbol=%s&period=1h&limit=1" % symbol)
    r = float(d[0]["longShortRatio"]) if d else 0
    tr = float(top[0]["longShortRatio"]) if top else 0
    return {"symbol": symbol, "accounts_long_short_ratio": round(r, 3), "top_traders_position_ratio": round(tr, 3),
            "read": "ratio > 2 = retail heavily long (contrarian warning); top-trader ratio is the smarter-money gauge"}


def feargreed():
    d = get_json("https://api.alternative.me/fng/?limit=7")
    items = d.get("data", [])
    latest = items[0] if items else {}
    return {"value": int(latest.get("value", 0)), "classification": latest.get("value_classification"),
            "history_7d": [int(x.get("value", 0)) for x in items]}


def options(currency="BTC"):
    d = get_json("https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency=%s&kind=option" % currency)
    rows = d.get("result", [])
    if not rows:
        return {"error": "no option data"}
    under = float(rows[0].get("underlying_price") or 0)
    put_oi = sum(float(x.get("open_interest") or 0) for x in rows if x["instrument_name"].endswith("-P"))
    call_oi = sum(float(x.get("open_interest") or 0) for x in rows if x["instrument_name"].endswith("-C"))
    # near ATM IV: options within 5% of the underlying
    atms, puts_near, calls_near = [], [], []
    for x in rows:
        try:
            strike = float(x["instrument_name"].split("-")[2])
        except Exception:  # noqa: BLE001
            continue
        iv = float(x.get("mark_iv") or 0)
        if iv <= 0 or under <= 0:
            continue
        if abs(strike / under - 1) <= 0.05:
            atms.append(iv)
            (puts_near if x["instrument_name"].endswith("-P") else calls_near).append(iv)
    return {"currency": currency, "underlying": under, "atm_iv_pct": round(sum(atms) / len(atms), 1) if atms else None,
            "put_oi": round(put_oi), "call_oi": round(call_oi),
            "put_call_oi_ratio": round(put_oi / call_oi, 2) if call_oi else None,
            "iv_put_near_pct": round(sum(puts_near) / len(puts_near), 1) if puts_near else None,
            "iv_call_near_pct": round(sum(calls_near) / len(calls_near), 1) if calls_near else None,
            "read": "high ATM IV = expensive options / expected move; put IV > call IV = downside fear (skew)"}


def snapshot(symbol):
    out = {"symbol": symbol, "time": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    for name, fn in (("funding", funding), ("open_interest", oi), ("long_short", longshort)):
        try:
            out[name] = fn(symbol)
        except Exception as e:  # noqa: BLE001
            out[name] = {"error": str(e)}
    try:
        out["fear_greed"] = feargreed()
    except Exception as e:  # noqa: BLE001
        out["fear_greed"] = {"error": str(e)}
    base = symbol.replace("USDT", "").replace("USDC", "").replace("BUSD", "").upper()
    if base in ("BTC", "ETH"):
        try:
            out["options"] = options(base)
        except Exception as e:  # noqa: BLE001
            out["options"] = {"error": str(e)}
    return out


def main():
    ap = argparse.ArgumentParser(description="Crypto market data (funding, OI, long/short, Fear&Greed, options)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("snapshot", "funding", "oi", "longshort"):
        sp = sub.add_parser(name); sp.add_argument("--symbol", default="BTCUSDT"); sp.add_argument("--json", action="store_true")
    f = sub.add_parser("feargreed"); f.add_argument("--json", action="store_true")
    o = sub.add_parser("options"); o.add_argument("--currency", default="BTC"); o.add_argument("--json", action="store_true")
    a = ap.parse_args()

    try:
        if a.cmd == "snapshot":
            res = snapshot(a.symbol)
        elif a.cmd == "funding":
            res = funding(a.symbol)
        elif a.cmd == "oi":
            res = oi(a.symbol)
        elif a.cmd == "longshort":
            res = longshort(a.symbol)
        elif a.cmd == "feargreed":
            res = feargreed()
        else:
            res = options(a.currency)
    except Exception as e:  # noqa: BLE001
        raise SystemExit("market data request failed: %s" % e)

    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False)); return
    print(json.dumps(res, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
