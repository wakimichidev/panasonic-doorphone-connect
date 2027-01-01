/**
 * ドアホンのカード（custom:doorphone-card）。
 *
 * 普段は映像を開かない（親機のカメラは同時に 1 台なので、画面を開いただけで占有しないため）。
 * 呼び鈴が鳴ると、鳴った台の映像を自動で出す。見るだけでは応答せず、「応答して話す」で初めて応答する。
 */
const DOMAIN = "panasonic_doorphone_connect";
export const RATE = 8000;
export const MIC_FRAME = 320; // 40 ms
const VIEW_LIMIT_MS = 180000;
const INFO_RETRY_MS = 10000;
const RING_COOLDOWN_MS = 60000;

/** Averages blocks of input samples down to 8 kHz s16 frames. */
export class Downsampler {
  constructor(inputRate, onFrame) {
    this.ratio = inputRate / RATE;
    this.onFrame = onFrame;
    this.sum = 0;
    this.count = 0;
    this.pos = 0;
    this.frame = new Int16Array(MIC_FRAME);
    this.fill = 0;
  }
  push(samples) {
    for (const v of samples) {
      this.sum += v;
      this.count += 1;
      this.pos += 1;
      if (this.pos < this.ratio) continue;
      this.pos -= this.ratio;
      const s = Math.max(-1, Math.min(1, this.sum / this.count));
      this.sum = 0;
      this.count = 0;
      this.frame[this.fill++] = Math.round(s * 32767);
      if (this.fill === MIC_FRAME) {
        this.onFrame(this.frame);
        this.frame = new Int16Array(MIC_FRAME);
        this.fill = 0;
      }
    }
  }
}

export function decodePcm(b64) {
  const raw = atob(b64);
  const out = new Float32Array(raw.length >> 1);
  for (let i = 0; i < out.length; i++) {
    let v = raw.charCodeAt(2 * i) | (raw.charCodeAt(2 * i + 1) << 8);
    if (v >= 0x8000) v -= 0x10000;
    out[i] = v / 32768;
  }
  return out;
}

/** When to play the next chunk: small lead, and drop audio that lags too far. */
export function schedule(now, next, duration, lead = 0.12, maxLag = 0.6) {
  if (next < now) return { at: now + lead, next: now + lead + duration };
  if (next - now > maxLag) return { at: null, next };
  return { at: next, next: next + duration };
}

export function binaryFrame(handlerId, pcm) {
  const out = new Uint8Array(1 + pcm.byteLength);
  out[0] = handlerId;
  out.set(new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength), 1);
  return out;
}

const WORKLET = `registerProcessor("doorphone-mic", class extends AudioWorkletProcessor {
  process(inputs) {
    const ch = inputs[0][0];
    if (ch) this.port.postMessage(ch.slice(0));
    return true;
  }
});`;

/** `doors` in the card config: how many door stations there are, or their names
 * in the order of their numbers. One station without a name if it is missing. */
export function doorNames(doors = 1) {
  const names = Array.isArray(doors) ? doors : Number.isInteger(doors) ? Array(Math.max(doors, 0)).fill(null) : [];
  if (names.length < 1 || names.length > 3) {
    throw new Error("doors には、子機の台数（1〜3）か、1〜3 個の名前を書いてください");
  }
  return names.map((name) => (name == null ? null : String(name)));
}

const STYLE = `
  :host { display: block; }
  ha-card { overflow: hidden; }
  .head { display: flex; align-items: center; justify-content: space-between; padding: 12px 16px; }
  .title { font-size: 18px; font-weight: 500; }
  .status { font-size: 14px; color: var(--secondary-text-color); }
  .status.ring { color: var(--error-color, #db4437); font-weight: 600; }
  .status.talk { color: var(--success-color, #43a047); font-weight: 600; }
  .video { position: relative; background: #111; aspect-ratio: 5 / 3; display: grid; place-items: center; }
  .video > * { grid-area: 1 / 1; width: 100%; }
  .hint { color: #bbb; text-align: center; font-size: 14px; padding: 0 24px; box-sizing: border-box; }
  .row { display: flex; gap: 8px; padding: 12px 16px 0; }
  .row:last-of-type { padding-bottom: 16px; }
  button { flex: 1; min-height: 48px; border: 0; border-radius: 12px; font: inherit; font-size: 16px; cursor: pointer;
    background: var(--secondary-background-color, #eee); color: var(--primary-text-color, #111); }
  button:disabled { opacity: .45; cursor: default; }
  button[aria-pressed="true"] { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
  button.go { background: var(--success-color, #43a047); color: #fff; }
  button.end { background: var(--error-color, #db4437); color: #fff; }
  button:focus-visible { outline: 3px solid var(--primary-color, #03a9f4); outline-offset: 2px; }
  .msg { padding: 10px 16px 0; font-size: 14px; color: var(--error-color, #db4437); }
  .msg:empty, [hidden] { display: none !important; }
`;

