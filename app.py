"""Family flight tracker: iCal schedule + community ADS-B -> JSON + map page."""
import json, math, os, re, threading, time, urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import airportsdata
from icalendar import Calendar

ICS_URL = os.environ.get("ICS_URL", "")
ADSB_BASE = os.environ.get("ADSB_BASE", "https://api.adsb.lol/v2").rstrip("/")
HOME = os.environ.get("HOME_AIRPORT", "YYZ")
NAME = os.environ.get("DISPLAY_NAME", "Your pilot")
PORT = int(os.environ.get("PORT", "8099"))
FAKE_NOW = os.environ.get("FAKE_NOW")          # testing only, e.g. 2027-01-05T22:00:00Z
AIRPORTS = airportsdata.load("IATA")
# Calendar titles: "YVR  3 NRT" (operating) or "YYC  AC200 YVR" (with prefix)
LEG = re.compile(r"^\s*([A-Z]{3})\s+(?:AC)?(\d{1,4})\s+([A-Z]{3})\s*$")

state = {"legs": [], "cal_ok": None, "live": {}}
lock = threading.Lock()

def now():
    if FAKE_NOW:
        return datetime.fromisoformat(FAKE_NOW.replace("Z", "+00:00"))
    return datetime.now(timezone.utc)

def fetch(url):
    if url.startswith("http"):
        req = urllib.request.Request(url, headers={"User-Agent": "family-flight-tracker/1.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read()
    with open(url, "rb") as f:
        return f.read()

def parse_legs(ics):
    """Keep only flight number, airports and times. Crew names and hotels are dropped."""
    legs = {}
    for ev in Calendar.from_ical(ics).walk("VEVENT"):
        m = LEG.match(str(ev.get("summary", "")))
        if not m or str(ev.get("status", "")) == "CANCELLED":
            continue
        orig, num, dest = m.groups()
        if orig not in AIRPORTS or dest not in AIRPORTS or "dtend" not in ev:
            continue
        dep, arr = ev.decoded("dtstart"), ev.decoded("dtend")
        if not isinstance(dep, datetime):
            continue
        dep, arr = dep.astimezone(timezone.utc), arr.astimezone(timezone.utc)
        legs[(num, dep)] = {"num": num, "orig": orig, "dest": dest, "dep": dep, "arr": arr}
    return sorted(legs.values(), key=lambda l: l["dep"])

CITY = {"YUL": "Montreal", "YYZ": "Toronto", "YVR": "Vancouver", "YYC": "Calgary", "NRT": "Tokyo"}

def point(code):
    a = AIRPORTS[code]
    return {"code": code, "city": CITY.get(code, a["city"]), "lat": a["lat"], "lon": a["lon"]}

def vec(lat, lon):
    la, lo = math.radians(lat), math.radians(lon)
    return (math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la))

def great_circle(a, b, f):
    va, vb = vec(*a), vec(*b)
    d = math.acos(max(-1, min(1, sum(x * y for x, y in zip(va, vb)))))
    if d < 1e-6:
        return a
    s, t = math.sin((1 - f) * d) / math.sin(d), math.sin(f * d) / math.sin(d)
    x, y, z = (s * p + t * q for p, q in zip(va, vb))
    return (math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x)))

def callsigns(num):
    # Mainline, then Rouge and Jazz for deadheads on their flight numbers
    n = int(num)
    return [f"ACA{n}"] + ([f"ROU{n}"] if 1000 <= n < 2000 else []) + ([f"JZA{n}"] if n >= 7000 else [])

def lookup(leg):
    for cs in callsigns(leg["num"]):
        data = json.loads(fetch(f"{ADSB_BASE}/callsign/{cs}"))
        for ac in data.get("ac") or []:
            if ac.get("lat") is None or ac.get("seen_pos", 0) > 120:
                continue
            alt = ac.get("alt_baro")
            return {"lat": ac["lat"], "lon": ac["lon"], "ground": alt == "ground",
                    "alt_ft": 0 if alt == "ground" else alt, "speed_kt": ac.get("gs"),
                    "track": ac.get("track"), "reg": ac.get("r"), "type": ac.get("t"), "at": now()}
    return None

def current_leg(legs, t):
    """The leg being flown (or about to be), allowing for delays."""
    for i, l in enumerate(legs):
        nxt = legs[i + 1]["dep"] if i + 1 < len(legs) else None
        end = l["arr"] + timedelta(hours=3)
        if nxt:
            end = min(end, max(l["arr"], nxt - timedelta(minutes=30)))
        live = state["live"].get(key(l))
        landed = t > l["arr"] and (not live or live["ground"])
        if l["dep"] - timedelta(minutes=45) <= t <= end and not (landed and t > l["arr"] + timedelta(minutes=30)):
            return l
    return None

def key(l):
    return f'{l["num"]}@{l["dep"].isoformat()}'

