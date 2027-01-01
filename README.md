# Panasonic Doorphone Connect for Home Assistant (unofficial)

**English** | [日本語](README.ja.md)

[![Validate](https://github.com/wakimichidev/panasonic-doorphone-connect/actions/workflows/validate.yml/badge.svg)](https://github.com/wakimichidev/panasonic-doorphone-connect/actions/workflows/validate.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz/)
[![npm](https://img.shields.io/npm/v/scrypted-panasonic-doorphone?label=Scrypted%20plugin)](https://www.npmjs.com/package/scrypted-panasonic-doorphone)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Use a Panasonic video intercom that supports the **Doorphone Connect** (ドアホンコネクト) phone app in Home Assistant, and in the Apple Home app through Scrypted. Home Assistant registers with the base as one more smartphone; no wiring is needed.

> [!WARNING]
> **Unofficial.** Not made, endorsed or supported by Panasonic, and provided without warranty. It uses Panasonic's cloud the way the phone app does. Panasonic can change or block that at any time, and using it may be against the terms of the service. Use it only with your own doorphone, at your own risk.

## Features

- 🔔 Ring as a doorbell `binary_sensor`
- 📹 Live video from the door, also while it rings, **without answering**: the base and the other handsets keep ringing
- 🗣️ Answer and talk from an intercom card in a browser or the Home Assistant app
- 🎞️ Optional: save the video of each ring to Home Assistant's media folder
- 🏠 HomeKit doorbell with video and two-way audio, through a [Scrypted plugin](https://www.npmjs.com/package/scrypted-panasonic-doorphone)

There is **no unlock function**. Arm mode, window sensors, sensor cameras and delivery boxes are not supported. For the arm mode and window sensors, see the separate project [iot-develop-ja/panasonic-doorphone](https://github.com/iot-develop-ja/panasonic-doorphone).

![Overview: door station, base, app, integration and card, media, Scrypted](https://raw.githubusercontent.com/wakimichidev/panasonic-doorphone-connect/main/docs/images/overview.png)

## Supported models

| Model | State |
|---|---|
| VL-SWH705KS | Tested with this fork |
| VL-MWD505, VL-MWH710 | Reported to work with the upstream project |
| Other models for the "Doorphone Connect" app | May work. Please report the result in an issue |
| Models for the "Doorphone Connect **S**" app | Work differently; not expected to work |

## Requirements

- Home Assistant 2026.12 or later, with apps (add-ons), for example Home Assistant OS
- The base and Home Assistant on the same subnet, and an internet connection
- For HomeKit: Scrypted on the same machine, with host networking

## Installation

You need **two parts from this repository**: the app that talks to the base, and the integration.

### 1. The app

[![Add the app repository](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fwakimichidev%2Fpanasonic-doorphone-connect)

1. Press the button, or add `https://github.com/wakimichidev/panasonic-doorphone-connect` to the repositories of the app store.
2. Install **Panasonic Doorphone Bridge (unofficial)**. It is built on your machine, so it takes a while.
3. In the app's configuration, turn on `create_identity`. When you register, one device identity is requested from Panasonic's cloud, as the phone app does. It is off by default, and the app does not start without an identity.
4. Start the app.

### 2. The integration

[![Open the integration in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=wakimichidev&repository=panasonic-doorphone-connect&category=integration)

1. Press the button, or search HACS for **Panasonic Doorphone Connect (unofficial)**. If the search does not find it, add `https://github.com/wakimichidev/panasonic-doorphone-connect` under HACS → ⋮ (top-right) → **Custom repositories** with type **Integration**.
2. Download it and restart Home Assistant. Without HACS, copy `custom_components/panasonic_doorphone_connect` into your `custom_components` folder.
3. Add **Doorphone Connect (Unofficial)** under Settings → Devices & services. Leave the login password empty first.
4. Open the smartphone registration screen on the base, then press Submit.
5. When it is registered, **restart the app**.

VL-SWH705KS registers without a password. If yours refuses, enter the login password that was made up in the phone app; it is not in the settings of the base.

### 3. The card

The card comes with the integration. Add it to a dashboard:

```yaml
type: custom:doorphone-card
title: Front door
```

With two or three door stations, list their names in the order of their numbers, or give the count, such as `doors: 3`:

```yaml
type: custom:doorphone-card
doors: [Camera A, Camera B]
```

A ring always shows the station that rang. The texts on the card are in Japanese. A setup with a single station has not been tested on real hardware.

The microphone works only over https or in the Home Assistant app.

### 4. HomeKit (optional)

1. In Scrypted, open Plugins → Install Plugin and install `scrypted-panasonic-doorphone`.
2. In the Scrypted settings, enter the IP address of the machine under **Scrypted Server Addresses**.
3. Enter the token in the plugin's settings. To see it, run `cat /homeassistant/.viana-ha-discovery.json` in a terminal app and take `auth_token`. Keep it secret: it gives access to the camera and the intercom.
4. Turn on the HomeKit extension and turn **Rebroadcast off**.
5. Set it up as a standalone accessory and scan the code with the Home app.

Opening the picture in the Home app does not answer. The call is answered when your voice reaches the microphone.

## Saving the video of rings

Turn on `record_rings` in the app's configuration. The picture from the ring until someone answers or the ring ends is saved as MP4 and JPEG in the `doorphone` folder of the media browser, without sound. The newest 30 are kept (`record_keep`). A ring that arrives while you are watching a camera is not saved.

## Limits

- The base connects one camera at a time.
- For one minute after a ring, only the ring itself can be watched, so that a call answered on the base is not cut.
- A ring ends after about 30 seconds if nobody answers (VL-SWH705KS).
- Without Panasonic's cloud, neither rings nor video work.

## Troubleshooting

| Problem | What to check |
|---|---|
| The app stops at once | The log says `no identity in …`: turn on `create_identity` |
| The integration says the app was not found | Start the app first |
| The base does not answer | Power, network, and that the base is on the same subnet as Home Assistant |
| Registration fails | Keep the registration screen open while you press Submit. Delete a half-finished entry from the smartphone list on the base. Do not guess passwords: the base may refuse registration for a while |
| Registered, but no ring and no video | Restart the app |
| The card is not found | Reload the browser, or quit and reopen the Home Assistant app |
| HomeKit notifies but shows no video | Check **Scrypted Server Addresses** |

## More

- [Automation examples](custom_components/panasonic_doorphone_connect/AUTOMATIONS.md)
- [Running the daemon without the app, and the layout of this repository](docs/MANUAL.md)
- [Protocol notes](docs/PROTOCOL.md)

## Security

`kiki.dat`, `config.toml` and `.viana-ha-discovery.json` hold secrets of your device. Do not share or commit them. The media on your LAN is only obscured with XOR, not encrypted. The API listens on `127.0.0.1` only.

## Credits

This is a fork of [jethac/panasonic-doorphone-connect](https://github.com/jethac/panasonic-doorphone-connect). The protocol work and most of the daemon are theirs. This fork adds the app, the card, the HomeKit plugin, recording, registration without a password, and watching a ring without answering it.

## License

[MIT](LICENSE). Panasonic, Doorphone Connect, Home Assistant and HomeKit are trademarks of their owners. This project is not affiliated with them.