export class DoorphoneCard extends (globalThis.HTMLElement ?? class {}) {
  setConfig(config) {
    this._config = config || {};
    this._names = doorNames(this._config.doors ?? undefined);
    this._view = false;
    this._byRing = false;
    this._talk = "idle"; // idle | starting | on
    this._muted = false;
    this._message = "";
    this._onVisibility = () => document.hidden && this._closeAll();
    this._build();
  }

  static getStubConfig() {
    return { type: "custom:doorphone-card" };
  }

  getCardSize() {
    return 7;
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (this._video) this._video.hass = hass;
    if (first || this._stale()) this._loadInfo();
    this._sync();
  }

  connectedCallback() {
    document.addEventListener("visibilitychange", this._onVisibility);
  }

  disconnectedCallback() {
    document.removeEventListener("visibilitychange", this._onVisibility);
    this._closeAll();
  }

  /** The names are gone: the doorphone was added again or an entity renamed. */
  _stale() {
    return (
      !!this._info &&
      this._talk === "idle" &&
      Date.now() - this._infoAt > INFO_RETRY_MS &&
      ["camera", "ring", "door_select"].some((key) => !this._state(key))
    );
  }

  async _loadInfo() {
    this._infoAt = Date.now();
    try {
      this._info = await this._hass.callWS({ type: `${DOMAIN}/info` });
      this._setMessage("");
      this._sync();
    } catch (err) {
      this._setMessage("ドアホンの情報を読めません。統合が動いているか確かめてください。");
      setTimeout(() => this._loadInfo(), INFO_RETRY_MS);
    }
  }

  _state(key) {
    const id = this._info?.entities?.[key];
    return id ? this._hass.states[id] : undefined;
  }

  get _ringing() {
    return this._state("ring")?.state === "on";
  }

  get _door() {
    if ((this._byRing || this._ringing) && this._ringDoor) return String(this._ringDoor);
    return this._state("door_select")?.state;
  }

  _label(door) {
    // With a single station the number says nothing.
    return this._names[Number(door) - 1] ?? (this._names.length === 1 && String(door) === "1" ? "" : `${door} 番`);
  }

  /** Follow the ring sensor: open by itself on a ring, close when it ends. */
  _sync() {
    if (!this._info) return;
    const ringing = this._ringing;
    // The sensor forgets the door when the ring ends; the call goes on.
    if (ringing) this._ringDoor = this._state("ring").attributes.device_no;
    if (ringing && !this._wasRinging && !document.hidden) {
      this._byRing = true;
      this._setMessage("");
      this._openView();
    }
    if (!ringing && this._wasRinging) {
      this._ringEnded = Date.now();
      if (this._talk === "idle" && this._byRing) {
        this._closeView();
        this._setMessage("呼び出しが終わりました。");
      }
    }
    this._wasRinging = ringing;
    this._render();
  }

  async _openView() {
    clearTimeout(this._viewTimer);
    if (!this._byRing) this._viewTimer = setTimeout(() => this._talk === "idle" && this._closeView(), VIEW_LIMIT_MS);
    if (this._view) return;
    this._view = true;
    this._render();
    this._listen();
    const helpers = await window.loadCardHelpers();
    if (!this._view || this._video) return;
    this._video = helpers.createCardElement({
      type: "picture-entity",
      entity: this._info.entities.camera,
      camera_view: "live",
      show_name: false,
      show_state: false,
      tap_action: { action: "none" },
    });
    this._video.hass = this._hass;
    this._els.video.append(this._video);
    this._render();
  }

