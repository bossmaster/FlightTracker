#!/bin/bash
# Downloads the latest code from GitHub onto Unraid, then builds it. Set GH_TOKEN while the repo is private.
main() {
  set -eo pipefail
  REPO="${REPO:-bossmaster/FlightTracker}"
  SRC="${SRC_DIR:-/mnt/user/appdata/flight-tracker-src}"
  AUTH=()
  [ -n "$GH_TOKEN" ] && AUTH=(-H "Authorization: Bearer $GH_TOKEN")
  TMP=$(mktemp)
  trap 'rm -f "$TMP"' EXIT
  curl -fsSL "${AUTH[@]}" "https://api.github.com/repos/$REPO/tarball/main" -o "$TMP"
  mkdir -p "$SRC"
  tar -xzf "$TMP" -C "$SRC" --strip-components=1
  bash "$SRC/unraid/install.sh"
}
main "$@"
