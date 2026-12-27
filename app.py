"""Family flight tracker: iCal schedule + community ADS-B -> JSON + map page."""
import json, math, os, re, threading, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import airportsdata
from icalendar import Calendar

ICS_URL = os.environ.get("ICS_URL", "")
ADSB_BASE = os.environ.get("ADSB_BASE", "https://api.adsb.lol/v2").rstrip("/")
HOME = (os.environ.get("HOME_AIRPORT") or "YYZ").strip().upper()
NAME = os.environ.get("DISPLAY_NAME") or "Your pilot"
PORT = int(os.environ.get("PORT", "8099"))
FAKE_NOW = os.environ.get("FAKE_NOW")          # preview a date, e.g. 2027-01-05T22:00:00Z
AIRPORTS = airportsdata.load("IATA")
def setting(name, default):
    """An on/off setting. Blank or unrecognised values keep the default."""
    v = str(os.environ.get(name) or "").strip().lower()
    return True if v in ("on", "true", "yes", "1") else False if v in ("off", "false", "no", "0") else default

# What is shown besides the flights themselves
SHOW_LAYOVER = setting("SHOW_LAYOVER", False)          # the city between flights
SHOW_HOTEL = setting("SHOW_HOTEL", False)             # the hotel's name
SHOW_TRIP_TIMES = setting("SHOW_TRIP_TIMES", False)    # when the whole trip starts and ends
SHOW_HOTEL_ZOOM = setting("SHOW_HOTEL_ZOOM", False)   # zoom the map in on the hotel
def zoom_km(value):
    """How far around the hotel the zoomed map reaches, in km."""
    try:
        return min(200.0, max(0.3, float(value)))
    except (TypeError, ValueError):
        return 15.0

HOTEL_ZOOM_KM = zoom_km(os.environ.get("HOTEL_ZOOM_KM"))
SHOW_WEATHER = setting("SHOW_WEATHER", False)                # weather in the layover city
SHOW_LOCAL_TIME = setting("SHOW_LOCAL_TIME", False)          # the time there
SHOW_HOME_COUNTDOWN = setting("SHOW_HOME_COUNTDOWN", False)  # time left until home

def drive_time(value):
    """Minutes from the end of a trip to the front door. Blank or unrecognised means none."""
    try:
        return timedelta(minutes=min(1440.0, max(0.0, float(value))))
    except (TypeError, ValueError):
        return timedelta(0)

DRIVE_HOME = drive_time(os.environ.get("DRIVE_HOME_MINUTES"))
WEATHER = "https://api.open-meteo.com/v1/forecast"           # free for non-commercial use, no key
GEOCODER = "https://nominatim.openstreetmap.org/search"
# Optional paid feeds. Each user supplies their own key; blank means unused.
FR24_TOKEN = os.environ.get("FR24_TOKEN", "").strip()
FA_KEY = os.environ.get("FLIGHTAWARE_KEY", "").strip()
CARTO_KEY = os.environ.get("CARTO_KEY", "").strip()    # free key for the Dark Matter map
PAID_ORDER = os.environ.get("PAID_ORDER") or "flightradar24,flightaware"
PAID_INTERVAL = int(os.environ.get("PAID_INTERVAL") or 300)        # seconds between paid checks
PAID_DAILY_LIMIT = int(os.environ.get("PAID_DAILY_LIMIT") or 100)  # paid requests per day
FRESH = 360                                                        # a fix this recent counts as live
paid = {"day": None, "used": 0, "last": 0.0, "fa_ids": {}}
# Calendar titles: "YVR  3 NRT" (operating) or "YYC  AC200 YVR" (with prefix)
LEG = re.compile(r"^\s*([A-Z]{3})\s+(?:AC)?(\d{1,4})\s+([A-Z]{3})\s*$")
HOTEL = re.compile(r"^\s*(.+?)\s*\(\d{1,3}:\d{2}\)\s*$")   # "Some Hotel (24:45)"
PAIRING = re.compile(r"^\s*T\d{3,5}\b")                        # "T1234 (Layovers: ...)"

state = {"legs": [], "stays": [], "trips": [], "spots": {}, "weather": {}, "cal_ok": None, "live": {}, "routes": {}}
lock = threading.Lock()

