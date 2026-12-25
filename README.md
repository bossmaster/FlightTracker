# Family flight tracker

Show your family where you are: a moving map driven by your own work calendar and
community ADS-B data. Built for Air Canada pilots who sync their schedule to Google Calendar.

**Unofficial personal project. Not affiliated with or endorsed by Air Canada.**
Check your company's policies on sharing schedule information before you use it.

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

## Endpoints
- `/` map page
- `/api/status` full JSON
- `/api/tiny` small JSON for an ESP32 display

## Keep it private
- Never commit `.env` or post your iCal address. Anyone who has it can read your whole calendar.
- The app has no login. Do not port-forward it. Use a VPN, or a tunnel with an email
  login in front (for example Cloudflare Access).
- Only flight numbers, airports and times are kept. Crew names and hotels are never served.

## Calendar format
Events are read as flights when the title looks like `YVR  3 NRT` or `YYC  AC200 YVR`.
If yours look different, change `LEG` in `app.py`, and leave names and personal
details out of any bug report.

## Limits
- Coverage has gaps over oceans and the far north. The map shows an estimate and says so.
- Delays show only once the aircraft is heard. Arrival times are the scheduled ones.
- Position data: [adsb.lol](https://adsb.lol). Set `ADSB_BASE` to use another v2-compatible feed.
- Map: © OpenStreetMap contributors. Follow their tile usage policy.

## Tests
`python test.py` uses a made-up schedule and no network.
