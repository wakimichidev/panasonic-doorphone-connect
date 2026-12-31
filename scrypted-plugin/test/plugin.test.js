// 偽の viana-ha と偽の Scrypted SDK で、プラグインの動きを確かめる
const test = require('node:test'), assert = require('node:assert'), http = require('http'), Module = require('module'), path = require('path'), { execFileSync, spawnSync } = require('child_process');
const root = path.join(__dirname, '..'), out = path.join(root, 'out', 'test');
execFileSync(path.join(root, 'node_modules/.bin/tsc'), ['-p', root, '--outDir', out]);
const ffmpeg = process.env.FFMPEG || 'ffmpeg';
const store = new Map();
class ScryptedDeviceBase {
  constructor() { this.storage = { getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) }; this.console = { log() { }, error() { } }; }
  createMediaObject(data, mimeType) { return { data, mimeType }; }
  onDeviceEvent() { }
}
const sdk = { mediaManager: { getFFmpegPath: async () => ffmpeg, convertMediaObjectToBuffer: async m => m.data } };
const load = Module._load;
Module._load = (id, ...a) => id === '@scrypted/sdk'
  ? { __esModule: true, default: sdk, ScryptedDeviceBase, ScryptedInterface: { Settings: 'Settings' }, ScryptedMimeTypes: { FFmpegInput: 'x-scrypted/x-ffmpeg-input' } }
  : load(id, ...a);
const Doorphone = require(path.join(out, 'main.js')).default;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const until = async (f, ms = 8000) => { const t = Date.now(); while (!f()) { if (Date.now() - t > ms) throw new Error('timeout'); await sleep(20); } };

test('doorphone', async t => {
  const ts = spawnSync(ffmpeg, ['-loglevel', 'error', '-f', 'lavfi', '-i', 'testsrc=s=800x480:r=15:d=2', '-f', 'lavfi', '-i', 'sine=d=2', '-pix_fmt', 'yuv420p', '-c:v', 'libx264', '-c:a', 'aac', '-f', 'mpegts', 'pipe:1'], { maxBuffer: 1 << 26 }).stdout;
  assert.ok(ts.length > 1000);
  const calls = []; let sse;
  const srv = http.createServer((q, s) => {
    const b = []; q.on('data', d => b.push(d)); q.on('end', () => {
      calls.push({ url: q.url, auth: q.headers.authorization, token: q.headers['x-talker-token'], body: Buffer.concat(b) });
      if (q.url === '/events') { sse = s; s.writeHead(200); s.write(':\n\n'); return; }
      if (q.url === '/stream/video') return s.end(ts);
      s.end('{}');
    });
  }).listen(0, '127.0.0.1');
  await new Promise(r => srv.once('listening', r));
  store.set('url', `http://127.0.0.1:${srv.address().port}`); store.set('token', 'tok');
  const d = new Doorphone();
  t.after(() => { clearTimeout(d.retry); d.events?.removeAllListeners('close'); const r = d.events; d.events = undefined; r?.destroy(); d.agent.destroy(); srv.closeAllConnections(); srv.close(); });
  await until(() => sse);
  const count = u => calls.filter(c => c.url === u).length;
  const ring = active => sse.write(`data: ${JSON.stringify({ event: 'doorphone.ring', active, device_no: 2 })}\n\n`);
  const pcm = (src, dur) => ({ data: Buffer.from(JSON.stringify({ inputArguments: ['-re', '-f', 'lavfi', '-t', String(dur), '-i', src] })) });

  await t.test('snapshot while idle never opens the base', async () => {
    const p = await d.takePicture();
    assert.deepEqual([...p.data.subarray(0, 2)], [0xff, 0xd8]);
    assert.equal(count('/stream/video'), 0);
  });
  await t.test('ring sets the bell and refreshes the snapshot once', async () => {
    const before = d.picture; ring(true); ring(true);
    await until(() => d.binaryState === true);
    const p = await d.takePicture();
    assert.notDeepEqual(p.data, before); assert.equal(count('/stream/video'), 1);
    assert.ok(calls.every(c => c.auth === 'Bearer tok'));
  });
  await t.test('stream URL is single use and carries no token', async () => {
    const n = count('/stream/video');
    const input = JSON.parse((await d.getVideoStream()).data);
    assert.ok(!JSON.stringify(input).includes('tok') && !/authorization/i.test(JSON.stringify(input)));
    const url = input.inputArguments.at(-1);
    const a = await fetch(url); assert.equal(a.status, 200); assert.equal((await a.arrayBuffer()).byteLength, ts.length);
    assert.equal((await fetch(url)).status, 404);
    assert.equal((await fetch(new URL('/stream/video', url))).status, 404);
    assert.equal(count('/stream/video'), n + 1);
  });
  await t.test('silence does not answer or hang up', async () => {
    await d.startIntercom(pcm('anullsrc=r=8000:cl=mono', 1.5)); await sleep(1800); await d.stopIntercom();
    assert.equal(count('/control/answer'), 0); assert.equal(count('/control/hangup'), 0);
  });
  await t.test('voice answers once, streams 40 ms frames, then hangs up', async () => {
    await d.startIntercom(pcm('sine=f=440:r=8000', 5));
    await until(() => count('/stream/audio/in') > 10); await d.stopIntercom();
    assert.equal(count('/control/answer'), 1); assert.equal(count('/control/hangup'), 1);
    const id = JSON.parse(calls.find(c => c.url === '/control/answer').body).talker_id;
    const au = calls.filter(c => c.url === '/stream/audio/in');
    assert.ok(au.every(c => c.token === id && c.body.length === 640));
    assert.ok(calls.findIndex(c => c.url === '/control/answer') < calls.indexOf(au[0]));
    const n = au.length; await sleep(300); assert.equal(count('/stream/audio/in'), n);
  });
  await t.test('ring end clears the bell; stream is not prebuffered', async () => {
    ring(false); await until(() => d.binaryState === false);
    assert.equal((await d.getVideoStreamOptions())[0].source, 'cloud');
  });
});