def now():
    if FAKE_NOW:
        try:
            t = datetime.fromisoformat(FAKE_NOW.strip().replace("Z", "+00:00"))
            return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
        except ValueError:
            pass                                # a mistyped preview date is ignored
    return datetime.now(timezone.utc)

def fetch(url, headers=None):
    if url.startswith("http"):
        req = urllib.request.Request(url, headers={"User-Agent": "family-flight-tracker/1.0", **(headers or {})})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read()
    with open(url, "rb") as f:
        return f.read()

def parse_legs(ics):
    """Keep only flight number, airports and times. Crew names are never read."""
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

def timed_events(ics):
    for ev in Calendar.from_ical(ics).walk("VEVENT"):
        if str(ev.get("status", "")) == "CANCELLED" or "dtstart" not in ev:
            continue
        start = ev.decoded("dtstart")
        end = ev.decoded("dtend") if "dtend" in ev else start
        if isinstance(start, datetime):
            yield str(ev.get("summary", "")), start.astimezone(timezone.utc), end.astimezone(timezone.utc)

def parse_stays(ics, legs):
    """Hotel stays that follow a flight. The address is only used to find the hotel on the map."""
    events = list(timed_events(ics))
    addresses = {(str(ev.get("summary", "")), ev.decoded("dtstart")): str(ev.get("location", "")).strip()
                 for ev in Calendar.from_ical(ics).walk("VEVENT") if "dtstart" in ev}
    stays = []
    for title, start, end in events:
        m = HOTEL.match(title)
        before = [l for l in legs if timedelta(0) <= start - l["arr"] <= timedelta(hours=4)]
        if m and before and not PAIRING.match(title):
            stays.append({"hotel": m.group(1), "city": before[-1]["dest"], "start": start, "end": end,
                          "address": addresses.get((title, start), "")})
    return sorted(stays, key=lambda s: s["start"])

def parse_trips(ics):
    return sorted(((start, end) for title, start, end in timed_events(ics) if PAIRING.match(title)))

def current_stay(stays, t):
    margin = timedelta(minutes=30)
    return next((s for s in stays if s["start"] - margin <= t <= s["end"] + margin), None)

def locate_hotel():
    """With hotel zoom on, look up the current hotel once. This sends its address to OpenStreetMap."""
    if not (SHOW_HOTEL_ZOOM and SHOW_LAYOVER):
        return
    with lock:
        stay = current_stay(state["stays"], now())
    if not stay:
        return
    cache_key = (stay["hotel"], stay["address"])
    spot = state["spots"].setdefault(cache_key, {"at": None, "done": False, "next": 0.0})
    if spot["done"] or time.time() < spot["next"]:
        return
    airport = AIRPORTS[stay["city"]]
    try:
        name = stay["hotel"]
        # calendar names are often cut short ("... Airport Hote"), so also try without the last word
        shorter = name.rsplit(" ", 1)[0] if len(name.split()) > 2 else ""
        for query in filter(None, (stay["address"], name, shorter, f'{name}, {airport["city"]}')):
            url = f'{GEOCODER}?{urllib.parse.urlencode({"q": query, "format": "jsonv2", "limit": 1})}'
            time.sleep(1.1)                     # their limit is one request a second
            found = json.loads(fetch(url))
            if found:
                at = (float(found[0]["lat"]), float(found[0]["lon"]))
                # a match far from the airport is the wrong place
                if 6371 * span(at, (airport["lat"], airport["lon"])) < 100:
                    spot["at"] = at
                    break
        spot["done"] = True
        print("hotel lookup:", "found" if spot["at"] else "not found", flush=True)
    except Exception as e:
        spot["next"] = time.time() + 900
        print("hotel lookup error:", getattr(e, "code", type(e).__name__), flush=True)

def describe_sky(code):
    """A WMO weather code in plain words."""
    for top, words in ((0, "Clear"), (2, "Partly cloudy"), (3, "Cloudy"), (48, "Fog"), (57, "Drizzle"),
                       (67, "Rain"), (77, "Snow"), (82, "Rain showers"), (86, "Snow showers"), (99, "Thunderstorm")):
        if code <= top:
            return words

