# TradingView connection

TradingView has **no official personal trading API**, so there are three practical ways to connect it:

| Way | What it does | Script |
|---|---|---|
| 1. Alert → webhook (two-way: signals → orders) | A Pine alert sends JSON to your server; the server places the order on paper / MT5 | `scripts/tv_webhook.py` + `pine/tradingview_alert.pine` |
| 2. Data download (one-way: candles → analysis) | Export TradingView candles to CSV and analyse with `scan.py` / `strategies.py` | `scripts/tv_data.py` (tvdatafeed) or TradingView's own CSV export |
| 3. Manual | You look at the chart, the model analyses the screenshot and draws the zones | `scripts/draw_zones.py` |

---

## 1. Alerts → webhook → broker (automation)

### Step 1 — run the receiver

```bash
python3 scripts/tv_webhook.py --port 8765 --secret MY_SECRET --broker paper --state paper_state.json
# later, on a Windows machine with MT5:
# python scripts/tv_webhook.py --port 8765 --secret MY_SECRET --broker mt5
```

Endpoints:

- `POST /webhook` — JSON body (see below). `401` if the secret is wrong.
- `GET /health` — `{"ok": true}` for uptime checks.

Message format (put this in the TradingView alert message):

```json
{"secret":"MY_SECRET","action":"buy","symbol":"BTCUSDT","volume":0.01,"sl":62000,"tp":66000}
```

| action | fields | effect |
|---|---|---|
| `buy` / `sell` | `symbol`, `volume`, `sl`, `tp`, optional `price`, `comment` | market order (paper needs `price` or a known last price) |
| `close` | `ticket` | close one position |
| `close_symbol` | `symbol` | close all positions of that symbol |
| `close_all` | — | close everything |
| `signal` | `strategy`, `side`, optional `text` | log only (no order) — for testing the pipe |

Optional: `--telegram-token` + `--telegram-chat` sends every alert result to Telegram.

### Step 2 — expose the receiver to TradingView

TradingView must reach the URL over **HTTPS** from the internet. Options:

- A VPS with a domain + HTTPS reverse proxy (nginx/caddy) → `https://your-domain/webhook`.
- A tunnel from your PC: `cloudflared tunnel --url http://127.0.0.1:8765` (or ngrok) → use the https URL it prints.

Keep the `--secret` long and random; the secret is the only thing that authorises orders.

### Step 3 — create the alert in TradingView

1. Add `pine/tradingview_alert.pine` to the chart (or any indicator/strategy you use). Replace `CHANGE_ME` with your secret.
2. Right-click → **Add alert** → Condition: the strategy/indicator → **Notifications → Webhook URL**:
   `https://your-domain/webhook`.
3. Message: `{{strategy.order.alert_message}}` if you use the script's `alert()` function, or the JSON from above.
4. Frequency: **Once per bar close** (never "once per bar" for trading signals).
5. Webhook notifications need a TradingView plan that includes webhooks (Pro+ at the time of writing).

### Step 4 — watch the log

`tv_alerts.log` gets one line per request; `paper_state.json` shows simulated fills; MT5 orders appear in
the terminal. Test first with `"action":"signal"` and `--broker paper`.

---

## 2. Candles → CSV (analysis)

### Option A — tvdatafeed (community package)

```bash
pip install --upgrade tvdatafeed
python3 scripts/tv_data.py --symbol AAPL --exchange NASDAQ --interval 1h --bars 500 --out data/AAPL.csv
python3 scripts/tv_data.py --symbol BTCUSD --exchange BITSTAMP --interval 15m --bars 1000 --out data/BTCUSD_15m.csv
python3 scripts/scan.py data/AAPL.csv --symbol AAPL --timeframe 1h
```

Useful exchanges: `BINANCE`, `BITSTAMP`, `COINBASE`, `NASDAQ`, `NYSE`, `OANDA`, `FX_IDC`, `TVC` (indices), `CAPITALCOM`.
Intervals: `1 3 5 15 30 45 1h 2h 3h 4h 1D 1W 1M`.
`tvdatafeed` may need a free TradingView username/password for some symbols (`--username`, `--password`),
and TradingView rate-limits heavy use.

### Option B — TradingView export (no extra package)

On the chart: **⋯ → Export chart data → CSV**. The file has columns time, open, high, low, close, volume →
`scan.py` reads it directly (rename columns to `time,open,high,low,close,volume` if needed).

---

## 3. Limits to be honest about

- TradingView does not let a personal account trade through an API; webhooks are the official automation path.
- Alerts fire on TradingView's servers; the receiver must be reachable 24/7 (VPS recommended).
- A webhook alert is "fire and forget" — there is no confirmation back to TradingView. Check the broker state
  (`broker.py positions` / the bot log) to see what really happened.
- Never share your webhook secret; rotate it if leaked.
- Alerts on `"once per bar"` can fire on a forming candle and repaint — use `"once per bar close"`.
