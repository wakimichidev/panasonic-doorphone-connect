# Panasonic Doorphone Connect for Home Assistant（非公式）

[English](README.md) | **日本語**

[![Validate](https://github.com/wakimichidev/panasonic-doorphone-connect/actions/workflows/validate.yml/badge.svg)](https://github.com/wakimichidev/panasonic-doorphone-connect/actions/workflows/validate.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz/)
[![npm](https://img.shields.io/npm/v/scrypted-panasonic-doorphone?label=Scrypted%20plugin)](https://www.npmjs.com/package/scrypted-panasonic-doorphone)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

スマートフォンのアプリ**「ドアホンコネクト」**に対応したパナソニックのテレビドアホンを、Home Assistant（以下 HA）で使う連携です。Scrypted を通して、iPhone の「ホーム」アプリにも出せます。HA が、スマートフォンの 1 台として親機に登録されます。配線は要りません。

> [!WARNING]
> **非公式です。** パナソニックが作ったもの、認めたものではなく、無保証です。スマートフォンのアプリと同じように、パナソニックのクラウドを使います。先方の変更でいつ使えなくなってもおかしくなく、サービスの規約に触れる可能性もあります。自分のドアホンだけで、自分の責任で使ってください。

## できること

- 🔔 呼び鈴を、ドアベルの `binary_sensor` として出す
- 📹 玄関の映像を見る。鳴っている間も、**応答せずに**見られる。親機とほかの子機は鳴り続ける
- 🗣️ ブラウザや HA のアプリのカードから、応答して話す
- 🎞️ 呼び鈴が鳴ったときの映像を、HA の「メディア」に残す（任意）
- 🏠 HomeKit のドアベルにする（映像と双方向の音声）。[Scrypted のプラグイン](https://www.npmjs.com/package/scrypted-panasonic-doorphone)を使う

**解錠の機能はありません。** 警戒モード、窓センサー、センサーカメラ、宅配ボックスには対応していません。警戒モードと窓センサーは、別の方の [iot-develop-ja/panasonic-doorphone](https://github.com/iot-develop-ja/panasonic-doorphone) を見てください。

![概略図。玄関子機、親機、アドオン、統合とカード、メディア、Scrypted のつながり](https://raw.githubusercontent.com/wakimichidev/panasonic-doorphone-connect/main/docs/images/overview.ja.png)

## 対応機種

| 機種 | 状況 |
|---|---|
| VL-SWH705KS | この fork で確認済み |
| VL-MWD505、VL-MWH710 | 上流で動作の報告あり |
| 「ドアホンコネクト」対応のほかの機種 | 動く可能性あり。結果を Issue で教えてください |
| 「ドアホンコネクト**S**」対応の機種 | 方式が違うため、動かない見込み |

## 必要なもの

- アドオンが使える Home Assistant 2026.12 以降（Home Assistant OS など）
- 親機と HA が同じサブネットにあること。インターネットへの接続
- HomeKit に出すとき: 同じ機器で、ホストのネットワークで動く Scrypted

## 入れ方

このリポジトリから、**2 つのものを入れます**。親機とつながるアドオンと、HA の統合です。

### 1. アドオン

[![アドオンのリポジトリを足す](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fwakimichidev%2Fpanasonic-doorphone-connect)

1. ボタンを押すか、アドオンストアの「リポジトリ」に `https://github.com/wakimichidev/panasonic-doorphone-connect` を足します。
2. **Panasonic Doorphone Bridge (unofficial)** を入れます。HA の機器の中で組み立てるので、しばらくかかります。
3. アドオンの設定で `create_identity` を有効にします。登録のときに、スマートフォンのアプリと同じように、端末の身分をパナソニックのクラウドに 1 回発行してもらいます。既定は無効で、身分がないとアドオンは起動しません。
4. アドオンを起動します。

### 2. 統合

[![統合を HACS で開く](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=wakimichidev&repository=panasonic-doorphone-connect&category=integration)

1. ボタンを押すか、HACS で **Panasonic Doorphone Connect (unofficial)** を探します。検索で出てこないときは、HACS → 右上の ⋮ → **カスタムリポジトリ** で `https://github.com/wakimichidev/panasonic-doorphone-connect` を種類 **統合(Integration)** として足します。
2. ダウンロードし、HA を再起動します。HACS を使わないなら、`custom_components/panasonic_doorphone_connect` を HA の `custom_components` に写します。
3. 「設定」→「デバイスとサービス」で **Doorphone Connect (Unofficial)** を追加します。ログインパスワードは、まず空欄のまま進めます。
4. 親機でスマートフォンを登録する画面を出してから、送信を押します。
5. 登録が済んだら、**アドオンを再起動します**。

VL-SWH705KS は、パスワードなしで登録できました。登録できなければ、スマートフォンのアプリで決めたログインパスワードを入れてください。親機の設定にはありません。

### 3. カード

カードは統合に入っています。ダッシュボードに足します。

```yaml
type: custom:doorphone-card
title: ドアホン
```

玄関子機が 2 台か 3 台あるときは、番号の順に名前を並べるか、`doors: 3` のように台数を書きます。

```yaml
type: custom:doorphone-card
doors: [カメラA, カメラB]
```

呼び鈴の映像は、設定に関係なく、鳴った子機のものが出ます。1 台だけの構成は、実機では確かめていません。

マイクは、https で開いた HA か、HA のアプリでだけ使えます。

### 4. HomeKit（任意）

1. Scrypted の「Plugins」→「Install Plugin」で `scrypted-panasonic-doorphone` を入れます。
2. Scrypted の設定の **Scrypted Server Addresses** に、機器の IP アドレスを入れます。
3. プラグインの設定にトークンを入れます。ターミナルのアドオンで `cat /homeassistant/.viana-ha-discovery.json` を実行し、`auth_token` の値を使います。この値があれば映像を見たり応答したりできるので、人に見せないでください。
4. HomeKit の拡張を有効にし、**Rebroadcast は外します**。
5. 単独の機器（standalone accessory）にして、「ホーム」アプリでコードを読み取ります。

「ホーム」アプリで映像を開いただけでは応答しません。マイクに声が届いたときに応答します。

## 呼び鈴の映像を残す

アドオンの設定で `record_rings` を有効にします。鳴ってから応答するか鳴り終わるまでの映像を、MP4 と静止画で「メディア」の `doorphone` フォルダに残します。音声は入りません。新しいものから 30 件を残します（`record_keep`）。カメラを見ている途中に鳴った分は残りません。

## 制限

- 親機につなげるカメラは、同時に 1 台です。
- 呼び鈴の後の 1 分間は、呼び出し以外の映像を開けません。親機で応答した人の通話を切らないためです。
- 呼び出しは、誰も応答しないと約 30 秒で終わります（VL-SWH705KS）。
- パナソニックのクラウドが止まると、呼び鈴も映像も使えません。

## 困ったとき

| 起きること | 確かめること |
|---|---|
| アドオンがすぐ止まる | ログに `no identity in …` と出ていれば、`create_identity` を有効にする |
| アドオンが見つからないと出る | 先にアドオンを起動する |
| 親機が応答しないと出る | 電源と LAN。親機と HA が同じサブネットにあるか |
| 登録できない | 登録の画面を出したまま送信する。親機のスマートフォンの一覧に途中の登録が残っていれば消す。パスワードを当てずっぽうで試さない。しばらく登録できなくなることがある |
| 登録できたのに、呼び鈴も映像も来ない | アドオンを再起動する |
| カードが見つからない | ブラウザを読み込み直す。HA のアプリは終了して開き直す |
| 「ホーム」アプリに通知は来るのに映らない | **Scrypted Server Addresses** を確かめる |

## ほかの文書

- [自動化の例](custom_components/panasonic_doorphone_connect/AUTOMATIONS.md)
- [アドオンを使わない動かし方と、リポジトリの構成](docs/MANUAL.md)（英語）
- [プロトコルのメモ](docs/PROTOCOL.md)

## セキュリティ

`kiki.dat`・`config.toml`・`.viana-ha-discovery.json` には、端末の秘密が入っています。人に渡したり、リポジトリに入れたりしないでください。LAN を流れる映像と音声は XOR で読みにくくしてあるだけで、暗号化されていません。API は `127.0.0.1` でだけ待ちます。

## 謝辞

[jethac/panasonic-doorphone-connect](https://github.com/jethac/panasonic-doorphone-connect) の fork です。プロトコルの解析とデーモンの大部分は上流の成果です。この fork では、アドオン、カード、HomeKit のプラグイン、録画、パスワードなしの登録、応答せずに映像を見る機能を足しました。

## ライセンス

[MIT](LICENSE)。パナソニック、ドアホンコネクト、Home Assistant、HomeKit は各権利者の商標です。このソフトウェアはそれらと無関係です。
