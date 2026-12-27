"""Gadget setup, with nmcli faked and no network."""
import os, tempfile, threading, urllib.parse, urllib.request
os.environ["CONFIG_FILE"] = os.path.join(tempfile.mkdtemp(), "s.json")
import device

calls = []
device.nmcli = lambda *a: (calls.append(a), (True, ""))[1]
device.time.sleep = lambda s: None
device.first_run()
cfg = device.load()
assert len(cfg["SETUP_CODE"]) == 6 and len(cfg["HOTSPOT_PASSWORD"]) == 8
assert os.stat(device.CONFIG).st_mode & 0o777 == 0o600

server = device.ThreadingHTTPServer(("127.0.0.1", 0), device.Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}"
get = lambda path: urllib.request.urlopen(base + path).read().decode()
post = lambda **f: urllib.request.urlopen(base + "/setup", urllib.parse.urlencode(f).encode()).read().decode()

device.status["hotspot"] = True
assert device.HOTSPOT in get("/") and cfg["HOTSPOT_PASSWORD"] in get("/")
assert "https://" in post(ssid="Home", ICS_URL="/etc/passwd")
assert "Unknown home airport" in post(ssid="Home", ICS_URL="https://x/y.ics", HOME_AIRPORT="QQQ")
assert "Done" in post(ssid="Home", password="pw", ICS_URL="webcal://example/c.ics", HOME_AIRPORT="yvr")
assert device.app.ICS_URL == "https://example/c.ics" and device.app.HOME == "YVR"
for t in threading.enumerate():
    if t is not threading.current_thread() and t.daemon and "join_wifi" in t.name:
        t.join(5)

device.status["hotspot"] = False
assert "Wrong setup code" in post(code="x", DISPLAY_NAME="Intruder")
assert device.load().get("DISPLAY_NAME") != "Intruder"
assert "Done" in post(code=cfg["SETUP_CODE"], DISPLAY_NAME="Dad")
assert device.app.NAME == "Dad" and device.load()["ICS_URL"] == "https://example/c.ics"
assert "example/c.ics" not in get("/setup")          # secrets are never shown again
assert "Family" not in get("/api/status") and '"name": "Dad"' in get("/api/status")
assert not any(getattr(device.app, n) for n, _, _ in device.TOGGLES)
assert "Done" in post(code=cfg["SETUP_CODE"], toggles="1", SHOW_HOTEL="on")
assert device.app.SHOW_HOTEL is True and device.app.SHOW_LAYOVER is False and device.app.SHOW_TRIP_TIMES is False
for _ in range(5):
    post(code="000000x")
assert "Too many" in post(code=cfg["SETUP_CODE"])
device.online = lambda: False
device.retry_network()
assert device.status["hotspot"]                       # still no network: setup Wi-Fi returns
server.shutdown()
print("device tests passed")
