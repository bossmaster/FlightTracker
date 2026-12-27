# Family flight tracker

Show your family where you are: a moving map driven by your own work calendar and
community ADS-B data. For pilots and crew who sync their schedule to Google Calendar.

**Unofficial personal project. Not affiliated with or endorsed by any airline.**
Check your company's policies on sharing schedule information before you use it.

## Track any flight
No calendar needed. Flight tracking works with these airlines:

- **Canada:** Air Canada, Air Canada Rouge, Jazz, WestJet, WestJet Encore, Porter, Air Transat,
  Flair, PAL Airlines, Canadian North, Air North
- **United States:** American, Delta, United, Southwest, Alaska, JetBlue, Frontier, Allegiant,
  Hawaiian, Sun Country, Breeze, Avelo, SkyWest, Republic, Envoy, Endeavor Air, Horizon Air, PSA,
  Piedmont, Mesa, GoJet, FedEx, UPS
- **Elsewhere:** British Airways, Lufthansa, Air France, ANA, Japan Airlines

For any other airline, type its three-letter ICAO code and the number. A flight sold under one
airline's number but flown by a partner may only be found under the partner's code.

Press **Track a flight** and enter a flight number with its airline code, such as `BA85`. From and To are optional; if left
blank they come from a community database ([adsbdb](https://www.adsbdb.com)) that can be out of
date. Positions come from the free feed. It replaces the screen for everyone, and ends after 12 hours or
when you press **Back to my schedule**.

## Your own schedule (calendar)
If you give it access to your Google Calendar, your own flights are tracked automatically.
Events are read as flights when the title looks like `YVR  3 NRT`.
If yours look different, change `LEG` in `app.py`, and leave names and personal
details out of any bug report. Scheduled flights are looked up under one airline's
callsigns; for a different airline, also change `callsigns()` in `app.py`.

## Layovers and trips
| Setting | Shows | Default |
|---|---|---|
| `SHOW_LAYOVER` | The city between flights | false |
| `SHOW_HOTEL` | The hotel's name | false |
| `SHOW_HOTEL_ZOOM` | The map zoomed in to about 15 km around the hotel | false |
| `SHOW_TRIP_TIMES` | When the trip starts and ends | false |
| `SHOW_WEATHER` | Weather in the layover city (needs the city on) | false |
| `SHOW_LOCAL_TIME` | The time in the layover city (needs the city on) | false |
| `SHOW_HOME_COUNTDOWN` | Countdown to getting home: trip end plus `DRIVE_HOME_MINUTES` (2 hours = 120; default 0) | false |

Everything here is off until you turn it on. Set each to `true` or `false`, then restart. `HOTEL_ZOOM_KM` (default 15) sets how far
around the hotel the zoomed map reaches. The Pi gadget has tick boxes on its setup page. On an
Unraid install made before these existed, run the install line under **Unraid** again: it adds
the missing fields to your template and keeps your values. Then edit the container and press Apply.
Hotels are read from events titled like `Some Hotel (24:45)`, and trips from titles like `T1234`.
Hotel zoom sends the hotel's address (and, if that isn't found, its name) to
OpenStreetMap's [Nominatim](https://operations.osmfoundation.org/policies/nominatim/) service,
and shows everyone viewing the map where the hotel is, even with the name off. It needs the
layover city on.
With the layover city off, the next-flight line still shows where that flight goes.

To preview a layover, set `FAKE_NOW` to a date such as `2027-01-06T15:00:00Z`. Everyone sees
the preview until you clear it.

## What you need
- Your schedule syncing to a Google Calendar
- Any always-on computer with Docker: Raspberry Pi, Unraid, NAS, mini PC

## Setup
1. In Google Calendar on a computer: Settings > your schedule calendar >
   Integrate calendar > copy the **Secret address in iCal format**.
2. Download this project (Code > Download ZIP, or `git clone`).
3. `cp .env.example .env`, then fill in the address, your display name and your base.
4. `docker compose up -d --build`
5. Open `http://<computer-ip>:8099`.

Without Docker: `pip install -r requirements.txt`, set the same values as environment
variables, then `python app.py`.

For a wall screen, point any browser in kiosk mode at that address.

## Plug-in gadget (Raspberry Pi)
**Warning: the Raspberry Pi version has not been tested on real hardware. Use it at your own risk.**

Runs on its own with a screen and is set up from a phone. See [pi/README.md](pi/README.md).

## ESP32 desk display (untested)
A 0.96 inch OLED screen that reads from your tracker: see [esp32/README.md](esp32/README.md).

## Unraid
Paste one line into the Unraid terminal (the `>_` icon, top right):

```
curl -fsSL https://raw.githubusercontent.com/bossmaster/FlightTracker/main/unraid/get.sh | bash
```

Then: Docker tab > **Add Container** > **Template** > `flight-tracker`, paste your calendar
address, set your name and base, then **Apply**.

To update, click **Check for Updates** on the Docker tab, then update `flight-tracker`.

## Dark map (optional)
Get a free key at [carto.com/basemaps/apikey](https://carto.com/basemaps/apikey) and set `CARTO_KEY`
to use CARTO Dark Matter. Without a key the map is OpenStreetMap, darkened. Use your own key and
never commit it. Your browser sends it with each map tile, so anyone who can open the page can see it.

## Position feeds
| Feed | Cost | Setting |
|---|---|---|
| adsb.lol | Free, no key, always tried first | none |
| Flightradar24 API | Paid subscription | `FR24_TOKEN` |
| FlightAware AeroAPI | Per request, with a monthly free allowance | `FLIGHTAWARE_KEY` |

Add either key, both or neither. Paid feeds are asked only while a flight is scheduled to be
airborne and adsb.lol has lost it, at most every 5 minutes and 100 requests a day by default.
`PAID_ORDER` sets which is tried first. The limit resets if the app restarts, so also watch
usage in your provider account. Each pilot needs their own key: never share or commit it,
and check the provider's terms for your plan.

With a FlightAware key, the map also draws the **filed flight plan** instead of a straight
great-circle line, including for flights you add with Track a flight. That costs two requests
per flight (about 1.5 US cents at current list prices), counted against the daily limit.

A key does not guarantee ocean coverage. That depends on the plan's data sources.

## Endpoints
- `/` map page
- `/api/status` full JSON
- `/api/tiny` small JSON for an ESP32 display

## Keep it private
- Never commit `.env` or post your iCal address. Anyone who has it can read your whole calendar.
- The app has no login. Do not port-forward it. Use a VPN, or a tunnel with an email
  login in front (for example Cloudflare Access).
- Crew names and hotel addresses are never served. The hotel's name and map position are served only if you turn them on.

## Limits
- Coverage has gaps over oceans and the far north. The map shows an estimate and says so.
- Delays show only once the aircraft is heard. Arrival times are the scheduled ones.
- Position data: [adsb.lol](https://adsb.lol). Set `ADSB_BASE` to use another v2-compatible feed.
- Weather: [Open-Meteo](https://open-meteo.com), free for non-commercial use.
- Map: © OpenStreetMap contributors, plus © CARTO with a CARTO key. Follow their usage terms.

## Tests
`python test.py` uses a made-up schedule and no network.
