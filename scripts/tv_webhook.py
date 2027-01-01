#!/usr/bin/env python3
"""
TradingView alert receiver (webhook) → paper broker or MetaTrader 5.

TradingView has no official API for personal accounts, so the standard way to
automate is: Pine alert → webhook URL → this little server → broker order.

Run
  python3 tv_webhook.py --port 8765 --secret CHANGE_ME --broker paper
  python3 tv_webhook.py --port 8765 --secret CHANGE_ME --broker mt5
  python3 tv_webhook.py --port 8765 --secret CHANGE_ME --telegram-token <tok> --telegram-chat <id>

TradingView alert message (JSON):
  {"secret":"CHANGE_ME","action":"buy","symbol":"BTCUSDT","volume":0.01,"sl":62000,"tp":66000}
  {"secret":"CHANGE_ME","action":"sell","symbol":"EURUSD","volume":0.10,"sl":1.0950,"tp":1.0850}
  {"secret":"CHANGE_ME","action":"close","ticket":1}
  {"secret":"CHANGE_ME","action":"close_symbol","symbol":"BTCUSDT"}
  {"secret":"CHANGE_ME","action":"close_all"}
  {"secret":"CHANGE_ME","action":"signal","strategy":"ema_cross_trend","side":"long"}   # log-only signal

Optional fields: "price" (for paper fills; default = last known price), "comment", "strategy".

Security
  - Bind to 127.0.0.1 by default. Expose to the internet only through a tunnel/reverse proxy with HTTPS
    (TradingView requires a publicly reachable URL).
  - The secret is checked on every request; requests without it are rejected (401).
  - Test locally:  curl -X POST http://127.0.0.1:8765/webhook -d '{"secret":"CHANGE_ME","action":"signal","strategy":"test","side":"long"}'
"""

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from broker import PaperBroker, MT5Broker  # noqa: E402


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def telegram_send(token, chat, text):
    if not token or not chat:
        return
    try:
        url = "https://api.telegram.org/bot%s/sendMessage" % token
        data = json.dumps({"chat_id": chat, "text": text}).encode()
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).read()
    except Exception:  # noqa: BLE001
        pass


class Handler(BaseHTTPRequestHandler):
    server_version = "TVWebhook/1.0"

    def log_message(self, fmt, *args):  # quieter logs
        line = "%s %s" % (now(), fmt % args)
        print(line)
        try:
            with open(self.server.log_file, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception:  # noqa: BLE001
            pass

    def _reply(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/health"):
            self._reply(200, {"ok": True, "service": "tv_webhook", "time": now()})
        else:
            self._reply(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if self.path.split("?")[0] not in ("/webhook", "/tv", "/"):
            self._reply(404, {"ok": False, "error": "use /webhook"})
            return
        length = int(self.headers.get("Content-Length", 0) or 0)
        raw = self.rfile.read(length).decode("utf-8", "replace")
        try:
            data = json.loads(raw) if raw.strip() else {}
        except Exception:  # noqa: BLE001 — TradingView plain-text alerts
            data = {"action": "signal", "text": raw.strip()}
        secret = data.get("secret") or self.headers.get("X-Webhook-Secret")
        if self.server.secret and secret != self.server.secret:
            self._reply(401, {"ok": False, "error": "bad secret"})
            return
        try:
            res = self.server.handle_alert(data)
            self._reply(200, {"ok": True, "result": res})
        except Exception as e:  # noqa: BLE001
            self._reply(400, {"ok": False, "error": str(e)})


class Server(ThreadingHTTPServer):
    def __init__(self, addr, handler, broker, secret, log_file, tg_token=None, tg_chat=None):
        super().__init__(addr, handler)
        self.broker = broker
        self.secret = secret
        self.log_file = log_file
        self.tg_token = tg_token
        self.tg_chat = tg_chat

    def handle_alert(self, d):
        action = str(d.get("action") or "signal").lower()
        symbol = d.get("symbol")
        res = {"action": action, "time": now()}
        if action in ("buy", "sell"):
            if not symbol:
                raise ValueError("symbol required")
            vol = float(d.get("volume") or d.get("qty") or 0)
            if vol <= 0:
                raise ValueError("volume required")
            if d.get("price") is not None and isinstance(self.broker, PaperBroker):
                self.broker.update_prices({symbol: float(d["price"])})
            res["order"] = self.broker.order(symbol, action, vol, d.get("sl"), d.get("tp"),
                                             d.get("comment", "tv"), d.get("strategy", ""))
        elif action == "close":
            res["closed"] = self.broker.close(d["ticket"], d.get("price"))
        elif action == "close_symbol":
            closed = []
            for p in self.broker.positions():
                if str(p.get("symbol", "")).upper() == str(symbol).upper():
                    ticket = p.get("ticket", p.get("ticket_id"))
                    closed.append(self.broker.close(ticket, d.get("price")))
            res["closed"] = closed
        elif action == "close_all":
            res["closed"] = [self.broker.close(p.get("ticket")) for p in self.broker.positions()]
        elif action == "signal":
            res["signal"] = {k: d.get(k) for k in ("strategy", "side", "symbol", "price", "text") if d.get(k) is not None}
        else:
            raise ValueError("unknown action %r" % action)
        msg = "TV alert: " + json.dumps(res, default=str)[:400]
        print(msg)
        try:
            with open(self.log_file, "a", encoding="utf-8") as fh:
                fh.write(msg + "\n")
        except Exception:  # noqa: BLE001
            pass
        telegram_send(self.tg_token, self.tg_chat, msg)
        return res


def main():
    ap = argparse.ArgumentParser(description="TradingView webhook receiver")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--secret", default=os.environ.get("TV_WEBHOOK_SECRET", ""))
    ap.add_argument("--broker", choices=["paper", "mt5"], default="paper")
    ap.add_argument("--state", default=os.path.join(os.getcwd(), "paper_state.json"))
    ap.add_argument("--log", default=os.path.join(os.getcwd(), "tv_alerts.log"))
    ap.add_argument("--telegram-token", default=os.environ.get("TELEGRAM_BOT_TOKEN"))
    ap.add_argument("--telegram-chat", default=os.environ.get("TELEGRAM_CHAT_ID"))
    a = ap.parse_args()

    if not a.secret:
        print("WARNING: no --secret set — anyone who can reach this port can send orders.", file=sys.stderr)

    broker = PaperBroker(a.state) if a.broker == "paper" else MT5Broker()
    if a.broker == "mt5":
        broker.connect()

    srv = Server((a.host, a.port), Handler, broker, a.secret, a.log, a.telegram_token, a.telegram_chat)
    print("TV webhook listening on http://%s:%d/webhook  (broker=%s, log=%s)" % (a.host, a.port, a.broker, a.log))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("bye")


if __name__ == "__main__":
    main()