def refresh_weather():
    """Weather for the layover city, at most every 15 minutes."""
    if not (SHOW_WEATHER and SHOW_LAYOVER):
        return
    s = status()
    if s.get("mode") != "layover":
        return
    place = s["place"]
    old = state["weather"].get(place["code"], {})
    if time.time() < old.get("next", 0):
        return
    query = urllib.parse.urlencode({"latitude": place["lat"], "longitude": place["lon"],
                                    "current": "temperature_2m,weather_code"})
    try:
        c = json.loads(fetch(f"{WEATHER}?{query}"))["current"]
        state["weather"][place["code"]] = {"temp_c": round(c["temperature_2m"]), "sky": describe_sky(c["weather_code"]),
                                           "at": time.time(), "next": time.time() + 900}
    except Exception as e:
        state["weather"][place["code"]] = {**old, "next": time.time() + 300}
        print("weather error:", getattr(e, "code", type(e).__name__), flush=True)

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

def lookup_callsign(cs):
    data = json.loads(fetch(f"{ADSB_BASE}/callsign/{cs}"))
    for ac in data.get("ac") or []:
        if ac.get("lat") is None or ac.get("seen_pos", 0) > 120:
            continue
        alt = ac.get("alt_baro")
        return {"lat": ac["lat"], "lon": ac["lon"], "ground": alt == "ground",
                "alt_ft": 0 if alt == "ground" else alt, "speed_kt": ac.get("gs"),
                "track": ac.get("track"), "reg": ac.get("r"), "type": ac.get("t"),
                "at": now() - timedelta(seconds=ac.get("seen_pos") or 0)}
    return None

def lookup(leg):
    for cs in callsigns(leg["num"]):
        fix = lookup_callsign(cs)
        if fix:
            return fix

def paid_get(url, headers):
    """One billed request, counted against the daily limit."""
    today = now().date()
    if paid["day"] != today:
        paid.update(day=today, used=0)
    if paid["used"] >= PAID_DAILY_LIMIT:
        raise RuntimeError("daily paid limit reached")
    paid["used"] += 1
    return json.loads(fetch(url, headers))

def parse_time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))

def make_fix(lat, lon, alt_ft, speed, track, stamp):
    return {"lat": lat, "lon": lon, "alt_ft": alt_ft, "speed_kt": speed, "track": track,
            "ground": alt_ft == 0, "at": parse_time(stamp)}

def fr24_lookup(leg):
    query = urllib.parse.urlencode({"callsigns": ",".join(callsigns(leg["num"]))})
    data = paid_get(f"https://fr24api.flightradar24.com/api/live/flight-positions/light?{query}",
                    {"Authorization": f"Bearer {FR24_TOKEN}", "Accept-Version": "v1", "Accept": "application/json"})
    for p in data.get("data") or []:
        return make_fix(p["lat"], p["lon"], p.get("alt"), p.get("gspeed"), p.get("track"), p["timestamp"])

FA_BASE = "https://aeroapi.flightaware.com/aeroapi"

def filed_route(route_key, callsign, pick):
    """The filed flight plan from FlightAware, looked up once per flight and cached."""
    if not FA_KEY:
        return None
    r = state["routes"].setdefault(route_key, {"points": None, "tries": 0, "next": 0.0})
    if r["points"] or r["tries"] >= 3 or time.time() < r["next"]:
        return r if r["points"] else None
    r.update(tries=r["tries"] + 1, next=time.time() + 900)   # plans can be filed late: retry twice
    headers = {"x-apikey": FA_KEY}
    try:
        flight = pick(paid_get(f"{FA_BASE}/flights/{callsign}", headers).get("flights") or [])
        if not flight:
            return None
        data = paid_get(f"{FA_BASE}/flights/{urllib.parse.quote(flight['fa_flight_id'])}/route", headers)
        points = [(p["latitude"], p["longitude"]) for p in data.get("fixes") or []
                  if p.get("latitude") is not None and p.get("longitude") is not None]
        if len(points) < 2:
            return None
        r.update(points=points, orig=(flight.get("origin") or {}).get("code_iata"),
                 dest=(flight.get("destination") or {}).get("code_iata"))
        return r
    except Exception as e:
        print("route error:", getattr(e, "code", type(e).__name__), flush=True)

