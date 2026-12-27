"""Plug-in gadget mode (Raspberry Pi): first-run Wi-Fi and calendar setup from a phone.

Run this instead of app.py. Docker and Unraid installs don't use it.
"""
import html, json, os, secrets, subprocess, threading, time, urllib.parse
from http.server import ThreadingHTTPServer

import app

CONFIG = os.environ.get("CONFIG_FILE", "/var/lib/flight-tracker/settings.json")
HOTSPOT = "FlightTracker-Setup"
HOTSPOT_IP = "10.42.0.1"          # NetworkManager's address for a shared connection
FIELDS = ("ICS_URL", "DISPLAY_NAME", "HOME_AIRPORT", "FLIGHTAWARE_KEY", "FR24_TOKEN", "CARTO_KEY", "HOTEL_ZOOM_KM", "DRIVE_HOME_MINUTES")
TOGGLES = (("SHOW_LAYOVER", "Show the city between flights", False),
           ("SHOW_HOTEL", "Show the hotel name", False),
           ("SHOW_HOTEL_ZOOM", "Zoom the map in on the hotel", False),
           ("SHOW_TRIP_TIMES", "Show when the trip starts and ends", False),
           ("SHOW_WEATHER", "Show the weather on layovers", False),
           ("SHOW_LOCAL_TIME", "Show the local time on layovers", False),
           ("SHOW_HOME_COUNTDOWN", "Show a countdown to getting home", False))
lock = threading.Lock()
status = {"hotspot": False, "error": "", "fails": 0, "locked_until": 0, "used": 0}

def load():
    try:
        with open(CONFIG) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}

def save(cfg):
    tmp = CONFIG + ".tmp"
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(cfg, f)
    os.replace(tmp, CONFIG)

def apply(cfg):
    app.ICS_URL = cfg.get("ICS_URL", "")
    app.NAME = cfg.get("DISPLAY_NAME") or "Your pilot"
    app.HOME = cfg.get("HOME_AIRPORT") or "YYZ"
    app.FA_KEY = cfg.get("FLIGHTAWARE_KEY", "")
    app.FR24_TOKEN = cfg.get("FR24_TOKEN", "")
    app.CARTO_KEY = cfg.get("CARTO_KEY", "")
    app.HOTEL_ZOOM_KM = app.zoom_km(cfg.get("HOTEL_ZOOM_KM"))
    app.DRIVE_HOME = app.drive_time(cfg.get("DRIVE_HOME_MINUTES"))
    for name, _, default in TOGGLES:
        setattr(app, name, cfg.get(name, "on" if default else "off") == "on")
    with app.lock:
        app.state.update(weather={}, spots={}, stays=[], trips=[], legs=[], cal_ok=None, live={}, routes={})

def nmcli(*args):
    r = subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=60)
    return r.returncode == 0, r.stdout

def online():
    ok, out = nmcli("-t", "-f", "NAME,TYPE", "connection", "show", "--active")
    return ok and any(l.endswith(("ethernet", "wireless")) and not l.startswith(HOTSPOT + ":")
                      for l in out.splitlines())

def start_hotspot():
    cfg = load()
    ok, _ = nmcli("device", "wifi", "hotspot", "con-name", HOTSPOT, "ssid", HOTSPOT,
                  "password", cfg["HOTSPOT_PASSWORD"])
    status["hotspot"] = ok

def join_wifi(ssid, password):
    """Leave setup mode and join the home network; come back if that fails."""
    time.sleep(2)                                   # let the phone receive the reply first
    nmcli("connection", "down", HOTSPOT)
    status["hotspot"] = False
    time.sleep(3)
    nmcli("device", "wifi", "rescan")
    time.sleep(5)
    args = ["device", "wifi", "connect", ssid] + (["password", password] if password else [])
    ok, _ = nmcli(*args)
    status["error"] = "" if ok else f"Could not join {ssid}. Check the password and try again."
    if not ok:
        start_hotspot()

def watch_network():
    """No network a while after start-up: open the setup hotspot.

    After a power cut the Pi can boot before the router, so a configured unit keeps retrying.
    """
    for _ in range(9):
        if online():
            return
        time.sleep(5)
    start_hotspot()
    while status["hotspot"]:
        time.sleep(300)
        if status["hotspot"] and load().get("ICS_URL") and time.time() - status["used"] > 300:
            retry_network()

