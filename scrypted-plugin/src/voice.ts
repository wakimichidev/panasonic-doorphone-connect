/**
 * マイクの音に「声」があるかを見る。HomeKit は画面を開いただけで無音の音声を
 * 送ってくることがあり、それで応答すると家中の着信が止まるため。
 */
export const FRAME_BYTES = 640; // 40 ms of 8 kHz s16le mono

export function rms(pcm: Buffer): number {
    const n = pcm.length >> 1;
    if (!n) return 0;
    let sum = 0;
    for (let i = 0; i < n; i++) {
        const s = pcm.readInt16LE(i * 2);
        sum += s * s;
    }
    return Math.sqrt(sum / n);
}

/** Fires once `need` of the last `window` frames are louder than `threshold`. */
export class VoiceGate {
    private recent: boolean[] = [];
    open = false;
    constructor(private threshold = 500, private need = 5, private window = 10) { }
    push(frame: Buffer): boolean {
        if (this.open) return true;
        this.recent.push(rms(frame) >= this.threshold);
        if (this.recent.length > this.window) this.recent.shift();
        this.open = this.recent.filter(Boolean).length >= this.need;
        return this.open;
    }
}

/** Splits an SSE byte stream into the JSON payloads of its `data:` lines. */
export class SseParser {
    private buf = '';
    push(chunk: string): any[] {
        this.buf += chunk;
        const lines = this.buf.split(/\r?\n/);
        this.buf = lines.pop()!;
        const out: any[] = [];
        for (const l of lines) {
            if (!l.startsWith('data:')) continue;
            try { out.push(JSON.parse(l.slice(5))); } catch { /* lag notices etc. */ }
        }
        return out;
    }
}