def match_leg(leg, flights):
    """One flight number covers several days: match the origin and departure time."""
    best = None
    for f in flights:
        sched = f.get("scheduled_out") or f.get("scheduled_off")
        if not sched or (f.get("origin") or {}).get("code_iata") != leg["orig"]:
            continue
        gap = abs((parse_time(sched) - leg["dep"]).total_seconds())
        if gap < 12 * 3600 and (best is None or gap < best[0]):
            best = (gap, f)
    return best and best[1]

def leg_route(leg):
    return filed_route(key(leg), callsigns(leg["num"])[0], lambda flights: match_leg(leg, flights))

def span(p, q):
    return math.dist(vec(*p), vec(*q))

def build_path(a, b, filed=None):
    """Evenly spaced points from a to b, through the filed fixes when there are any."""
    stops = [a, *(filed or []), b]
    step = max(sum(span(p, q) for p, q in zip(stops, stops[1:])) / 200, 1e-6)
    out = [a]
    for p, q in zip(stops, stops[1:]):
        n = max(1, math.ceil(span(p, q) / step))
        out += [great_circle(p, q, i / n) for i in range(1, n + 1)]
    return out

def nearest(path, pos):
    return min(range(len(path)), key=lambda i: span(path[i], pos))

def length(path):
    return sum(span(p, q) for p, q in zip(path, path[1:]))

def along(path, f):
    """The point a fraction f of the way along a path."""
    left = length(path) * f
    for p, q in zip(path, path[1:]):
        d = span(p, q)
        if d and left <= d:
            return great_circle(p, q, left / d)
        left -= d
    return path[-1]

def progress(path, pos):
    total = length(path)
    return round(length(path[:nearest(path, pos) + 1]) / total, 3) if total else 0

def fa_lookup(leg):
    base, headers = FA_BASE, {"x-apikey": FA_KEY}
    flight_id = paid["fa_ids"].get(key(leg))
    if not flight_id:
        flight = match_leg(leg, paid_get(f"{base}/flights/{callsigns(leg['num'])[0]}", headers).get("flights") or [])
        if not flight:
            return None
        flight_id = paid["fa_ids"][key(leg)] = flight["fa_flight_id"]
    p = paid_get(f"{base}/flights/{urllib.parse.quote(flight_id)}/position", headers).get("last_position")
    if p:
        alt = p.get("altitude")  # hundreds of feet
        return make_fix(p["latitude"], p["longitude"], None if alt is None else alt * 100,
                        p.get("groundspeed"), p.get("heading"), p["timestamp"])

def save(leg, fix):
    """Keep the newest fix."""
    with lock:
        old = state["live"].get(key(leg))
        if fix and (not old or fix["at"] > old["at"]):
            if old and not fix.get("type"):
                fix["type"] = old.get("type")   # paid feeds don't say what aircraft it is
            state["live"][key(leg)] = fix

def track_leg(leg):
    """Free feed first; paid feeds only while airborne and the free one has lost the aircraft."""
    try:
        fix = lookup(leg)
        if fix:
            return save(leg, fix)
    except Exception as e:
        print("adsb error:", type(e).__name__, flush=True)
    t = now()
    old = state["live"].get(key(leg))
    if old and (t - old["at"]).total_seconds() < FRESH:
        return
    if not leg["dep"] <= t <= leg["arr"] + timedelta(hours=3) or time.time() - paid["last"] < PAID_INTERVAL:
        return
    feeds = {"flightradar24": (FR24_TOKEN, fr24_lookup), "flightaware": (FA_KEY, fa_lookup)}
    for name in (n.strip() for n in PAID_ORDER.split(",")):
        secret, find = feeds.get(name, ("", None))
        if not secret:
            continue
        paid["last"] = time.time()
        try:
            fix = find(leg)
            if fix and (t - fix["at"]).total_seconds() < FRESH:
                return save(leg, fix)
        except Exception as e:
            # Report the kind of error only, never the request or the key
            print(f"{name} error:", getattr(e, "code", type(e).__name__), flush=True)

