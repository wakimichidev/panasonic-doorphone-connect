import sdk, {
    BinarySensor, Camera, FFmpegInput, Intercom, MediaObject, PictureOptions, RequestMediaStreamOptions,
    ResponseMediaStreamOptions, ResponsePictureOptions, ScryptedDeviceBase, ScryptedInterface,
    ScryptedMimeTypes, Setting, Settings, SettingValue, VideoCamera,
} from '@scrypted/sdk';
import { ChildProcess, spawn } from 'child_process';
import { randomUUID } from 'crypto';
import http from 'http';
import { AddressInfo } from 'net';
import { FRAME_BYTES, SseParser, VoiceGate } from './voice';

const { mediaManager } = sdk;

interface Talk { id: string; ffmpeg?: ChildProcess; answered: boolean; stopped: boolean; chain: Promise<void>; }

/**
 * viana-ha アドオンの API（127.0.0.1:7878）を、HomeKit のドアホンとして見せる。
 * 守ること: 静止画の要求では親機につながない。声がするまで応答しない。
 */
class Doorphone extends ScryptedDeviceBase implements VideoCamera, Camera, Intercom, BinarySensor, Settings {
    private talk?: Talk;
    private picture?: Buffer;
    private grabbing?: Promise<void>;
    private events?: http.ClientRequest;
    private retry?: NodeJS.Timeout;
    private proxy?: Promise<number>;
    private tickets = new Set<string>();
    private agent = new http.Agent({ keepAlive: true, maxSockets: 1 });

    constructor(nativeId?: string) {
        super(nativeId);
        this.binaryState = false;
        this.listen();
    }

    private get base() { return this.storage.getItem('url') || 'http://127.0.0.1:7878'; }
    private get auth() { return { Authorization: `Bearer ${this.storage.getItem('token') || ''}` }; }

    // --- ring events ---
    private listen() {
        clearTimeout(this.retry);
        this.events?.destroy();
        if (!this.storage.getItem('token')) return;
        const again = () => {
            if (this.events !== req) return;
            this.events = undefined;
            this.binaryState = false;
            this.retry = setTimeout(() => this.listen(), 5000);
        };
        const req = http.get(`${this.base}/events`, { headers: this.auth }, res => {
            if (res.statusCode !== 200) {
                this.console.error('events: HTTP', res.statusCode);
                res.resume();
                return again();
            }
            this.console.log('events: connected');
            const sse = new SseParser();
            res.setEncoding('utf8');
            res.on('data', d => { for (const e of sse.push(d)) this.onEvent(e); });
            res.on('close', again);
        });
        // The daemon sends keepalive comments, so silence means a dead link.
        req.setTimeout(90_000, () => req.destroy(new Error('events: idle')));
        req.on('error', e => { this.console.error(e.message); again(); });
        this.events = req;
    }

    private onEvent(e: any) {
        if (e?.event !== 'doorphone.ring' || this.binaryState === !!e.active) return;
        this.console.log('ring', e.active, 'door', e.device_no);
        if (e.active) this.grabbing = this.grab().catch(err => this.console.error('snapshot', err.message));
        this.binaryState = !!e.active;
    }

    // --- snapshot: only ever taken while the bell is ringing ---
    private async grab() {
        const args = ['-hide_banner', '-loglevel', 'error', ...await this.inputArguments(), '-an', '-frames:v', '1', '-f', 'mjpeg', 'pipe:1'];
        const jpeg = await this.ffmpeg(args, 8000);
        if (jpeg.length) this.picture = jpeg;
    }

    private async ffmpeg(args: string[], timeout: number): Promise<Buffer> {
        const cp = spawn(await mediaManager.getFFmpegPath(), args, { stdio: ['ignore', 'pipe', 'ignore'] });
        const timer = setTimeout(() => cp.kill('SIGKILL'), timeout);
        const out: Buffer[] = [];
        cp.stdout!.on('data', d => out.push(d));
        await new Promise<void>((ok, ng) => { cp.on('close', () => ok()); cp.on('error', ng); });
        clearTimeout(timer);
        return Buffer.concat(out);
    }

    async takePicture(): Promise<MediaObject> {
        if (this.binaryState && this.grabbing)
            await Promise.race([this.grabbing, new Promise(r => setTimeout(r, 4000))]);
        if (!this.picture)
            this.picture = await this.ffmpeg(['-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=0x303030:s=800x480', '-frames:v', '1', '-f', 'mjpeg', 'pipe:1'], 8000);
        return this.createMediaObject(this.picture, 'image/jpeg');
    }

    async getPictureOptions(): Promise<ResponsePictureOptions[]> { return []; }

    // --- video ---
    /**
     * ffmpeg の引数はプロセス一覧やログに出るので、トークンを載せない。
     * 1 回だけ使える URL を loopback で配り、トークンは中継するこちらで付ける。
     */
    private startProxy(): Promise<number> {
        return this.proxy ??= new Promise((ok, ng) => {
            const srv = http.createServer((q, s) => {
                if (q.method !== 'GET' || !this.tickets.delete((q.url || '').slice(1))) {
                    s.writeHead(404).end();
                    return;
                }
                const up = http.get(`${this.base}/stream/video`, { headers: this.auth }, r => {
                    s.writeHead(r.statusCode!, { 'Content-Type': 'video/mp2t' });
                    r.pipe(s);
                    r.on('error', () => s.destroy());
                });
                up.on('error', e => { this.console.error('video', e.message); s.destroy(); });
                s.on('close', () => up.destroy());
            });
            srv.on('error', e => { this.proxy = undefined; ng(e); });
            srv.listen(0, '127.0.0.1', () => ok((srv.address() as AddressInfo).port));
            srv.unref();
        });
    }