def status():
    t = now()
    with lock:
        legs, live_all, cal_ok = state["legs"], dict(state["live"]), state["cal_ok"]
        leg = current_leg(legs, t)
    out = {"name": NAME, "now": t.isoformat(), "calendar_updated": cal_ok, "flight": None}
    upcoming = [l for l in legs if l["dep"] > t and l is not leg]
    out["next"] = describe(upcoming[0]) if upcoming else None
    if not leg:
        past = [l for l in legs if l["arr"] <= t]
        where = past[-1]["dest"] if past and upcoming else HOME
        out.update(mode="home" if where == HOME else "layover", place=point(where))
        return out

    a, b = point(leg["orig"]), point(leg["dest"])
    A, B = (a["lat"], a["lon"]), (b["lat"], b["lon"])
    live = live_all.get(key(leg))
    total = max((leg["arr"] - leg["dep"]).total_seconds(), 60)
    frac = max(0, min(1, (t - leg["dep"]).total_seconds() / total))
    eta, pos, source = leg["arr"], None, "schedule"

    if live and (t - live["at"]).total_seconds() < 180:
        pos, source = (live["lat"], live["lon"]), "live"
    elif live and not live["ground"]:
        # Signal lost (ocean, Arctic): carry on from the last fix toward the destination
        span = max((leg["arr"] - live["at"]).total_seconds(), 60)
        f = max(0, min(1, (t - live["at"]).total_seconds() / span))
        pos, source = great_circle((live["lat"], live["lon"]), B, f), "estimated"
    else:
        pos = great_circle(A, B, frac)

    if t < leg["dep"] and (source != "live" or live["ground"]):
        phase = "boarding"
    elif source == "live" and live["ground"]:
        near_dest = math.dist(vec(*pos), vec(*B)) < math.dist(vec(*pos), vec(*A))
        phase = "arrived" if near_dest else "taxiing"
    elif source != "live" and t > leg["arr"]:
        phase = "arrived"
    else:
        phase = "in the air"

    flown = math.dist(vec(*A), vec(*pos))
    left = math.dist(vec(*pos), vec(*B))
    out.update(mode="flight", flight={
        **describe(leg), "phase": phase, "source": source, "lat": pos[0], "lon": pos[1],
        "progress": round(flown / (flown + left), 3) if flown + left else 0,
        "minutes_left": max(0, round((eta - t).total_seconds() / 60)),
        **{k: (live or {}).get(k) if source == "live" else None for k in ("alt_ft", "speed_kt", "track")},
        "route": [list(great_circle(A, B, i / 64)) for i in range(65)],
    })
    return out

def describe(l):
    return {"flight": f'AC{l["num"]}', "from": point(l["orig"]), "to": point(l["dest"]),
            "departs": l["dep"].isoformat(), "arrives": l["arr"].isoformat()}

def tiny():
    """Small payload for an ESP32 display."""
    s = status()
    f = s["flight"]
    if f:
        return {"m": "flight", "fl": f["flight"], "o": f["from"]["code"], "d": f["to"]["code"],
                "p": f["progress"], "min": f["minutes_left"], "alt": f["alt_ft"],
                "gs": f["speed_kt"], "lat": round(f["lat"], 2), "lon": round(f["lon"], 2),
                "ph": f["phase"], "src": f["source"]}
    n = s["next"]
    return {"m": s["mode"], "at": s["place"]["code"],
            "next": n and {"fl": n["flight"], "d": n["to"]["code"], "dep": n["departs"]}}

def refresh_calendar():
    legs = parse_legs(fetch(ICS_URL))
    with lock:
        state["legs"], state["cal_ok"] = legs, now().isoformat()

def poll():
    last_cal = 0
    while True:
        try:
            if time.time() - last_cal > 600 or state["cal_ok"] is None:
                refresh_calendar()
                last_cal = time.time()
        except Exception as e:
            # Never print the URL: it is a secret
            print("calendar error:", type(e).__name__, flush=True)
        try:
            with lock:
                leg = current_leg(state["legs"], now())
            if leg:
                fix = lookup(leg)
                if fix:
                    with lock:
                        state["live"][key(leg)] = fix
        except Exception as e:
            print("tracking error:", e, flush=True)
        time.sleep(20)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/status":
            body, kind = json.dumps(status()), "application/json"
        elif path == "/api/tiny":
            body, kind = json.dumps(tiny()), "application/json"
        elif path == "/":
            with open(os.path.join(os.path.dirname(__file__), "static", "index.html")) as f:
                body, kind = f.read(), "text/html; charset=utf-8"
        else:
            return self.send_error(404)
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass

if __name__ == "__main__":
    if not ICS_URL:
        raise SystemExit("Set ICS_URL to your calendar's secret iCal address")
    threading.Thread(target=poll, daemon=True).start()
    print(f"Flight tracker on port {PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
