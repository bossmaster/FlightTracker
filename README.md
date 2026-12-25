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
date. It uses the free feed only, replaces the screen for everyone, and ends after 12 hours or
when you press **Back to my schedule**.

## Your own schedule (calendar)
If you give it access to your Google Calendar, your own flights are tracked automatically.
Events are read as flights when the title looks like `YVR  3 NRT`.
If yours look different, change `LEG` in `app.py`, and leave names and personal
details out of any bug report. Scheduled flights are looked up under one airline's
callsigns; for a different airline, also change `callsigns()` in `app.py`.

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

## Unraid (private template)
Paste one line into the Unraid terminal (the `>_` icon, top right).

While this repository is private, first make a GitHub token: Settings > Developer settings >
Fine-grained tokens, only this repository, **Contents: Read-only**. The line asks for it.

```
read -rsp "GitHub token: " T; echo; curl -fsSL -H "Authorization: Bearer $T" -H "Accept: application/vnd.github.raw" https://api.github.com/repos/bossmaster/FlightTracker/contents/unraid/get.sh | GH_TOKEN="$T" bash
```

Once the repository is public, no token is needed:

```
curl -fsSL https://raw.githubusercontent.com/bossmaster/FlightTracker/main/unraid/get.sh | bash
```

First time: Docker tab > **Add Container** > **Template** > `flight-tracker`, paste your calendar
address, set your name and base, then **Apply**.

To update, paste the same line again, then edit the container and hit **Apply**.
The image exists only on your server, so don't use Unraid's update button for it.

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

A key does not guarantee ocean coverage. That depends on the plan's data sources.

## Endpoints
- `/` map page
- `/api/status` full JSON
- `/api/tiny` small JSON for an ESP32 display

## Keep it private
- Never commit `.env` or post your iCal address. Anyone who has it can read your whole calendar.
- The app has no login. Do not port-forward it. Use a VPN, or a tunnel with an email
  login in front (for example Cloudflare Access).
- Only flight numbers, airports and times are kept. Crew names and hotels are never served.

## Limits
- Coverage has gaps over oceans and the far north. The map shows an estimate and says so.
- Delays show only once the aircraft is heard. Arrival times are the scheduled ones.
- Position data: [adsb.lol](https://adsb.lol). Set `ADSB_BASE` to use another v2-compatible feed.
- Map: © OpenStreetMap contributors. Follow their tile usage policy.

## Tests
`python test.py` uses a made-up schedule and no network.
