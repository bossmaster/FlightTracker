import json, app
from datetime import timedelta
ICS = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:test
BEGIN:VEVENT
UID:1
SUMMARY:YVR  3 NRT
DTSTART:20300105T174000Z
DTEND:20300106T073000Z
END:VEVENT
BEGIN:VEVENT
UID:2
SUMMARY:NRT  4 YVR
DTSTART:20300107T094500Z
DTEND:20300107T220000Z
END:VEVENT
BEGIN:VEVENT
UID:3
SUMMARY:YYC  AC200 YVR
DTSTART:20300105T013500Z
DTEND:20300105T030000Z
END:VEVENT
BEGIN:VEVENT
UID:4
SUMMARY:Pickup
DTSTART:20300105T161000Z
DTEND:20300105T161000Z
END:VEVENT
END:VCALENDAR
"""
assert not (app.SHOW_LAYOVER or app.SHOW_HOTEL or app.SHOW_HOTEL_ZOOM or app.SHOW_TRIP_TIMES)
app.SHOW_LAYOVER = app.SHOW_TRIP_TIMES = True
app.state["legs"] = app.parse_legs(ICS)
assert [l["num"] for l in app.state["legs"]] == ["200", "3", "4"]
def at(s):
    app.FAKE_NOW = s
    r = app.status(); f = r["flight"]
    print(s, r["mode"], f and (f["flight"], f["phase"], f["source"], f["progress"]) or r["place"]["code"])
    return r
assert at("2030-01-04T12:00:00Z")["mode"] == "home"
assert at("2030-01-05T02:00:00Z")["flight"]["flight"] == "AC200"
assert at("2030-01-05T10:00:00Z")["mode"] == "layover"
assert at("2030-01-05T17:20:00Z")["flight"]["phase"] == "boarding"
assert at("2030-01-06T00:00:00Z")["flight"]["source"] == "schedule"
# mocked live fix, then signal loss
app.FAKE_NOW = "2030-01-05T22:00:00Z"
app.fetch = lambda url: json.dumps({"ac": [{"lat": 70.0, "lon": -120.0, "alt_baro": 35000, "gs": 480, "track": 290, "seen_pos": 1}]}).encode()
leg = app.state["legs"][1]
app.state["live"][app.key(leg)] = app.lookup(leg)
assert at("2030-01-05T22:01:00Z")["flight"]["source"] == "live"
assert at("2030-01-05T23:30:00Z")["flight"]["source"] == "estimated"
assert at("2030-01-06T12:00:00Z")["place"]["code"] == "NRT"
assert len(json.dumps(app.tiny())) < 300
# paid fallback, mocked
from datetime import datetime
calls = []
def fake(url, headers=None):
    calls.append(url)
    stamp = app.now().isoformat()
    if "adsb" in url: return b'{"ac": []}'
    if "flightradar24" in url:
        assert headers["Authorization"] == "Bearer t1"
        return json.dumps({"data": []}).encode()
    assert headers["x-apikey"] == "k2"
    if url.endswith("/position"):
        return json.dumps({"last_position": {"latitude": 60, "longitude": -170, "altitude": 370,
                                             "groundspeed": 470, "heading": 280, "timestamp": stamp}}).encode()
    return json.dumps({"flights": [{"fa_flight_id": "X-1", "scheduled_out": "2030-01-05T17:40:00Z",
                                    "origin": {"code_iata": "YVR"}}]}).encode()
app.fetch, app.FR24_TOKEN, app.FA_KEY = fake, "t1", "k2"
app.state["live"].clear()
app.FAKE_NOW = "2030-01-05T23:00:00Z"
app.track_leg(leg)
assert app.state["live"][app.key(leg)]["alt_ft"] == 37000 and len(calls) == 4
assert at("2030-01-05T23:01:00Z")["flight"]["source"] == "live"
calls.clear(); app.track_leg(leg)
assert len(calls) == 1          # fresh fix: free feed only
app.FAKE_NOW = "2030-01-05T23:20:00Z"; app.paid["last"] = 0; app.PAID_DAILY_LIMIT = app.paid["used"]
calls.clear(); app.track_leg(leg)
assert len(calls) == 1          # daily limit blocks paid requests
# manual tracking
assert app.parse_flight("ac 32") == ("AC32", "ACA32")
for typed, call in [("DL100", "DAL100"), ("AA100", "AAL100"), ("UA100", "UAL100"), ("WS100", "WJA100"),
                    ("PD100", "POE100"), ("B6100", "JBU100"), ("F8100", "FLE100"), ("9E100", "EDV100")]:
    assert app.parse_flight(typed) == (typed, call)
def feed(url, headers=None):
    if "adsbdb" in url:
        return json.dumps({"response": {"flightroute": {"origin": {"iata_code": "YYZ"},
                                                        "destination": {"iata_code": "DEL"}}}}).encode()
    return json.dumps({"ac": [{"lat": 60.0, "lon": -20.0, "alt_baro": 37000, "gs": 500, "track": 60}]}).encode()
app.fetch = feed
app.set_manual("AC42")
r = app.status()
assert r["mode"] == "manual" and r["flight"]["to"]["code"] == "DEL" and r["flight"]["minutes_left"] > 0
assert app.tiny()["m"] == "manual"
try:
    app.set_manual("hello")
    raise SystemExit("bad input accepted")
except ValueError:
    pass
# filed route from FlightAware
def fa(url, headers=None):
    if url.endswith("/route"):
        return json.dumps({"fixes": [{"name": "A", "latitude": 65, "longitude": -60},
                                     {"name": "B", "latitude": None, "longitude": None},
                                     {"name": "C", "latitude": 55, "longitude": 40}]}).encode()
    if "aeroapi" in url:
        return json.dumps({"flights": [{"fa_flight_id": "M-1", "actual_off": "x", "origin": {"code_iata": "YYZ"},
                                        "destination": {"code_iata": "DEL"}}]}).encode()
    return feed(url)
app.fetch, app.FA_KEY, app.PAID_DAILY_LIMIT = fa, "k2", 1000
app.set_manual("AC43")
r = app.status()["flight"]
assert r["route_source"] == "filed" and 150 < len(r["route"]) < 260 and 0 < r["progress"] < 1
assert min(abs(p[0] - 65) + abs(p[1] + 60) for p in r["route"]) < 1
used = app.paid["used"]; app.track_manual()
assert app.paid["used"] == used          # cached, not billed again
app.FA_KEY = ""
app.FAKE_NOW = "2030-01-07T00:00:00Z"
assert app.status()["mode"] != "manual"   # expires
# hotels, trips and their on/off settings (all made up)
def ev(title, start, end):
    return f"BEGIN:VEVENT\nUID:{title}{start}\nSUMMARY:{title}\nDTSTART:{start}\nDTEND:{end}\nLOCATION:1 Secret Road\nEND:VEVENT\n".encode()
extra = (ev("Example Hotel (24:45)", "20300106T074500Z", "20300107T083000Z")
         + ev("T1234 (Layovers: NRT)", "20300105T164000Z", "20300107T221500Z"))
full = ICS.replace(b"END:VCALENDAR", extra + b"END:VCALENDAR")
app.state.update(manual=None, live={}, routes={})
app.fetch = lambda url: full
app.refresh_calendar()
app.FAKE_NOW = "2030-01-06T12:00:00Z"
r = app.status()
assert r["mode"] == "layover" and r["place"]["code"] == "NRT"
assert r["stay"] is None
assert r["trip"]["end"] == "2030-01-07T22:15:00+00:00"
assert "Example Hotel" not in json.dumps(r) and "Secret Road" not in json.dumps(r)
asked = []
def places(url, headers=None):
    asked.append(url)
    return b'[{"lat": "35.77", "lon": "140.38"}]'
app.time.sleep = lambda s: None
app.fetch = places
app.locate_hotel()
assert not asked and "lat" not in (app.status()["stay"] or {})       # off: nothing is sent
app.SHOW_HOTEL_ZOOM = True
app.locate_hotel(); app.locate_hotel()
assert len(asked) == 1 and "Secret+Road" in asked[0]           # looked up once
assert app.status()["stay"]["lat"] == 35.77 and app.status()["stay"]["radius_km"] == 15
assert [app.zoom_km(v) for v in ("2", "", "far", "9999")] == [2, 15, 15, 200]
app.state["spots"].clear()
app.fetch = lambda url, headers=None: b'[{"lat": "48.8", "lon": "2.3"}]'
app.locate_hotel()
assert "lat" not in (app.status()["stay"] or {})                       # wrong part of the world
# address and full name unknown: the shortened name finds it
app.state["spots"].clear()
app.state["stays"][0]["hotel"] = "Example Airport Hote"
asked.clear()
def only_short(url, headers=None):
    asked.append(url)
    return b'[{"lat": "35.77", "lon": "140.38"}]' if url.split("q=")[1].startswith("Example+Airport&") else b"[]"
app.fetch = only_short
app.locate_hotel()
assert len(asked) == 3 and app.status()["stay"]["lat"] == 35.77
app.state["stays"][0]["hotel"] = "Example Hotel"
app.SHOW_HOTEL_ZOOM = False
app.SHOW_HOTEL = True
assert app.status()["stay"]["hotel"] == "Example Hotel" and "Secret Road" not in json.dumps(app.status())
app.SHOW_TRIP_TIMES = False
r = app.status()
assert r["stay"] == {"hotel": "Example Hotel"} and r["trip"] is None
app.SHOW_LAYOVER = False
r = app.status()
assert r["mode"] == "away" and r["place"] is None and "stay" not in r
assert app.tiny()["m"] == "away" and app.tiny()["at"] is None
app.FAKE_NOW = "2030-01-05"
assert app.now().tzinfo
app.FAKE_NOW = "tomorrow"
assert app.now().year < 2030
# weather, local time and countdown
app.SHOW_LAYOVER, app.SHOW_WEATHER, app.SHOW_LOCAL_TIME, app.SHOW_HOME_COUNTDOWN = True, False, False, False
assert [app.drive_time(v).total_seconds() / 60 for v in ("120", "", "soon", "-5", None)] == [120, 0, 0, 0, 0]
app.FAKE_NOW = "2030-01-06T12:00:00Z"
app.SHOW_HOME_COUNTDOWN = True
assert app.status()["home_in"] == 34 * 60 + 15              # no drive set: the trip's end
app.DRIVE_HOME = app.drive_time("120")
app.SHOW_HOME_COUNTDOWN = False
r = app.status()
assert r["mode"] == "layover" and r["home_in"] is None and "weather" not in r and "local_tz" not in r
asked.clear()
def sky(url, headers=None):
    asked.append(url)
    return b'{"current": {"temperature_2m": -3.4, "weather_code": 73}}'
app.fetch = sky
app.refresh_weather()
assert not asked
app.SHOW_WEATHER = app.SHOW_LOCAL_TIME = app.SHOW_HOME_COUNTDOWN = True
app.refresh_weather(); app.refresh_weather()
r = app.status()
assert len(asked) == 1 and r["weather"] == {"temp_c": -3, "sky": "Snow"} and r["local_tz"] == "Asia/Tokyo"
assert r["home_in"] == 36 * 60 + 15                          # trip ends 7th 22:15, plus the drive
app.FAKE_NOW = "2030-01-07T23:00:00Z"
assert app.status()["home_in"] == 75                          # landed, still driving
app.FAKE_NOW = "2030-01-08T01:00:00Z"
assert app.status()["home_in"] is None
print("all passed")