def retry_network():
    nmcli("connection", "down", HOTSPOT)
    status["hotspot"] = False
    time.sleep(45)                                  # NetworkManager rejoins known networks itself
    if not online():
        start_hotspot()

def networks():
    ok, out = nmcli("-t", "-f", "SSID", "device", "wifi", "list")
    return sorted({l.replace("\\:", ":") for l in out.splitlines() if l and l != HOTSPOT}) if ok else []

def address():
    try:
        return subprocess.run(["hostname", "-I"], capture_output=True, text=True).stdout.split()[0]
    except (OSError, IndexError):
        return ""

def check(form):
    """Validate the setup form. Blank fields keep what was saved before."""
    cfg = load()
    new = {k: form.get(k, "").strip() for k in FIELDS}
    url = new["ICS_URL"].replace("webcal://", "https://", 1)
    if url and not url.startswith("https://"):
        raise ValueError("The calendar address must start with https://")
    new["ICS_URL"] = url
    new["HOME_AIRPORT"] = new["HOME_AIRPORT"].upper()
    if new["HOME_AIRPORT"] and new["HOME_AIRPORT"] not in app.AIRPORTS:
        raise ValueError("Unknown home airport. Use the 3-letter code, like YYZ")
    cfg.update({k: v for k, v in new.items() if v})
    if "toggles" in form:                 # an unticked box isn't sent at all
        cfg.update({name: "on" if form.get(name) else "off" for name, _, _ in TOGGLES})
    if not cfg.get("ICS_URL"):
        raise ValueError("Paste your calendar address")
    return cfg

PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Flight tracker setup</title>{head}<style>body{{font:18px system-ui;background:#0b1220;color:#eef2f7;max-width:32em;margin:auto;padding:1em}}
input,select,button{{font:inherit;width:100%;box-sizing:border-box;padding:.5em;margin:.2em 0 1em;border-radius:6px}}
.tick{{display:block;margin-bottom:.8em}}.tick input{{width:auto;margin:0 .4em 0 0}}b{{color:#ffd166}}a{{color:#8cc8ff}}</style>{body}"""

def screen_page():
    """What the attached screen shows until setup is finished."""
    cfg = load()
    if status["hotspot"]:
        body = (f"<h1>Set up your flight tracker</h1><p>1. On your phone, join the Wi-Fi <b>{HOTSPOT}</b>"
                f"<br>Password: <b>{cfg['HOTSPOT_PASSWORD']}</b></p><p>2. Open <b>http://{HOTSPOT_IP}/setup</b></p>")
    else:
        where = address()
        body = ("<h1>Set up your flight tracker</h1>" +
                (f"<p>On a phone on the same Wi-Fi, open <b>http://{where}/setup</b></p>"
                 f"<p>Setup code: <b>{cfg['SETUP_CODE']}</b></p>" if where else "<p>Waiting for the network…</p>"))
    return PAGE.format(head='<meta http-equiv="refresh" content="10">', body=body)

def setup_page(message=""):
    cfg = load()
    esc = lambda s: html.escape(str(s), quote=True)
    parts = ["<h1>Flight tracker setup</h1>"]
    if message or status["error"]:
        parts.append(f"<p><b>{esc(message or status['error'])}</b></p>")
    parts.append('<form method="post" action="/setup">')
    if not status["hotspot"]:
        parts.append('<label>Setup code (shown on the tracker screen)<input name="code" inputmode="numeric" required></label>')
    options = "".join(f'<option value="{esc(n)}">' for n in networks())
    parts.append(f'<label>Home Wi-Fi name<input name="ssid" list="nets" {"required" if status["hotspot"] else ""}></label>'
                 f'<datalist id="nets">{options}</datalist>'
                 '<label>Wi-Fi password<input name="password" type="password"></label>')
    saved = " (saved; leave blank to keep)" if cfg.get("ICS_URL") else ""
    parts.append(f'<label>Google Calendar secret iCal address{saved}<input name="ICS_URL" type="password"></label>'
                 '<p>In Google Calendar on a computer: Settings, your schedule calendar, Integrate calendar, '
                 'Secret address in iCal format. Copy it before joining this setup Wi-Fi.</p>'
                 f'<label>Name on screen<input name="DISPLAY_NAME" value="{esc(cfg.get("DISPLAY_NAME", ""))}"></label>'
                 f'<label>Home airport<input name="HOME_AIRPORT" maxlength="3" value="{esc(cfg.get("HOME_AIRPORT", "YYZ"))}"></label>'
                 '<label>FlightAware key (optional)<input name="FLIGHTAWARE_KEY" type="password"></label>'
                 '<label>Flightradar24 token (optional)<input name="FR24_TOKEN" type="password"></label>'
                 '<label>CARTO map key for the dark map (optional, free)<input name="CARTO_KEY" type="password"></label>'
                 '<input type="hidden" name="toggles" value="1">')
    for name, label, default in TOGGLES:
        ticked = "checked" if cfg.get(name, "on" if default else "off") == "on" else ""
        parts.append(f'<label class="tick"><input type="checkbox" name="{name}" {ticked}> {label}</label>')
    parts.append('<label>Hotel zoom distance in km<input name="HOTEL_ZOOM_KM" inputmode="decimal" '
                 f'value="{esc(cfg.get("HOTEL_ZOOM_KM", "15"))}"></label>'
                 '<label>Drive home after a trip, in minutes (2 hours = 120 minutes)<input name="DRIVE_HOME_MINUTES" inputmode="numeric" '
                 f'value="{esc(cfg.get("DRIVE_HOME_MINUTES", "0"))}"></label><button>Save</button></form>')
    return PAGE.format(head="", body="".join(parts))

def submit(form):
    """Returns the page to show after the setup form is sent."""
    if not status["hotspot"]:
        if time.time() < status["locked_until"]:
            return setup_page("Too many wrong codes. Wait five minutes.")
        if not secrets.compare_digest(form.get("code", "").strip().encode(), load()["SETUP_CODE"].encode()):
            status["fails"] += 1
            if status["fails"] >= 5:
                status.update(fails=0, locked_until=time.time() + 300)
            return setup_page("Wrong setup code")
        status["fails"] = 0
    ssid = form.get("ssid", "").strip()
    if status["hotspot"] and not ssid:
        return setup_page("Choose your home Wi-Fi")
    if ssid.startswith("-"):
        return setup_page("That Wi-Fi name isn't supported")
    try:
        with lock:
            cfg = check(form)
            save(cfg)
            apply(cfg)
    except ValueError as e:
        return setup_page(str(e))
    if ssid:
        threading.Thread(target=join_wifi, args=(ssid, form.get("password", "")), daemon=True).start()
        note = (f"Saved. The tracker is joining <b>{html.escape(ssid)}</b>. Reconnect your phone to your home Wi-Fi. "
                "If the setup network comes back, the password was wrong.")
    else:
        note = 'Saved. <a href="/">Open the map</a>'
    return PAGE.format(head="", body=f"<h1>Done</h1><p>{note}</p>")

class Handler(app.Handler):
    def send_page(self, page):
        data = page.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        local = self.client_address[0] in ("127.0.0.1", "::1")
        needs_setup = status["hotspot"] or not load().get("ICS_URL")
        if path == "/setup":
            status["used"] = time.time()             # don't drop the hotspot under someone
            return self.send_page(setup_page())
        if path == "/code" and local:
            return self.send_page(PAGE.format(head="", body=f"<h1>Setup code: <b>{load()['SETUP_CODE']}</b></h1>"
                                              f"<p>Open <b>http://{address()}/setup</b></p><a href='/'>Back to the map</a>"))
        if needs_setup:
            if local:
                return self.send_page(screen_page())
            # Anything a phone asks for on the hotspot leads to setup (captive portal)
            self.send_response(302)
            self.send_header("Location", f"http://{HOTSPOT_IP}/setup" if status["hotspot"] else "/setup")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        return super().do_GET()

    def do_POST(self):
        if self.path != "/setup":
            return super().do_POST()
        length = min(int(self.headers.get("Content-Length") or 0), 4000)
        form = dict(urllib.parse.parse_qsl(self.rfile.read(length).decode("utf-8", "replace")))
        self.send_page(submit(form))

def first_run():
    cfg = load()
    cfg.setdefault("SETUP_CODE", f"{secrets.randbelow(10**6):06d}")
    cfg.setdefault("HOTSPOT_PASSWORD", f"{secrets.randbelow(10**8):08d}")
    save(cfg)
    apply(cfg)

def main():
    first_run()
    threading.Thread(target=watch_network, daemon=True).start()
    threading.Thread(target=app.poll, daemon=True).start()
    print(f"Flight tracker (device) on port {app.PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", app.PORT), Handler).serve_forever()

if __name__ == "__main__":
    main()
