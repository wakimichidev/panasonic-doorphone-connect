# Panasonic Doorphone for Scrypted (unofficial)

パナソニック「ドアホンコネクト」対応のドアホンを、Scrypted を通してホームアプリ（HomeKit）のドアベルにします。呼び鈴の通知、映像、両方向の音声に対応します。

**単体では動きません。** 親機とつながるアドオン「Panasonic Doorphone Bridge」が先に要ります。入れ方は [panasonic-doorphone-connect](https://github.com/wakimichidev/panasonic-doorphone-connect) を見てください。

1. アドオンを入れ、親機に登録する
2. Scrypted を、アドオンと同じ機器で、ホストのネットワークで動かす
3. この部品を入れ、設定の「トークン」に、アドオンの設定フォルダの `config.toml` にある `auth_token` を入れる
4. 拡張は HomeKit だけを有効にし、Rebroadcast は外す

呼び鈴が鳴っても、ホームアプリで開いただけでは応答しません。マイクから声が届いたときに応答します。解錠の機能はありません。

確認した機種は VL-SWH705KS だけです。パナソニックとは無関係で、無保証です。

---

Shows a Panasonic "Doorphone Connect" base as a HomeKit doorbell through Scrypted: ring, video and two-way audio.

**It does not work on its own.** It needs the "Panasonic Doorphone Bridge" app that talks to the base. See [panasonic-doorphone-connect](https://github.com/wakimichidev/panasonic-doorphone-connect).

1. Install the app and register it with the base.
2. Run Scrypted on the same machine with host networking.
3. Install this plugin and enter the `auth_token` from `config.toml` in the app's config folder.
4. Enable the HomeKit extension only, and turn Rebroadcast off.

Opening the camera in the Home app does not answer the call. It is answered once your voice reaches the microphone. There is no unlock function.

Tested with VL-SWH705KS only. Not affiliated with Panasonic. No warranty.