  _closeView() {
    clearTimeout(this._viewTimer);
    this._view = false;
    this._byRing = false;
    this._video?.remove();
    this._video = undefined;
    this._unlisten?.();
    this._unlisten = undefined;
    this._render();
  }

  _closeAll() {
    this._hangup();
    if (this._view) this._closeView();
  }

  async _selectDoor(door) {
    this._setMessage("");
    this._audio();
    if (Date.now() - (this._ringEnded ?? 0) < RING_COOLDOWN_MS) {
      this._setMessage("呼び出しの後 1 分は開けません。少し待ってください。");
      return;
    }
    try {
      // Also for the same door: this is what tells the daemon that someone asked
      // for the camera, not a stream that reconnects by itself.
      await this._hass.callService("select", "select_option", {
        entity_id: this._info.entities.door_select,
        option: door,
      });
      this._byRing = false;
      this._openView();
    } catch (err) {
      this._setMessage(err?.message || "切り替えられませんでした。");
    }
  }

  // --- sound from the door -------------------------------------------------

  /** Must run inside a tap: iOS starts audio only from a user gesture. */
  _audio() {
    this._ctx ??= new (window.AudioContext || window.webkitAudioContext)();
    if (this._ctx.state !== "running") this._ctx.resume();
    return this._ctx;
  }

  async _listen() {
    let cancelled = false;
    this._unlisten = () => {
      cancelled = true;
    };
    const unsub = await this._hass.connection
      .subscribeMessage((ev) => this._play(ev), { type: `${DOMAIN}/listen` })
      .catch(() => undefined);
    if (!unsub) return;
    if (cancelled) unsub().catch(() => {});
    else this._unlisten = () => unsub().catch(() => {});
  }

  _play(ev) {
    const ctx = this._ctx;
    if (ev.type !== "audio" || !ctx || ctx.state !== "running") return;
    const pcm = decodePcm(ev.data);
    const slot = schedule(ctx.currentTime, this._next ?? 0, pcm.length / RATE);
    this._next = slot.next;
    if (slot.at === null) return;
    const buffer = ctx.createBuffer(1, pcm.length, RATE);
    buffer.copyToChannel(pcm, 0);
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(ctx.destination);
    src.start(slot.at);
  }

  // --- talking -------------------------------------------------------------

  async _startTalk() {
    if (this._talk !== "idle") return;
    if (!navigator.mediaDevices?.getUserMedia) {
      this._setMessage("この画面ではマイクを使えません。https で開いた HA か、HA アプリで開いてください。");
      return;
    }
    this._talk = "starting";
    this._muted = false;
    this._setMessage("");
    const ctx = this._audio();
    const call = (this._call = {});
    try {
      // The microphone comes first, so a refusal never picks up the call.
      call.stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
      if (this._call !== call) return this._release(call);
      const url = URL.createObjectURL(new Blob([WORKLET], { type: "text/javascript" }));
      try {
        await ctx.audioWorklet.addModule(url);
      } finally {
        URL.revokeObjectURL(url);
      }
      const unsub = await this._hass.connection.subscribeMessage((ev) => this._onTalk(call, ev), {
        type: `${DOMAIN}/talk`,
      }, { resubscribe: false });
      call.unsub = unsub;
      if (this._call !== call) return this._release(call);
      const silence = new Int16Array(MIC_FRAME);
      const down = new Downsampler(ctx.sampleRate, (frame) => {
        const socket = this._hass.connection.socket;
        if (!call.handler || socket?.readyState !== 1) return;
        socket.send(binaryFrame(call.handler, this._muted ? silence : frame));
      });
      call.source = ctx.createMediaStreamSource(call.stream);
      call.node = new AudioWorkletNode(ctx, "doorphone-mic", { numberOfOutputs: 0 });
      call.node.port.onmessage = (ev) => down.push(ev.data);
      call.source.connect(call.node);
      this._talk = "on";
      clearTimeout(this._viewTimer);
    } catch (err) {
      const denied = err?.name === "NotAllowedError";
      this._hangup();
      this._setMessage(denied ? "マイクが許可されていません。端末の設定で許可してください。" : "話し始められませんでした。");
    }
    this._render();
  }

