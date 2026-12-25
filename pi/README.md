# Plug-in gadget (Raspberry Pi)

**Warning: the Raspberry Pi version has not been tested on real hardware. Use it at your own risk.**

A Pi that runs the whole tracker by itself. No Unraid, no other computer.

## Hardware
- Raspberry Pi with Wi-Fi. A Pi 3, 4 or 5 is the safe choice. A Zero 2 W is cheaper but has
  little memory for drawing the map.
- A screen: any HDMI monitor or TV, or a small HDMI or official ribbon-cable (DSI) touch screen.
  Small screens that wire to the pin header need their own drivers and aren't covered.
- microSD card and power supply.

## Build one
1. Flash Raspberry Pi OS Lite (64-bit) with Raspberry Pi Imager. For building, give it your
   Wi-Fi and turn on SSH in the Imager settings.
2. On the Pi:
   ```
   curl -fsSL https://raw.githubusercontent.com/bossmaster/FlightTracker/main/pi/install.sh | sudo bash
   ```
3. Before handing it to someone else, remove your Wi-Fi so it starts in setup mode:
   `sudo nmcli connection delete <your network>` (this drops SSH), then power it off.

## What the owner does
1. Copy the calendar's secret iCal address on the phone.
2. Plug it in. After about a minute the screen shows a setup Wi-Fi name and password.
3. Join it from the phone and open the address shown.
4. Pick home Wi-Fi, paste the calendar address, save.

To change settings later, open `http://<tracker address>/setup`. It asks for a six-digit
code. On a touch screen or with a mouse, use **Settings code** at the bottom of the map.

Settings, including the calendar address, are stored unencrypted on the SD card.