# Manual tracking: follow any flight number for a while (free feed only)
ICAO = {
    # Canada
    "AC": "ACA", "RV": "ROU", "QK": "JZA", "WS": "WJA", "WR": "WEN", "PD": "POE", "TS": "TSC",
    "F8": "FLE", "PB": "PVL", "5T": "MPE", "4N": "ANT",
    # United States, including regional and cargo operators
    "AA": "AAL", "DL": "DAL", "UA": "UAL", "WN": "SWA", "AS": "ASA", "B6": "JBU", "F9": "FFT",
    "G4": "AAY", "HA": "HAL", "SY": "SCX", "MX": "MXY", "XP": "VXP", "OO": "SKW", "YX": "RPA",
    "MQ": "ENY", "9E": "EDV", "QX": "QXE", "OH": "JIA", "PT": "PDT", "YV": "ASH", "G7": "GJS",
    "FX": "FDX", "5X": "UPS",
    # Elsewhere
    "BA": "BAW", "LH": "DLH", "AF": "AFR", "NH": "ANA", "JL": "JAL"}
MANUAL_HOURS = 12

def parse_flight(text):
    m = re.match(r"^(?:([A-Z]{3})|([A-Z0-9]{2}))0*(\d{1,4})$", re.sub(r"\s", "", str(text).upper()))
    if not m or not (m.group(1) or m.group(2) in ICAO):
        raise ValueError("Use a flight number with its airline code, like BA85")
    code = m.group(1) or ICAO[m.group(2)]
    iata = next((k for k, v in ICAO.items() if v == code), code)
    return f"{iata}{m.group(3)}", f"{code}{m.group(3)}"

def find_route(callsign):
    """Community route database. It can be missing or out of date."""
    try:
        data = json.loads(fetch(f"https://api.adsbdb.com/v0/callsign/{callsign}"))
        r = data["response"]["flightroute"]
        return r["origin"]["iata_code"], r["destination"]["iata_code"]
    except Exception:
        return None, None

def set_manual(flight, orig="", dest=""):
    name, callsign = parse_flight(flight)
    orig, dest = str(orig).strip().upper(), str(dest).strip().upper()
    for code in (orig, dest):
        if code and code not in AIRPORTS:
            raise ValueError(f"Unknown airport {code}")
    typed = (orig, dest)
    if not (orig and dest):
        found = find_route(callsign)
        orig, dest = orig or found[0], dest or found[1]
    manual = {"flight": name, "callsign": callsign, "fix": None, "since": now(), "typed": typed, "filed": None,
              "orig": orig if orig in AIRPORTS else None, "dest": dest if dest in AIRPORTS else None}
    with lock:
        state["manual"] = manual
    track_manual()

def track_manual():
    manual = state.get("manual")
    if not manual:
        return
    if now() - manual["since"] > timedelta(hours=MANUAL_HOURS):
        with lock:
            state["manual"] = None
        return
    try:
        fix = lookup_callsign(manual["callsign"])
        if fix:
            manual["fix"] = fix
    except Exception as e:
        print("adsb error:", type(e).__name__, flush=True)
    add_manual_route(manual)

def add_manual_route(manual):
    orig, dest = manual["typed"]
    def pick(flights):
        flights = [f for f in flights if (not orig or (f.get("origin") or {}).get("code_iata") == orig)
                   and (not dest or (f.get("destination") or {}).get("code_iata") == dest)]
        airborne = [f for f in flights if f.get("actual_off") and not f.get("actual_on")]
        if airborne:
            return airborne[0]
        timed = [f for f in flights if f.get("scheduled_out")]
        return min(timed, key=lambda f: abs((parse_time(f["scheduled_out"]) - now()).total_seconds()), default=None)
    r = filed_route(f"manual:{manual['callsign']}:{orig}:{dest}:{manual['since'].date()}", manual["callsign"], pick)
    if r:
        # FlightAware knows today's airports better than the community route list
        for end in ("orig", "dest"):
            if r.get(end) in AIRPORTS:
                manual[end] = r[end]
        manual["filed"] = r["points"]

