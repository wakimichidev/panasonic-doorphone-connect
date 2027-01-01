import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const src = readFileSync(new URL("../../custom_components/panasonic_doorphone_connect/frontend/doorphone-card.js", import.meta.url));
const m = await import(`data:text/javascript;base64,${src.toString("base64")}`);

for (const rate of [48000, 44100, 16000]) {
  test(`mic ${rate} Hz becomes 8 kHz frames`, () => {
    const frames = [];
    const d = new m.Downsampler(rate, (f) => frames.push(f));
    const input = Float32Array.from({ length: rate }, (_, i) => 0.5 * Math.sin((2 * Math.PI * 400 * i) / rate));
    for (let i = 0; i < rate; i += 128) d.push(input.subarray(i, i + 128));
    assert.ok(frames.length === 25 || frames.length === 24, `${frames.length}`); // the last frame may still be filling
    const all = frames.flatMap((f) => [...f]);
    const crossings = all.filter((v, i) => i && v >= 0 && all[i - 1] < 0).length;
    assert.ok(Math.abs(crossings - frames.length * 16) <= 2, `${crossings}`);
    const peak = Math.max(...all) / 32767;
    assert.ok(peak > 0.45 && peak <= 0.51, `${peak}`);
  });
}

test("loud input is clipped, not wrapped", () => {
  let out;
  const d = new m.Downsampler(8000, (f) => (out = f));
  d.push(new Float32Array(320).fill(3));
  assert.ok(out.every((v) => v === 32767));
});

test("door audio is decoded as signed 16-bit", () => {
  const b = Buffer.from(Int16Array.from([0, 16384, -32768]).buffer).toString("base64");
  assert.deepEqual([...m.decodePcm(b)], [0, 0.5, -1]);
});

test("mic frames carry the handler id first", () => {
  const f = m.binaryFrame(7, Int16Array.from([1, -2]));
  assert.deepEqual([...f], [7, 1, 0, 254, 255]);
});

test("playback keeps a small lead and drops lagging audio", () => {
  const a = m.schedule(10, 0, 0.06);
  assert.ok(Math.abs(a.at - 10.12) < 1e-9);
  assert.equal(m.schedule(10, 10.3, 0.06).at, 10.3);
  assert.equal(m.schedule(10, 10.7, 0.06).at, null);
});

test("doors: a count or names, for one to three stations", () => {
  assert.deepEqual(m.doorNames(), [null]);
  assert.deepEqual(m.doorNames(2), [null, null]);
  assert.deepEqual(m.doorNames(["A", "B", "C"]), ["A", "B", "C"]);
  for (const bad of [0, 4, -1, 1.5, "x", [], ["A", "B", "C", "D"]]) assert.throws(() => m.doorNames(bad), /doors/);
});
