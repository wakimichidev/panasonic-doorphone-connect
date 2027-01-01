# Panasonic Doorphone Connect（非公式）

[![Validate](https://github.com/wakimichidev/panasonic-doorphone-connect/actions/workflows/validate.yml/badge.svg)](https://github.com/wakimichidev/panasonic-doorphone-connect/actions/workflows/validate.yml)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories/)
[![npm](https://img.shields.io/npm/v/scrypted-panasonic-doorphone?label=Scrypted%20plugin)](https://www.npmjs.com/package/scrypted-panasonic-doorphone)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

パナソニック「ドアホンコネクト」の非公式 Home Assistant 連携です。公式 Android アプリが引退したあとでも、親機を仮想 Wi-Fi 子機として Home Assistant に載せ、呼び鈴・ライブ映像・通話をスマートホーム側で扱えるようにします。

Unofficial Home Assistant integration for Panasonic Doorphone Connect. After the official Android app was retired, this registers as a virtual Wi-Fi handset so the base can expose ring, live video, and talk-back inside Home Assistant.

**パナソニック公式ではありません。無保証です。壊れること、クラウド側が拒否すること、将来のファームウェアで動かなくなることを想定してください。**

**Not affiliated with Panasonic. Provided as-is. Expect breakage, cloud-side refusal, and firmware drift.**

## この fork について / About this fork

[jethac/panasonic-doorphone-connect](https://github.com/jethac/panasonic-doorphone-connect) の fork です。プロトコルの解析とデーモンの大部分は上流の成果です。この fork は、Home Assistant のアドオン、インターホンのカード、HomeKit 用の Scrypted プラグインを足しています。

This is a fork of [jethac/panasonic-doorphone-connect](https://github.com/jethac/panasonic-doorphone-connect). The protocol work and most of the daemon are theirs. This fork adds a Home Assistant app (add-on), an intercom card, and a Scrypted plugin for HomeKit.

| 足したもの / Added | 内容 / What it does |
|---|---|
| `viana_ha/` | デーモンを動かすアドオン / Runs the daemon as an app |
| `custom_components/` | カード `custom:doorphone-card`、カメラの切り替え、HA の画面からの通話 / Card, door selection, talk from HA |
| `scrypted-plugin/` | HomeKit のドアベルとして出す（映像・呼び鈴・双方向の音声） / HomeKit doorbell with video, ring and two-way audio |
| `crates/` | 着信中の映像を応答せずに見る、応答して話す、子機番号が 1 以外でも映像が出る、ループバックのアドレスを親機に伝えない / Preview while ringing without answering, answer and talk, video on handset numbers other than 1, no loopback address sent to the base |

着信しても自動では応答しません。親機と他の子機はそのまま鳴り続けます。解錠の機能はありません。

A ring is never answered automatically, so the base and the other handsets keep ringing. There is no unlock function.

**確認した機種 / Tested on:** VL-SWH705KS（この fork で確認したのはこの 1 機種だけ / the only model tested with this fork）

この機種では、ログインパスワードなしで登録できました。ほかの機種で試したら、結果を Issue で教えてください。公式アプリが「ドアホンコネクトS」の機種は方式が違うため、対象外の見込みです。

This model registers without the login password. If you try another model, please report the result in an issue. Models that use the "Doorphone Connect S" app work differently and are not expected to work.

**警戒モードと窓センサー / Arm mode and window sensors:** この fork にはありません。使いたい場合は、別の方による [iot-develop-ja/panasonic-doorphone](https://github.com/iot-develop-ja/panasonic-doorphone) を見てください。

Not part of this fork. See [iot-develop-ja/panasonic-doorphone](https://github.com/iot-develop-ja/panasonic-doorphone), a separate project, if you need them.

### アドオンでの入れ方 / Install as an app

[![アドオンのリポジトリを HA に足す / Add the app repository](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fwakimichidev%2Fpanasonic-doorphone-connect)
[![統合を HACS で開く / Open the integration in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=wakimichidev&repository=panasonic-doorphone-connect&category=integration)

左のボタンで手順 1 の、右のボタンで手順 4 の画面が開きます。 / The left button opens step 1, the right one step 4.

1. HA のアドオンストアの「リポジトリ」に `https://github.com/wakimichidev/panasonic-doorphone-connect` を足し、「Panasonic Doorphone Bridge (unofficial)」を入れる。HA の機器の中でビルドするので時間がかかる
2. 端末の身分（`kiki.dat` ほか）が無ければ、アドオンの設定で `create_identity` を有効にする。登録のときに、パナソニックのクラウドへ発行を 1 回要求する。既定は無効で、身分が無ければ起動しない
3. アドオンを起動する
4. HACS の「カスタムリポジトリ」に同じ URL を種類「統合」で足し、「Panasonic Doorphone Connect (unofficial)」をダウンロードして HA を再起動する（HACS を使わないなら `custom_components/panasonic_doorphone_connect` を `<config>/custom_components/` に写す）
5. HA で「Doorphone Connect (Unofficial)」を追加し、親機で「スマートフォンの登録」の画面を出す。ログインパスワードは、まず空欄のまま進める。登録できなければ、スマートフォンのアプリで決めたものを入れる
6. 登録が済んだら、アドオンを再起動する

1. Add `https://github.com/wakimichidev/panasonic-doorphone-connect` to the app store repositories and install "Panasonic Doorphone Bridge (unofficial)". It is built on your HA machine, so it takes a while.
2. If you have no identity files, turn on `create_identity`. One identity is requested from Panasonic's cloud when you pair. It is off by default, and the app refuses to start without an identity.
3. Start the app.
4. In HACS, add the same URL as a custom repository of type "Integration", download "Panasonic Doorphone Connect (unofficial)" and restart HA. Without HACS, copy `custom_components/panasonic_doorphone_connect` to `<config>/custom_components/`.
5. Add "Doorphone Connect (Unofficial)" in HA and open the smartphone registration screen on the base. Leave the login password empty first. If registration fails, enter the one made up in Panasonic's phone app.
6. Restart the app once pairing is done.

### 呼び鈴の録画 / Recording rings

アドオンの設定で `record_rings` を有効にすると、呼び鈴が鳴ってから応答するか鳴り終わるまでの映像を、MP4 と静止画で HA の「メディア」の `doorphone` フォルダに残します。既定は無効です。新しいものから `record_keep` 件（既定 30）を残し、古いものは消します。音声は入りません。カメラを見ている途中に鳴った分は録画されません。

Turn on `record_rings` in the app options to keep the picture from the ring until someone answers or the ring ends, as MP4 and JPEG, in the `doorphone` folder of HA's media. It is off by default. The newest `record_keep` clips (30 by default) are kept. There is no sound, and a ring that arrives while a camera is open is not recorded.

### カード / Card

```yaml
type: custom:doorphone-card
title: ドアホン            # 任意 / optional
doors: [カメラA, カメラB]  # 玄関子機が 2 台以上のときだけ / only with two or three door stations
```

`doors` は玄関子機の台数に合わせます。1 台なら書きません。2 台か 3 台なら、番号の順に名前を並べるか、`doors: 3` のように台数を書きます。呼び鈴の映像は、設定に関係なく、鳴った子機のものが出ます。1 台だけの構成は、実機では確かめていません。

Match `doors` to your door stations. Leave it out for one. For two or three, list their names in the order of their numbers, or give the count, such as `doors: 3`. A ring always shows the station that rang. A setup with a single station has not been tested on real hardware.

マイクは、https で開いた HA か HA のアプリでだけ使えます。親機につなげるカメラは同時に 1 台です。

The microphone needs HA over https or the HA app. The base connects one camera at a time.

### HomeKit

Scrypted を HA と同じホストで、ホストのネットワークで動かしていることが前提です（API は `127.0.0.1:7878` だけで待ちます）。

Scrypted must run on the same host as HA with host networking; the API listens on `127.0.0.1:7878` only.

Scrypted の管理画面でプラグインを追加し、名前に [`scrypted-panasonic-doorphone`](https://www.npmjs.com/package/scrypted-panasonic-doorphone) を入れます。ソースは `scrypted-plugin/` にあります。

In the Scrypted console, install the plugin [`scrypted-panasonic-doorphone`](https://www.npmjs.com/package/scrypted-panasonic-doorphone) by name. Its source is in `scrypted-plugin/`.

プラグインの設定に、アドオンの設定フォルダの `config.toml` にある `auth_token` を入れます。拡張は HomeKit だけを有効にし、Rebroadcast は外します。

Put the `auth_token` from `config.toml` in the app's config folder into the plugin settings. Enable the HomeKit extension only, and turn Rebroadcast off.

---

**ここから下は上流の説明書をもとにしています。「自宅」などは上流の作者のことです。 / The rest is based on the upstream README; the setup described there is the upstream author's.**

## 現状 / Status

上流では作者の VL-MWD505 で稼働中です。誰の環境でもそのまま動くサポート付き製品ではありません（無保証・現状有姿）。2026 年 12 月に長期稼働向けの安定化修正（WSS 再接続時の ELB パーティション再取得、起動時 LAN 探索による親機 DHCP IP 追従、WSS 切断時のモニタ終了処理修正）を反映しました。

Upstream is running against the author's VL-MWD505. It is not a supported drop-in product (provided as-is). Updated in December 2026 with long-running reliability fixes: refreshing the ELB kick WSS partition on reconnect, auto-discovering the base's LAN IP via `tgdect` on startup when its DHCP lease moves, and cleanly tearing down active monitor tasks on WSS disconnect.

## これは何か / What this is

呼び出しボタンを押しても、宅内 LAN に「誰かが来た」という通知は出ません。親機はパナソニックの VIANA クラウド（東京 AWS）へ HTTPS で知らせ、音声と映像は宅内 RTP のまま流れます。A 接点をリレーで拾う必要はありません。ネットワークに載っているなら、ネットワークで完結できます。

The doorbell press does not show up as a LAN notification. The base tells Panasonic's VIANA cloud (Tokyo AWS) over HTTPS; audio and video stay on LAN RTP. You do not need to wire the analog A-contact. If the unit is already on the network, the event can stay on the network.

このリポジトリは、引退した公式アプリがやっていたことを再現します。一度だけ VIANA 上に端末身分を発行し、親機の Wi-Fi 子機スロット（21〜28）へペアし、クラウドのキックチャネルを常時接続したまま、RTP を復号して Home Assistant のカメラと呼び鈴センサに載せます。

This repository reproduces what the retired official app did. It mints a VIANA identity once, pairs into a Wi-Fi handset slot (21–28), holds the cloud kick channel open, unwraps RTP, and publishes a camera plus a doorbell sensor in Home Assistant.

## できること / What works

- 呼び鈴を `binary_sensor`（`device_class: doorbell`）として Home Assistant に出す
- 玄関カメラのライブ映像（H.264）とインターホン音声（G.711 PCMA）を 1 本の MPEG-TS カメラエンティティにする
- モニタ開始、応答、切断
- Google Home / Nest Hub へ呼び鈴とカメラを出す（Nest の「誰かが玄関にいます」カード。Nest Hub マイクからの応答は不可）

- Ring as a Home Assistant `binary_sensor` with `device_class: doorbell`
- Live gate camera (H.264) plus intercom audio (G.711 PCMA) on one MPEG-TS camera entity
- Monitor, answer, hang up
- Expose ring + camera to Google Home / Nest Hub (Nest “someone is at the door” card; no talk-back from the Nest Hub mic)

**実機確認:** Panasonic **VL-MWD505**（AU/NZ）。日本市場の VL-MWD701 など、同じ `com.panasonic.psn.android.doorphoneconnect` アプリを使う兄弟機種はおそらく同じ経路です。未確認機種は issue で報告してください。

**Confirmed hardware:** Panasonic **VL-MWD505** (AU/NZ). Japanese-market siblings such as VL-MWD701 that share the `com.panasonic.psn.android.doorphoneconnect` app almost certainly use the same path. Report untested models in issues.

## できないこと / What this is not

- 公式アプリの代替サポート契約ではない
- Nest Hub のマイクで応答する機能はない（Google がサードパーティにマイクを出していない）
- 電気錠・宅配ボックス・センサカメラは未実装（呼び鈴の録画は、この fork のアドオンにあります）
- この公開ツリーにキャプチャ、分解 APK、個人の身分情報は含めていない

- Not an official support contract for the retired app
- No talk-back from a Nest Hub microphone (Google does not expose that mic to third-party surfaces)
- E-lock, delivery box, and sensor cameras are out of scope (recording of rings is in this fork's app)
- This public tree does not include packet captures, a decompiled APK, or anyone's identity material

## 仕組み / How it works

```
[玄関子機] --DECT/独自--> [親機] --LAN RTP (XOR 付き PCMA/H.264)--> [viana-ha]
                              |                                         |
                              +-- HTTPS/WSS VIANA (東京) <--------------+
                                                                        |
                                                              [Home Assistant]
```

シグナリングはクラウド、メディアは宅内、というハイブリッドです。同じ Wi-Fi にいても INVITE は UDP/5060 に出ません。SIP は登録と 15 秒ごとの NOTIFY だけです。メディアの「暗号」は RTP ヘッダ直後から始まる 8 バイト繰り返し XOR で、セッション鍵は接続キックの SDP `a=key-mgmt:` に載っています。

Signaling is cloud; media is LAN. Even on the same Wi-Fi there is no SIP INVITE on UDP/5060. SIP is registration plus a 15-second NOTIFY heartbeat. Media “encryption” is an 8-byte repeating XOR starting after the RTP header; session keys arrive in the connect-kick SDP as `a=key-mgmt:` lines.

詳細は [`docs/PROTOCOL.md`](docs/PROTOCOL.md) です。

See [`docs/PROTOCOL.md`](docs/PROTOCOL.md) for the protocol notes.

## リポジトリ構成 / Layout

| パス | 役割 |
|---|---|
| `crates/viana-protocol` | 身分発行、キック XML、SIP、SDP、LAN 発見 |
| `crates/viana-media` | XOR、RTP、H.264、PCMA、チャレンジ応答 |
| `crates/viana-ha` | 常駐デーモン。VIANA に繋がり、`127.0.0.1:7878` に HTTP/SSE を出す |
| `custom_components/panasonic_doorphone_connect` | 薄い Home Assistant カスタムコンポーネント |
| `assets/panasonic-ca.pem` | `*.s2.vianaaws.jp` 検証用のパナソニック CA（アプリ同梱の公開証明書） |
| `deploy/systemd/viana-ha.service` | systemd ユニット例 |

| Path | Role |
|---|---|
| `crates/viana-protocol` | Identity mint, kick XML, SIP, SDP, LAN discovery |
| `crates/viana-media` | XOR, RTP, H.264, PCMA, challenge-response |
| `crates/viana-ha` | Long-running daemon: VIANA client + HTTP/SSE on `127.0.0.1:7878` |
| `custom_components/panasonic_doorphone_connect` | Thin Home Assistant custom component |
| `assets/panasonic-ca.pem` | Panasonic CA shipped in the official app, used to verify `*.s2.vianaaws.jp` |
| `deploy/systemd/viana-ha.service` | Example systemd unit |

プロトコル実装は Rust、Home Assistant 側は Python の薄いシムです。キャプチャや Ghidra 作業メモはこの公開リポジトリにはありません。

Protocol work lives in Rust. The Home Assistant side is a thin Python shim. Captures and reverse-engineering notebooks are not in this public repository.

## 動かし方 / Running it

前提: Home Assistant と同じ LAN に親機があること。デーモンは HA と同じホストで動かす想定です（`network_mode: host` の Docker なら `127.0.0.1:7878` で届きます）。

Requirement: the base is on the same LAN as Home Assistant. The daemon is meant to run on the HA host (`127.0.0.1:7878` works if HA uses `network_mode: host`).

```bash
# 1. デーモン
cp assets/panasonic-ca.pem /opt/viana-ha/identity/ca.pem
cp config.toml.example /opt/viana-ha/config.toml
cargo build --release -p viana-ha
install -m 0755 target/release/viana-ha /opt/viana-ha/bin/viana-ha
# systemd の User= を実アカウントに合わせてから:
sudo systemctl enable --now viana-ha

# 2. HA カスタムコンポーネント
# custom_components/panasonic_doorphone_connect を
# <config>/custom_components/panasonic_doorphone_connect へコピーし、HA を再起動

# 3. 発見ファイル（Config Flow が URL とトークンを聞かないようにする）
# /opt/viana-ha/config.toml の auth_token を使って:
# <config>/.viana-ha-discovery.json
# { "daemon_url": "http://127.0.0.1:7878", "auth_token": "<token>" }

# 4. HA で「Doorphone Connect (Unofficial)」を追加し、親機でスマートフォンの登録の画面を出す
#    （ログインパスワードは、まず空欄）
```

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

自動化の例は [`custom_components/panasonic_doorphone_connect/AUTOMATIONS.md`](custom_components/panasonic_doorphone_connect/AUTOMATIONS.md) です。

Automation snippets live in [`custom_components/panasonic_doorphone_connect/AUTOMATIONS.md`](custom_components/panasonic_doorphone_connect/AUTOMATIONS.md).

## セキュリティ / Security

メディア経路の XOR は暗号ではありません。鍵は呼び出しごとに変わりますが、鍵を知っていれば RTP をその場で解けます。このブリッジは自分のセッション鍵だけを使います。他人のドアホンを遠隔から乗っ取る手順ではありません。

The media XOR is not cryptography. Keys rotate per call, but anyone who has the key can unwrap RTP on the wire. This bridge uses the keys of *its own* session. It is not a remote-takeover recipe for someone else's doorphone.

VIANA の身分発行には、公式アプリのネイティブライブラリに埋め込まれていたエコシステム秘密が必要です。パナソニックがそれを回すと、公式残存クライアントもこのブリッジも同時に止まります。

Minting a VIANA identity uses an ecosystem secret that shipped in the official app's native library. If Panasonic rotates it, leftover official clients and this bridge break together.

`kiki.dat` と `config.toml` は端末秘密です。リポジトリに入れないでください。

`kiki.dat` and `config.toml` are device secrets. Do not commit them.

## ライセンス / License

[MIT](LICENSE)。現状有姿、無保証。

[MIT](LICENSE). As-is, no warranty.

パナソニック、ドアホンコネクト、VIANA、Home Assistant、Google Home は各権利者の商標です。このソフトウェアはそれらと無関係です。

Panasonic, Doorphone Connect, VIANA, Home Assistant, and Google Home are trademarks of their owners. This software is independent of them.