def manual_status(manual, t):
    a = point(manual["orig"]) if manual["orig"] else None
    b = point(manual["dest"]) if manual["dest"] else None
    fix = manual["fix"]
    live = bool(fix) and (t - fix["at"]).total_seconds() < FRESH
    f = {"flight": manual["flight"], "from": a, "to": b, "source": "live" if live else "none",
         "lat": fix and fix["lat"], "lon": fix and fix["lon"], "progress": None, "minutes_left": None,
         "route": None, "phase": "not heard" if not fix else "on the ground" if fix["ground"] else "in the air",
         "age_s": round((t - fix["at"]).total_seconds()) if fix else None,
         "type": fix.get("type") if fix else None,
         **{k: fix[k] if live else None for k in ("alt_ft", "speed_kt", "track")}}
    if a and b:
        A, B = (a["lat"], a["lon"]), (b["lat"], b["lon"])
        path = build_path(A, B, manual["filed"])
        f["route"] = [list(p) for p in path]
        f["route_source"] = "filed" if manual["filed"] else "direct"
        if fix:
            pos = (fix["lat"], fix["lon"])
            f["progress"] = progress(path, pos)
            if live and not fix["ground"] and (fix["speed_kt"] or 0) > 150:
                km = 6371 * length([pos, *path[nearest(path, pos) + 1:]])
                f["minutes_left"] = round(km / 1.852 / fix["speed_kt"] * 60)
    return {"name": NAME, "now": t.isoformat(), "mode": "manual", "flight": f, "next": None}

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
    manual = state.get("manual")
    if manual and t - manual["since"] <= timedelta(hours=MANUAL_HOURS):
        return {**manual_status(manual, t), "carto_key": CARTO_KEY or None}
    with lock:
        legs, live_all, cal_ok = state["legs"], dict(state["live"]), state["cal_ok"]
        stays, trips = state["stays"], state["trips"]
        leg = current_leg(legs, t)
    out = {"name": NAME, "now": t.isoformat(), "calendar_updated": cal_ok, "flight": None,
           "carto_key": CARTO_KEY or None}
    upcoming = [l for l in legs if l["dep"] > t and l is not leg]
    out["next"] = describe(upcoming[0]) if upcoming else None
    when = leg["dep"] if leg else t
    trip = next((x for x in trips if x[1] >= when), None)      # this trip, or the next one
    out["trip"] = {"start": trip[0].isoformat(), "end": trip[1].isoformat()} if trip and SHOW_TRIP_TIMES else None
    away = next((x for x in trips if x[0] <= t < x[1] + DRIVE_HOME), None)
    out["home_in"] = (round((away[1] + DRIVE_HOME - t).total_seconds() / 60)
                      if away and SHOW_HOME_COUNTDOWN else None)
    if not leg:
        stay = current_stay(stays, t)
        past = [l for l in legs if l["arr"] <= t]
        where = stay["city"] if stay else past[-1]["dest"] if past and upcoming else HOME
        out.update(mode="home" if where == HOME and not stay else "layover", place=point(where))
        if out["mode"] == "layover" and not SHOW_LAYOVER:
            out.update(mode="away", place=None)
            return out
        if out["mode"] == "layover":
            code = out["place"]["code"]
            if SHOW_LOCAL_TIME:
                out["local_tz"] = AIRPORTS[code]["tz"]
            w = state["weather"].get(code, {})
            if SHOW_WEATHER and time.time() - w.get("at", 0) < 3600:
                out["weather"] = {"temp_c": w["temp_c"], "sky": w["sky"]}
        if stay:
            info = {}
            if SHOW_HOTEL:
                info["hotel"] = stay["hotel"]
            spot = state["spots"].get((stay["hotel"], stay["address"]), {}).get("at")
            if SHOW_HOTEL_ZOOM and spot:
                info.update(lat=spot[0], lon=spot[1], radius_km=HOTEL_ZOOM_KM)
            out["stay"] = info or None
        return out

    a, b = point(leg["orig"]), point(leg["dest"])
    A, B = (a["lat"], a["lon"]), (b["lat"], b["lon"])
    live = live_all.get(key(leg))
    total = max((leg["arr"] - leg["dep"]).total_seconds(), 60)
    frac = max(0, min(1, (t - leg["dep"]).total_seconds() / total))
    filed = state["routes"].get(key(leg), {}).get("points")
    path = build_path(A, B, filed)
    eta, pos, source = leg["arr"], None, "schedule"

    if live and (t - live["at"]).total_seconds() < FRESH:
        pos, source = (live["lat"], live["lon"]), "live"
    elif live and not live["ground"]:
        # Signal lost (ocean, Arctic): carry on from the last fix toward the destination
        remaining = max((leg["arr"] - live["at"]).total_seconds(), 60)
        f = max(0, min(1, (t - live["at"]).total_seconds() / remaining))
        last = (live["lat"], live["lon"])
        pos, source = along([last, *path[nearest(path, last) + 1:], B], f), "estimated"
    else:
        pos = along(path, frac)

    if t < leg["dep"] and (source != "live" or live["ground"]):
        phase = "boarding"
    elif source == "live" and live["ground"]:
        near_dest = math.dist(vec(*pos), vec(*B)) < math.dist(vec(*pos), vec(*A))
        phase = "arrived" if near_dest else "taxiing"
    elif source != "live" and t > leg["arr"]:
        phase = "arrived"
    else:
        phase = "in the air"

    out.update(mode="flight", flight={
        **describe(leg), "phase": phase, "source": source, "lat": pos[0], "lon": pos[1],
        "progress": progress(path, pos),
        "minutes_left": max(0, round((eta - t).total_seconds() / 60)),
        "age_s": round((t - live["at"]).total_seconds()) if live and source == "live" else None,
        "type": (live or {}).get("type"),   # ICAO type code, kept through signal gaps
        **{k: (live or {}).get(k) if source == "live" else None for k in ("alt_ft", "speed_kt", "track")},
        "route": [list(p) for p in path], "route_source": "filed" if filed else "direct",
    })
    return out

