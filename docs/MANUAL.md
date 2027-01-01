# Manual setup and layout

Most of this page comes from the upstream README. With Home Assistant OS, use the app instead: see the [README](../README.md).

## Running the daemon without the app

The base must be on the same LAN. Run the daemon on the Home Assistant host: `127.0.0.1:7878` works if Home Assistant uses `network_mode: host`.

```bash
# 1. Daemon
cp assets/panasonic-ca.pem /opt/viana-ha/identity/ca.pem
cp config.toml.example /opt/viana-ha/config.toml
cargo build --release -p viana-ha
install -m 0755 target/release/viana-ha /opt/viana-ha/bin/viana-ha
# Point the systemd User= at a real account, then:
sudo systemctl enable --now viana-ha

# 2. HA custom component
# Copy custom_components/panasonic_doorphone_connect
# to <config>/custom_components/panasonic_doorphone_connect and restart HA

# 3. Discovery file so Config Flow never asks for a URL or token
# Using auth_token from /opt/viana-ha/config.toml:
# <config>/.viana-ha-discovery.json
# { "daemon_url": "http://127.0.0.1:7878", "auth_token": "<token>" }

# 4. Add “Doorphone Connect (Unofficial)” in HA and open the smartphone
#    registration screen on the base (leave the login password empty first)
```

## How it works

```
[door station] --DECT--> [base] --LAN RTP (PCMA/H.264 with XOR)--> [viana-ha]
                              |                                         |
                              +-- HTTPS/WSS VIANA (Tokyo) <-------------+
                                                                        |
                                                              [Home Assistant]
```

Signaling is cloud; media is LAN. Even on the same Wi-Fi there is no SIP INVITE on UDP/5060. SIP is registration plus a 15-second NOTIFY heartbeat. Media “encryption” is an 8-byte repeating XOR starting after the RTP header; session keys arrive in the connect-kick SDP as `a=key-mgmt:` lines.

See [PROTOCOL.md](PROTOCOL.md) for the protocol notes.

## Layout

| Path | Role |
|---|---|
| `crates/viana-protocol` | Identity mint, kick XML, SIP, SDP, LAN discovery |
| `crates/viana-media` | XOR, RTP, H.264, PCMA, challenge-response |
| `crates/viana-ha` | Long-running daemon: VIANA client + HTTP/SSE on `127.0.0.1:7878` |
| `custom_components/panasonic_doorphone_connect` | Thin Home Assistant custom component |
| `assets/panasonic-ca.pem` | Panasonic CA shipped in the official app, used to verify `*.s2.vianaaws.jp` |
| `deploy/systemd/viana-ha.service` | Example systemd unit |
| `viana_ha` | Home Assistant app (add-on) that runs the daemon |
| `scrypted-plugin` | Scrypted plugin for HomeKit |

## Security notes

The media XOR is not cryptography. Keys rotate per call, but anyone who has the key can unwrap RTP on the wire. This bridge uses the keys of *its own* session. It is not a remote-takeover recipe for someone else's doorphone.

Minting a VIANA identity uses an ecosystem secret that shipped in the official app's native library. If Panasonic rotates it, leftover official clients and this bridge break together.
