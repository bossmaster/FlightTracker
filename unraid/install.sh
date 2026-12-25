#!/bin/bash
# Builds the image on this Unraid server and adds a private template. Nothing is published.
set -e
cd "$(dirname "$0")/.."
DIR=/boot/config/plugins/dockerMan/templates-user
OUT="$DIR/my-flight-tracker.xml"
[ -d "$DIR" ] || { echo "Run this in the Unraid terminal."; exit 1; }
docker build -t flight-tracker:latest .
if [ -e "$OUT" ]; then
  echo "Updated. Your settings were kept. In the Docker tab: Edit flight-tracker, then Apply."
else
  IP=$(ip route get 1.1.1.1 | awk '{for(i=1;i<NF;i++) if($i=="src") print $(i+1)}')
  sed "s/SERVER_IP/$IP/" unraid/flight-tracker.xml > "$OUT"
  echo "Done. Docker tab > Add Container > Template: flight-tracker."
fi