  _onTalk(call, ev) {
    if (ev.type === "ready") call.handler = ev.handler_id;
    if (ev.type === "ended" && this._call === call) {
      this._hangup();
      this._closeView();
      this._setMessage("通話が終わりました。");
    }
  }

  _release(call) {
    call.node?.disconnect();
    call.source?.disconnect();
    call.stream?.getTracks().forEach((t) => t.stop());
    call.unsub?.().catch(() => {});
  }

  _hangup() {
    const call = this._call;
    this._call = undefined;
    this._talk = "idle";
    if (call) this._release(call);
  }

  // --- drawing -------------------------------------------------------------

  _setMessage(text) {
    this._message = text;
    this._render();
  }

  _build() {
    const root = this.shadowRoot ?? this.attachShadow({ mode: "open" });
    root.innerHTML = `<style>${STYLE}</style><ha-card>
      <div class="head"><span class="title"></span><span class="status" role="status"></span></div>
      <div class="video"><div class="hint"></div></div>
      <div class="msg" role="alert"></div>
      <div class="row doors"></div>
      <div class="row actions"></div></ha-card>`;
    const q = (s) => root.querySelector(s);
    this._els = {
      status: q(".status"), video: q(".video"), hint: q(".hint"),
      msg: q(".msg"), doors: q(".doors"), actions: q(".actions"),
    };
    q(".title").textContent = this._config.title ?? "ドアホン";
    const button = (parent, text, cls, onClick) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = text;
      if (cls) b.className = cls;
      b.addEventListener("click", onClick);
      parent.append(b);
      return b;
    };
    this._doorButtons = {};
    this._names.forEach((_, i) => {
      const door = String(i + 1);
      const text = this._names.length === 1 ? "映像を見る" : this._label(door);
      this._doorButtons[door] = button(this._els.doors, text, "", () => this._selectDoor(door));
    });
    const a = this._els.actions;
    this._els.talk = button(a, "", "go", () => this._startTalk());
    this._els.mute = button(a, "", "", () => {
      this._muted = !this._muted;
      this._render();
    });
    this._els.end = button(a, "終了", "end", () => {
      this._closeAll();
      this._setMessage("");
    });
    this._els.close = button(a, "閉じる", "", () => this._closeView());
    this._render();
  }

  _render() {
    const e = this._els;
    if (!e?.close) return;
    const ringing = !!this._info && this._ringing;
    const talking = this._talk !== "idle";
    const door = this._info ? this._door : undefined;
    const label = this._label(door);
    e.status.className = `status ${talking ? "talk" : ringing ? "ring" : ""}`;
    e.status.textContent = this._talk === "starting" ? "つないでいます…"
      : talking ? `${label && `${label}と`}通話中${this._muted ? "（ミュート）" : ""}`
      : ringing ? `${label} 呼び出し中`.trim()
      : this._view ? `${label || "映像"}を表示中` : "待機中";
    e.hint.hidden = !!this._video;
    e.hint.textContent = this._view ? "映像を開いています…" : this._names.length === 1 ? "「映像を見る」を押すと映像が出ます" : "見たいカメラを押すと映像が出ます";
    e.msg.textContent = this._message;
    for (const [d, b] of Object.entries(this._doorButtons)) {
      b.disabled = !this._info || ringing || talking;
      b.setAttribute("aria-pressed", String(this._view && d === door));
    }
    e.talk.hidden = talking;
    e.talk.disabled = !this._view;
    e.talk.textContent = ringing ? "応答して話す" : "話しかける";
    e.mute.hidden = !talking;
    e.mute.textContent = this._muted ? "ミュート解除" : "ミュート";
    e.mute.setAttribute("aria-pressed", String(this._muted));
    e.end.hidden = !talking;
    e.close.hidden = talking || !this._view || ringing;
  }
}

if (globalThis.customElements && !customElements.get("doorphone-card")) {
  customElements.define("doorphone-card", DoorphoneCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "doorphone-card",
    name: "ドアホン",
    description: "ドアホンの映像を見て、応答して話す",
  });
}
