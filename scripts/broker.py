#!/usr/bin/env python3
"""
Broker layer for the trading-chart-scanner skill: a paper-trading simulator
and a MetaTrader 5 bridge behind one small interface.

Paper broker state is a JSON file (default: ./paper_state.json).
MT5 needs the `MetaTrader5` Python package (Windows / Wine + a running terminal)
and optionally env vars MT5_LOGIN, MT5_PASSWORD, MT5_SERVER, MT5_PATH.

CLI
  python3 broker.py --broker paper account
  python3 broker.py --broker paper order BTCUSDT buy 0.05 --sl 62000 --tp 66000 --comment "ema cross"
  python3 broker.py --broker paper positions --prices "BTCUSDT=63500"
  python3 broker.py --broker paper close 1 --price 64000
  python3 broker.py --broker paper modify 1 --sl 62500 --tp 67000
  python3 broker.py --broker paper history

  python3 broker.py --broker mt5 account
  python3 broker.py --broker mt5 order XAUUSD buy 0.10 --sl 2310.5 --tp 2350.0
  python3 broker.py --broker mt5 positions
  python3 broker.py --broker mt5 close 123456789
  python3 broker.py --broker mt5 modify 123456789 --sl 2320 --tp 2360
  python3 broker.py --broker mt5 history --days 30
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

DEFAULT_STATE = os.environ.get("PAPER_STATE", os.path.join(os.getcwd(), "paper_state.json"))


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- #
#  Paper broker
# --------------------------------------------------------------------------- #

class PaperBroker:
    def __init__(self, state_file=DEFAULT_STATE, balance=10000.0):
        self.file = state_file
        if os.path.exists(self.file):
            with open(self.file, encoding="utf-8") as fh:
                self.state = json.load(fh)
        else:
            self.state = {"balance": float(balance), "currency": "USD", "positions": [], "history": [], "next_ticket": 1}
            self._save()

    def _save(self):
        with open(self.file, "w", encoding="utf-8") as fh:
            json.dump(self.state, fh, indent=1)

    # --- interface -------------------------------------------------------
    def connect(self):
        return True

    def account(self):
        return {"broker": "paper", "balance": self.state["balance"], "currency": self.state.get("currency", "USD"),
                "positions": len(self.state["positions"]), "state_file": self.file}

    def positions(self):
        return list(self.state["positions"])

    def order(self, symbol, side, volume, sl=None, tp=None, comment="", strategy=""):
        side = side.lower()
        if side not in ("buy", "sell"):
            raise ValueError("side must be buy or sell")
        tick = self.state.setdefault("_prices", {}).get(symbol)
        if tick is None:
            raise RuntimeError("no price for %s — call update_prices first (or pass --price)" % symbol)
        pos = {"ticket": self.state["next_ticket"], "symbol": symbol, "side": side, "volume": float(volume),
               "entry": float(tick), "sl": float(sl) if sl is not None else None, "tp": float(tp) if tp is not None else None,
               "opened": now_iso(), "comment": comment, "strategy": strategy}
        self.state["next_ticket"] += 1
        self.state["positions"].append(pos)
        self._save()
        return pos

    def modify(self, ticket, sl=None, tp=None):
        for p in self.state["positions"]:
            if int(p["ticket"]) == int(ticket):
                if sl is not None:
                    p["sl"] = float(sl)
                if tp is not None:
                    p["tp"] = float(tp)
                self._save()
                return p
        raise KeyError("ticket %s not found" % ticket)

    def close(self, ticket, price=None):
        for p in list(self.state["positions"]):
            if int(p["ticket"]) == int(ticket):
                px = float(price) if price is not None else self.state.setdefault("_prices", {}).get(p["symbol"])
                if px is None:
                    raise RuntimeError("no price for %s to close ticket %s" % (p["symbol"], ticket))
                d = 1 if p["side"] == "buy" else -1
                pnl = (px - p["entry"]) * p["volume"] * d
                rec = dict(p)
                rec.update({"exit": float(px), "pnl": round(pnl, 4), "closed": now_iso(),
                            "result_r": round(pnl / self._risk_of(p), 3) if self._risk_of(p) else None})
                self.state["positions"].remove(p)
                self.state["history"].append(rec)
                self.state["balance"] = round(self.state["balance"] + pnl, 4)
                self._save()
                return rec
        raise KeyError("ticket %s not found" % ticket)

    @staticmethod
    def _risk_of(p):
        if p.get("sl") is None:
            return None
        return abs(p["entry"] - p["sl"]) * p["volume"]

    def update_prices(self, prices):
        self.state.setdefault("_prices", {}).update({k: float(v) for k, v in prices.items()})
        self._save()

    def equity(self):
        eq = self.state["balance"]
        for p in self.state["positions"]:
            px = self.state.setdefault("_prices", {}).get(p["symbol"])
            if px is not None:
                d = 1 if p["side"] == "buy" else -1
                eq += (px - p["entry"]) * p["volume"] * d
        return round(eq, 4)

    def history(self, days=None):
        return list(self.state.get("history", []))


# --------------------------------------------------------------------------- #
#  MetaTrader 5 broker
# --------------------------------------------------------------------------- #

class MT5Broker:
    """Thin wrapper around the official MetaTrader5 Python package."""

    def __init__(self, magic=260101, deviation=20):
        try:
            import MetaTrader5 as mt5  # noqa: F401
        except Exception as e:  # noqa: BLE001
            raise RuntimeError("MetaTrader5 package missing. pip install MetaTrader5 (Windows/Wine). %s" % e)
        import MetaTrader5 as mt5
        self.mt5 = mt5
        self.magic = magic
        self.deviation = deviation
        self.connected = False

    def connect(self):
        mt5 = self.mt5
        login = os.environ.get("MT5_LOGIN")
        password = os.environ.get("MT5_PASSWORD")
        server = os.environ.get("MT5_SERVER")
        path = os.environ.get("MT5_PATH")
        kw = {}
        if login:
            kw["login"] = int(login)
        if password:
            kw["password"] = password
        if server:
            kw["server"] = server
        if path:
            kw["path"] = path
        ok = mt5.initialize(**kw) if kw else mt5.initialize()
        if not ok:
            raise RuntimeError("mt5.initialize failed: %s" % mt5.last_error())
        self.connected = True
        return True

    def _ensure(self):
        if not self.connected:
            self.connect()

    def account(self):
        self._ensure()
        info = self.mt5.account_info()
        if info is None:
            raise RuntimeError("account_info None: %s" % self.mt5.last_error())
        return info._asdict()

    def positions(self):
        self._ensure()
        pos = self.mt5.positions_get()
        return [p._asdict() for p in (pos or [])]

    def _filling(self, symbol):
        si = self.mt5.symbol_info(symbol)
        if si is None:
            raise RuntimeError("unknown symbol %s" % symbol)
        self.mt5.symbol_select(symbol, True)
        for name in ("ORDER_FILLING_IOC", "ORDER_FILLING_FOK", "ORDER_FILLING_RETURN"):
            mode = getattr(self.mt5, name, None)
            if mode is not None and (si.filling_mode & 1 if name == "ORDER_FILLING_FOK" else True):
                return si, mode
        return si, self.mt5.ORDER_FILLING_RETURN

    def order(self, symbol, side, volume, sl=None, tp=None, comment="", strategy=""):
        self._ensure()
        mt5 = self.mt5
        si = mt5.symbol_info(symbol)
        if si is None:
            raise RuntimeError("symbol %s not found in Market Watch" % symbol)
        mt5.symbol_select(symbol, True)
        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            raise RuntimeError("no tick for %s" % symbol)
        is_buy = side.lower() == "buy"
        price = tick.ask if is_buy else tick.bid
        req = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": float(volume),
            "type": mt5.ORDER_TYPE_BUY if is_buy else mt5.ORDER_TYPE_SELL,
            "price": price,
            "sl": float(sl) if sl else 0.0,
            "tp": float(tp) if tp else 0.0,
            "deviation": self.deviation,
            "magic": self.magic,
            "comment": (comment or strategy)[:31],
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        r = mt5.order_send(req)
        if r is None:
            raise RuntimeError("order_send returned None: %s" % mt5.last_error())
        if r.retcode != mt5.TRADE_RETCODE_DONE:
            raise RuntimeError("order failed retcode=%s (%s)" % (r.retcode, r.comment))
        return r._asdict()

    def modify(self, ticket, sl=None, tp=None):
        self._ensure()
        mt5 = self.mt5
        pos = mt5.positions_get(ticket=int(ticket))
        if not pos:
            raise KeyError("ticket %s not found" % ticket)
        p = pos[0]
        req = {"action": mt5.TRADE_ACTION_SLTP, "symbol": p.symbol, "position": int(ticket),
               "sl": float(sl) if sl is not None else p.sl, "tp": float(tp) if tp is not None else p.tp}
        r = mt5.order_send(req)
        if r is None or r.retcode != mt5.TRADE_RETCODE_DONE:
            raise RuntimeError("modify failed: %s" % (r.comment if r else mt5.last_error()))
        return r._asdict()

    def close(self, ticket, price=None):
        self._ensure()
        mt5 = self.mt5
        pos = mt5.positions_get(ticket=int(ticket))
        if not pos:
            raise KeyError("ticket %s not found" % ticket)
        p = pos[0]
        is_buy = p.type == mt5.POSITION_TYPE_BUY
        tick = mt5.symbol_info_tick(p.symbol)
        close_price = tick.bid if is_buy else tick.ask
        req = {"action": mt5.TRADE_ACTION_DEAL, "symbol": p.symbol, "volume": p.volume,
               "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY,
               "position": int(ticket), "price": close_price, "deviation": self.deviation,
               "magic": self.magic, "comment": "close", "type_time": mt5.ORDER_TIME_GTC,
               "type_filling": mt5.ORDER_FILLING_IOC}
        r = mt5.order_send(req)
        if r is None or r.retcode != mt5.TRADE_RETCODE_DONE:
            raise RuntimeError("close failed: %s" % (r.comment if r else mt5.last_error()))
        return r._asdict()

    def rates(self, symbol, timeframe="H1", count=500):
        """Return list of dict candles from the MT5 terminal."""
        self._ensure()
        mt5 = self.mt5
        tf = getattr(mt5, "TIMEFRAME_" + timeframe.upper(), None) or mt5.TIMEFRAME_H1
        r = mt5.copy_rates_from_pos(symbol, tf, 0, int(count))
        if r is None:
            return []
        return [{"time": int(x["time"]), "open": float(x["open"]), "high": float(x["high"]),
                 "low": float(x["low"]), "close": float(x["close"]), "volume": float(x["tick_volume"])} for x in r]

    def lots_for_risk(self, symbol, risk_amount, stop_distance):
        """Convert a money risk + stop distance (price units) into MT5 lots."""
        self._ensure()
        mt5 = self.mt5
        si = mt5.symbol_info(symbol)
        if si is None:
            raise RuntimeError("symbol %s not found" % symbol)
        tick_value = getattr(si, "trade_tick_value", 0) or 0
        tick_size = getattr(si, "trade_tick_size", 0) or 0
        if tick_value <= 0 or tick_size <= 0:
            raise RuntimeError("cannot compute lot size for %s (tick_value/tick_size missing)" % symbol)
        value_per_unit = tick_value / tick_size          # money per 1.0 price move per 1 lot
        lots = risk_amount / (stop_distance * value_per_unit)
        step = getattr(si, "volume_step", 0.01) or 0.01
        lots = max(getattr(si, "volume_min", 0.01) or 0.01, round(lots / step) * step)
        lots = min(lots, getattr(si, "volume_max", lots) or lots)
        return round(lots, 3)

    def history(self, days=30):
        self._ensure()
        mt5 = self.mt5
        from datetime import timedelta
        to = datetime.now()
        frm = to - timedelta(days=days)
        deals = mt5.history_deals_get(frm, to) or []
        return [d._asdict() for d in deals]


def make_broker(kind, **kw):
    if kind == "paper":
        return PaperBroker(**kw)
    if kind == "mt5":
        return MT5Broker(**kw)
    raise ValueError("unknown broker %r" % kind)


# --------------------------------------------------------------------------- #
#  CLI
# --------------------------------------------------------------------------- #

def main():
    ap = argparse.ArgumentParser(description="Paper / MetaTrader 5 broker CLI")
    ap.add_argument("--broker", choices=["paper", "mt5"], default="paper")
    ap.add_argument("--state", default=DEFAULT_STATE, help="paper state file")
    ap.add_argument("--balance", type=float, default=10000.0, help="starting balance for a new paper state")
    ap.add_argument("--prices", help='symbol=price pairs, e.g. "BTCUSDT=63500,ETHUSDT=3200"')
    ap.add_argument("--price", type=float)
    ap.add_argument("--days", type=int, default=30)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("account"); sub.add_parser("history")
    _p = sub.add_parser("positions"); _p.add_argument("--prices", dest="prices_sub")
    o = sub.add_parser("order"); o.add_argument("symbol"); o.add_argument("side", choices=["buy", "sell", "BUY", "SELL"])
    o.add_argument("volume", type=float); o.add_argument("--sl", type=float); o.add_argument("--tp", type=float)
    o.add_argument("--comment", default=""); o.add_argument("--strategy", default=""); o.add_argument("--prices", dest="prices_sub")
    c = sub.add_parser("close"); c.add_argument("ticket"); c.add_argument("--price", dest="price_sub", type=float)
    m = sub.add_parser("modify"); m.add_argument("ticket"); m.add_argument("--sl", type=float); m.add_argument("--tp", type=float)
    sub.add_parser("reset")

    a = ap.parse_args()

    if a.broker == "paper":
        b = PaperBroker(a.state, a.balance)
        pv = a.prices or getattr(a, "prices_sub", None)
        if pv:
            b.update_prices(dict(kv.split("=") for kv in pv.split(",")))
        if a.cmd == "reset":
            if os.path.exists(a.state):
                os.remove(a.state)
            print("paper state removed:", a.state); return
    else:
        b = MT5Broker()

    if a.cmd == "account":
        print(json.dumps(b.account(), indent=1, default=str))
    elif a.cmd == "positions":
        print(json.dumps(b.positions(), indent=1, default=str))
    elif a.cmd == "order":
        print(json.dumps(b.order(a.symbol, a.side.lower(), a.volume, a.sl, a.tp, a.comment, a.strategy), indent=1, default=str))
    elif a.cmd == "close":
        px = a.price if a.price is not None else getattr(a, "price_sub", None)
        print(json.dumps(b.close(a.ticket, px), indent=1, default=str))
    elif a.cmd == "modify":
        print(json.dumps(b.modify(a.ticket, a.sl, a.tp), indent=1, default=str))
    elif a.cmd == "history":
        print(json.dumps(b.history(a.days), indent=1, default=str))


if __name__ == "__main__":
    main()
