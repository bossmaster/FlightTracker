#!/bin/bash
# Pulls the published image and adds a template to this Unraid server.
set -e
cd "$(dirname "$0")/.."
DIR=/boot/config/plugins/dockerMan/templates-user
OUT="$DIR/my-flight-tracker.xml"
[ -d "$DIR" ] || { echo "Run this in the Unraid terminal."; exit 1; }
docker pull ghcr.io/bossmaster/flighttracker:latest
if [ -e "$OUT" ]; then
  # Full paths, and no php.ini prepend file: Unraid's PHP may not stay in this folder
  php -d auto_prepend_file= "$PWD/unraid/merge.php" "$PWD/unraid/flight-tracker.xml" "$OUT"
  echo "Your settings were kept. In the Docker tab: Edit flight-tracker, set Repository to ghcr.io/bossmaster/flighttracker:latest, then Apply."
else
  IP=$(ip route get 1.1.1.1 | awk '{for(i=1;i<NF;i++) if($i=="src") print $(i+1)}')
  sed "s/SERVER_IP/$IP/" unraid/flight-tracker.xml > "$OUT"
  echo "Done. Docker tab > Add Container > Template: flight-tracker."
fi
