#!/bin/bash
# Turns a fresh Raspberry Pi OS (Lite, 64-bit) into a plug-in flight tracker. Run with sudo.
# Run it again to update; settings are kept.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }
command -v nmcli >/dev/null || { echo "This needs Raspberry Pi OS with NetworkManager."; exit 1; }
DIR=/opt/flight-tracker
echo "Warning: this Raspberry Pi installer has not been tested on real hardware. Use it at your own risk."

apt-get update
apt-get install -y git python3-venv cage dnsmasq-base
apt-get install -y chromium || apt-get install -y chromium-browser

if [ -d "$DIR/.git" ]; then
  git -C "$DIR" pull --ff-only
else
  git clone --depth 1 https://github.com/bossmaster/FlightTracker.git "$DIR"
fi
python3 -m venv "$DIR/venv"
"$DIR/venv/bin/pip" install -r "$DIR/requirements.txt"

id flighttracker >/dev/null 2>&1 || useradd --system --no-create-home flighttracker
id ftscreen >/dev/null 2>&1 || useradd --create-home --groups video,input,render ftscreen

# Let the tracker (and nothing else new) manage Wi-Fi
cat > /etc/polkit-1/rules.d/50-flight-tracker.rules <<'R'
polkit.addRule(function(action, subject) {
  if (action.id.indexOf("org.freedesktop.NetworkManager.") == 0 && subject.user == "flighttracker") {
    return polkit.Result.YES;
  }
});
R
# On the setup hotspot every name points at the tracker, so phones open the setup page
mkdir -p /etc/NetworkManager/dnsmasq-shared.d
echo "address=/#/10.42.0.1" > /etc/NetworkManager/dnsmasq-shared.d/flight-tracker.conf

cp "$DIR/pi/flight-tracker.service" "$DIR/pi/flight-screen.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable flight-tracker flight-screen
systemctl restart flight-tracker flight-screen
echo "Done. Follow the instructions on the screen."