def describe(l):
    return {"flight": f'AC{l["num"]}', "from": point(l["orig"]), "to": point(l["dest"]),
            "departs": l["dep"].isoformat(), "arrives": l["arr"].isoformat()}

def tiny():
    """Small payload for an ESP32 display."""
    s = status()
    f = s["flight"]
    if s["mode"] == "manual":
        return {"m": "manual", "fl": f["flight"], "o": f["from"] and f["from"]["code"],
                "d": f["to"] and f["to"]["code"], "p": f["progress"], "min": f["minutes_left"],
                "alt": f["alt_ft"], "gs": f["speed_kt"], "lat": f["lat"], "lon": f["lon"],
                "ph": f["phase"], "src": f["source"]}
    if f:
        return {"m": "flight", "fl": f["flight"], "o": f["from"]["code"], "d": f["to"]["code"],
                "p": f["progress"], "min": f["minutes_left"], "alt": f["alt_ft"],
                "gs": f["speed_kt"], "lat": round(f["lat"], 2), "lon": round(f["lon"], 2),
                "ph": f["phase"], "src": f["source"]}
    n = s["next"]
    return {"m": s["mode"], "at": s["place"] and s["place"]["code"],
            "next": n and {"fl": n["flight"], "d": n["to"]["code"], "dep": n["departs"]}}

def refresh_calendar():
    ics = fetch(ICS_URL)
    legs = parse_legs(ics)
    stays, trips = parse_stays(ics, legs), parse_trips(ics)
    with lock:
        state.update(legs=legs, stays=stays, trips=trips, cal_ok=now().isoformat())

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
                leg_route(leg)
                track_leg(leg)
        except Exception as e:
            print("tracking error:", e, flush=True)
        locate_hotel()
        refresh_weather()
        track_manual()
        time.sleep(20)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        kind = None
        if path == "/icon.png":
            with open(os.path.join(os.path.dirname(__file__), "static", "icon.png"), "rb") as f:
                body, kind = f.read(), "image/png"
        elif path == "/api/status":
            body, kind = json.dumps(status()), "application/json"
        elif path == "/api/tiny":
            body, kind = json.dumps(tiny()), "application/json"
        elif path == "/":
            with open(os.path.join(os.path.dirname(__file__), "static", "index.html")) as f:
                body, kind = f.read(), "text/html; charset=utf-8"
        else:
            return self.send_error(404)
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path != "/api/track":
            return self.send_error(404)
        # JSON only, so another website can't submit this with a plain form
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self.send_error(415)
        code, reply = 200, {"ok": True}
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 1000)))
            if body.get("flight"):
                set_manual(body["flight"], body.get("from", ""), body.get("to", ""))
            else:
                with lock:
                    state["manual"] = None
        except (ValueError, AttributeError) as e:
            code, reply = 400, {"ok": False, "error": str(e)}
        data = json.dumps(reply).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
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
