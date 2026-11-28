#!/usr/bin/env python3
"""Barcode Bridge - laptop agent.

Connects to the relay server, receives barcodes scanned on the phone and types
them wherever the mouse pointer is (in any website or program).
"""
import json
import os
import re
import secrets
import sys
import time
import urllib.request

try:
    import websocket  # websocket-client
    from pynput.keyboard import Controller as Keyboard, Key
    from pynput.mouse import Controller as Mouse, Button
except ImportError:
    print("Missing packages. Run:  pip install -r requirements.txt")
    sys.exit(1)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
DEFAULTS = {
    "server_url": "",
    "room": "",
    # Click once at the current mouse position before typing, so the field
    # under the mouse gets focus. Set to false to type into the field that
    # already has the text cursor instead.
    "click_before_typing": True,
}
ROOM_RE = re.compile(r"[A-Za-z0-9_-]{12,64}")

keyboard = Keyboard()
mouse = Mouse()


def load_config():
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            print("config.json is unreadable, starting fresh.")
    return cfg


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def normalize_url(u):
    u = u.strip().rstrip("/")
    if not re.match(r"^https?://", u):
        u = "https://" + u
    return u


def clean(code):
    return re.sub(r"[\x00-\x1f\x7f]", "", code)[:200]


def type_code(code, enter, click):
    if click:
        mouse.click(Button.left)
        time.sleep(0.08)
    keyboard.type(code)  # unicode typing: works with any keyboard layout
    if enter:
        time.sleep(0.05)
        keyboard.press(Key.enter)
        keyboard.release(Key.enter)


def main():
    cfg = load_config()
    if not cfg["server_url"]:
        cfg["server_url"] = normalize_url(
            input("Server URL (e.g. https://my-app.onrender.com): ")
        )
    if not ROOM_RE.fullmatch(cfg["room"] or ""):
        cfg["room"] = secrets.token_urlsafe(16)
    save_config(cfg)

    base = cfg["server_url"]
    ws_url = re.sub(r"^http", "ws", base) + "/ws?room=" + cfg["room"] + "&role=laptop"

    print("\nOpen this link on your phone once (keep it private):")
    print("  " + base + "/?k=" + cfg["room"])
    print("\nPut the mouse over a field and scan. Press Ctrl+C here to stop.\n")

    def on_open(ws):
        print("Connected. Waiting for scans...")

    def on_message(ws, message):
        try:
            msg = json.loads(message)
        except ValueError:
            return
        if msg.get("type") != "scan":
            return
        code = clean(str(msg.get("code", "")))
        if not code:
            return
        ok = True
        try:
            type_code(code, bool(msg.get("enter")), bool(cfg.get("click_before_typing", True)))
            print("Typed: " + code)
        except Exception as e:  # pragma: no cover
            ok = False
            print("Typing failed: %s" % e)
        try:
            ws.send(json.dumps({"type": "ack", "id": msg.get("id"), "ok": ok}))
        except Exception:
            pass

    def on_error(ws, error):
        print("Connection error: %s" % error)

    delay = 2
    while True:
        # Free hosts put idle servers to sleep; wake it first (can take ~1 min).
        try:
            print("Contacting server...")
            req = urllib.request.Request(
                base + "/health", headers={"User-Agent": "Mozilla/5.0 (BarcodeBridge)"}
            )
            urllib.request.urlopen(req, timeout=90).read()
        except Exception as e:
            print("Server not reachable yet: %s" % e)
        app = websocket.WebSocketApp(
            ws_url, on_open=on_open, on_message=on_message, on_error=on_error
        )
        app.run_forever(ping_interval=25, ping_timeout=10)
        print("Disconnected. Retrying in %ds..." % delay)
        time.sleep(delay)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
        