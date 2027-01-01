#!/usr/bin/env python3
"""
Notifications: send a message (signal, report, alert) to Telegram, Discord,
Slack or email.

Usage
  python3 notify.py --telegram-token TOKEN --telegram-chat CHAT --message "BTCUSDT LONG 63500 SL 62900 TP 64800"
  python3 notify.py --discord-webhook https://discord.com/api/webhooks/... --message "hello"
  python3 notify.py --slack-webhook https://hooks.slack.com/services/... --message "hello"
  python3 notify.py --email-to you@example.com --smtp-host smtp.gmail.com --smtp-port 587 \
                    --smtp-user you@example.com --smtp-pass apppassword --message "hello"
  echo "text" | python3 notify.py --telegram-token ... --telegram-chat ...

Environment variables are used when flags are missing:
  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, DISCORD_WEBHOOK_URL, SLACK_WEBHOOK_URL,
  SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, EMAIL_TO
"""

import argparse
import json
import os
import smtplib
import sys
import urllib.parse
import urllib.request
from email.message import EmailMessage


def post_json(url, obj, timeout=15):
    data = json.dumps(obj).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status


def send_telegram(token, chat, text):
    url = "https://api.telegram.org/bot%s/sendMessage" % token
    return post_json(url, {"chat_id": chat, "text": text})


def send_discord(url, text):
    return post_json(url, {"content": text[:1900]})


def send_slack(url, text):
    return post_json(url, {"text": text})


def send_email(host, port, user, password, to, subject, body):
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = to
    msg.set_content(body)
    with smtplib.SMTP(host, int(port), timeout=20) as s:
        s.starttls()
        if user and password:
            s.login(user, password)
        s.send_message(msg)
    return True


def main():
    ap = argparse.ArgumentParser(description="Send notifications")
    ap.add_argument("--message"); ap.add_argument("--subject", default="Trading alert")
    ap.add_argument("--telegram-token"); ap.add_argument("--telegram-chat")
    ap.add_argument("--discord-webhook"); ap.add_argument("--slack-webhook")
    ap.add_argument("--email-to"); ap.add_argument("--smtp-host"); ap.add_argument("--smtp-port", default="587")
    ap.add_argument("--smtp-user"); ap.add_argument("--smtp-pass")
    a = ap.parse_args()

    text = a.message if a.message is not None else sys.stdin.read().strip()
    if not text:
        raise SystemExit("no message")

    sent = 0
    errors = []
    tg_tok = a.telegram_token or os.environ.get("TELEGRAM_BOT_TOKEN")
    tg_chat = a.telegram_chat or os.environ.get("TELEGRAM_CHAT_ID")
    if tg_tok and tg_chat:
        try:
            send_telegram(tg_tok, tg_chat, text); sent += 1
        except Exception as e:  # noqa: BLE001
            errors.append("telegram: %s" % e)
    dw = a.discord_webhook or os.environ.get("DISCORD_WEBHOOK_URL")
    if dw:
        try:
            send_discord(dw, text); sent += 1
        except Exception as e:  # noqa: BLE001
            errors.append("discord: %s" % e)
    sw = a.slack_webhook or os.environ.get("SLACK_WEBHOOK_URL")
    if sw:
        try:
            send_slack(sw, text); sent += 1
        except Exception as e:  # noqa: BLE001
            errors.append("slack: %s" % e)
    to = a.email_to or os.environ.get("EMAIL_TO")
    host = a.smtp_host or os.environ.get("SMTP_HOST")
    if to and host:
        try:
            send_email(host, a.smtp_port or os.environ.get("SMTP_PORT", "587"), a.smtp_user or os.environ.get("SMTP_USER"),
                       a.smtp_pass or os.environ.get("SMTP_PASS"), to, a.subject, text); sent += 1
        except Exception as e:  # noqa: BLE001
            errors.append("email: %s" % e)
    if not sent and not errors:
        print("Nothing sent: no channel configured (use --telegram-token/--telegram-chat, --discord-webhook, "
              "--slack-webhook or --smtp-*). Message: " + text[:200], file=sys.stderr)
        sys.exit(2)
    print("sent to %d channel(s)" % sent + (("; errors: " + "; ".join(errors)) if errors else ""))
    if errors and not sent:
        sys.exit(1)


if __name__ == "__main__":
    main()
