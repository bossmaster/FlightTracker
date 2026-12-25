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
print("all passed")
