#!/usr/bin/env bash
# Starts viana-ha. The daemon creates an identity on Panasonic's cloud when none exists,
# so refuse to start without one unless the user turned on create_identity.
set -euo pipefail

CFG_DIR=/config
ID_DIR="$CFG_DIR/identity"
CFG="$CFG_DIR/config.toml"
DISCOVERY=/homeassistant/.viana-ha-discovery.json

log() { echo "[run.sh] $*"; }

mkdir -p "$ID_DIR"
chmod 700 "$ID_DIR"
create=$(jq -r '.create_identity // false' /data/options.json 2>/dev/null || echo false)
missing=
for f in kiki.dat kiki.disp_id kiki.synthetic_mac; do
  [ -s "$ID_DIR/$f" ] || missing="$missing $f"
done
if [ -n "$missing" ]; then
  if [ "$create" != "true" ]; then
    log "no identity in $ID_DIR (missing:$missing)"
    log "turn on create_identity in the add-on options to have one created on Panasonic's cloud when you pair"
    exit 1
  fi
  log "create_identity is on: a new identity will be created when you pair"
fi
if [ ! -s "$ID_DIR/ca.pem" ]; then
  cp /opt/viana-ha/assets/panasonic-ca.pem "$ID_DIR/ca.pem"
fi

if [ ! -s "$CFG" ]; then
  token=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
  cat > "$CFG" <<TOML
[identity]
kiki_path = "$ID_DIR/kiki.dat"
ca_cert_path = "$ID_DIR/ca.pem"

[server]
listen = "127.0.0.1:7878"
auth_token = "$token"
TOML
  chmod 600 "$CFG"
  log "wrote initial $CFG"
fi

token=$(sed -n 's/^auth_token *= *"\(.*\)"/\1/p' "$CFG" | head -1)
if [ -z "$token" ]; then
  log "auth_token not found in $CFG"
  exit 1
fi
if [ -d /homeassistant ]; then
  printf '{"daemon_url": "http://127.0.0.1:7878", "auth_token": "%s"}\n' "$token" > "$DISCOVERY"
  chmod 600 "$DISCOVERY"
fi

if [ "$(jq -r '.record_rings // false' /data/options.json 2>/dev/null)" = "true" ]; then
  export VIANA_RECORD_DIR=/media/doorphone
  VIANA_RECORD_KEEP=$(jq -r '.record_keep // 30' /data/options.json)
  export VIANA_RECORD_KEEP
  log "recording rings to $VIANA_RECORD_DIR (newest $VIANA_RECORD_KEEP)"
fi

export RUST_LOG="${RUST_LOG:-info}"
exec /opt/viana-ha/bin/viana-ha --config-path "$CFG"