    private async inputArguments() {
        const port = await this.startProxy();
        const ticket = randomUUID();
        this.tickets.add(ticket);
        setTimeout(() => this.tickets.delete(ticket), 30_000).unref();
        return ['-analyzeduration', '1000000', '-f', 'mpegts', '-i', `http://127.0.0.1:${port}/${ticket}`];
    }

    async getVideoStreamOptions(): Promise<ResponseMediaStreamOptions[]> {
        return [{
            id: 'default', name: 'Doorphone', container: 'mpegts',
            // "cloud" keeps the rebroadcast plugin from prebuffering, which would hold the base open.
            source: 'cloud',
            video: { codec: 'h264', width: 800, height: 480, fps: 15 },
            audio: { codec: 'aac' },
        }];
    }

    async getVideoStream(_options?: RequestMediaStreamOptions): Promise<MediaObject> {
        const input: FFmpegInput = {
            url: undefined, container: 'mpegts', inputArguments: await this.inputArguments(),
            mediaStreamOptions: (await this.getVideoStreamOptions())[0],
        };
        return this.createMediaObject(Buffer.from(JSON.stringify(input)), ScryptedMimeTypes.FFmpegInput);
    }

    // --- talk ---
    private post(path: string, body: Buffer | object, headers: Record<string, string> = {}): Promise<void> {
        const data = Buffer.isBuffer(body) ? body : Buffer.from(JSON.stringify(body));
        const type = Buffer.isBuffer(body) ? 'application/octet-stream' : 'application/json';
        return new Promise((ok, ng) => {
            const req = http.request(this.base + path, {
                method: 'POST', agent: this.agent, timeout: 5000,
                headers: { ...this.auth, 'Content-Type': type, 'Content-Length': data.length, ...headers },
            }, res => {
                res.resume();
                res.on('end', () => res.statusCode! < 300 ? ok() : ng(new Error(`${path}: HTTP ${res.statusCode}`)));
            });
            req.on('timeout', () => req.destroy(new Error(`${path}: timeout`)));
            req.on('error', ng);
            req.end(data);
        });
    }

    async startIntercom(media: MediaObject): Promise<void> {
        await this.stopIntercom();
        const talk: Talk = { id: randomUUID(), answered: false, stopped: false, chain: Promise.resolve() };
        this.talk = talk;
        const input: FFmpegInput = JSON.parse((await mediaManager.convertMediaObjectToBuffer(media, ScryptedMimeTypes.FFmpegInput)).toString());
        const cp = spawn(await mediaManager.getFFmpegPath(), ['-hide_banner', '-loglevel', 'error', '-fflags', 'nobuffer', '-flags', 'low_delay',
            ...input.inputArguments!, '-vn', '-ac', '1', '-ar', '8000', '-acodec', 'pcm_s16le', '-flush_packets', '1', '-f', 's16le', 'pipe:1'],
            { stdio: ['ignore', 'pipe', 'pipe'] });
        talk.ffmpeg = cp;
        if (talk.stopped) { cp.kill('SIGKILL'); return; }
        cp.stderr!.on('data', d => this.console.log('ffmpeg:', d.toString().trim()));
        cp.on('error', e => this.console.error('ffmpeg', e.message));
        cp.on('close', () => this.endTalk(talk));

        const gate = new VoiceGate();
        let pending = Buffer.alloc(0);
        let queued = 0;
        cp.stdout!.on('data', (d: Buffer) => {
            pending = Buffer.concat([pending, d]);
            while (pending.length >= FRAME_BYTES) {
                const frame = pending.subarray(0, FRAME_BYTES);
                pending = pending.subarray(FRAME_BYTES);
                if (talk.stopped || !gate.push(frame)) continue;
                if (!talk.answered) {
                    talk.answered = true;
                    this.console.log('voice detected, answering');
                    talk.chain = this.post('/control/answer', { talker_id: talk.id, source: 'homekit' });
                    talk.chain.catch(e => { this.console.error(e.message); this.endTalk(talk); });
                }
                if (queued > 5) continue; // drop rather than lag behind
                queued++;
                talk.chain = talk.chain
                    .then(() => talk.stopped ? undefined : this.post('/stream/audio/in', frame, { 'X-Talker-Token': talk.id }))
                    .catch(() => { /* the talker is gone once the base hangs up */ })
                    .finally(() => { queued--; });
            }
        });
    }

    private async endTalk(talk: Talk) {
        if (talk.stopped) return;
        talk.stopped = true;
        talk.ffmpeg?.kill('SIGKILL');
        if (this.talk === talk) this.talk = undefined;
        // Never answered means nothing to hang up; a hangup would end the preview.
        if (!talk.answered) return;
        await talk.chain.catch(() => { });
        await this.post('/control/hangup', { talker_id: talk.id }).catch(e => this.console.error(e.message));
        this.console.log('hung up');
    }

    async stopIntercom(): Promise<void> {
        if (this.talk) await this.endTalk(this.talk);
    }

    // --- settings ---
    async getSettings(): Promise<Setting[]> {
        return [
            { key: 'url', title: 'アドオンの URL / Bridge URL', value: this.base },
            { key: 'token', title: 'アドオンのトークン / Bridge token (auth_token)', type: 'password', value: this.storage.getItem('token') || '' },
        ];
    }

    async putSetting(key: string, value: SettingValue): Promise<void> {
        this.storage.setItem(key, String(value ?? '').trim());
        this.onDeviceEvent(ScryptedInterface.Settings, undefined);
        this.listen();
    }
}

export default Doorphone;
