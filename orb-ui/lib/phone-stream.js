// Live phone screen consumer — Batch G #168 (scrcpy).
// Tries the scrcpy MJPEG stream first (GET /api/phone-stream, which
// proxies Batch B's localhost endpoint 127.0.0.1:8765/stream.mjpg —
// `python phone-control/scrcpy.py serve`); when it is not running,
// falls back to /api/phone screenshot polling at ~2.5 s. The caller always learns
// which mode it is in ({mode:'stream'|'poll'|'off'}) so the UI can say
// so honestly. Touch injection is separate: taps go through /api/phone
// (Batch B's ADB transport), never through the video path.
//   const live = createPhoneLive({ onFrame: (imgSrc) => ..., onMode: (m) => ... });
//   live.start(); live.stop();
// onFrame receives either the stream URL ('/api/phone-stream', for an
// <img> tag) or a data-URI screenshot (for an <img> or canvas draw).
// HONEST LIMIT (Batch B's doc): the stream is still frames (~2.5 fps),
// NOT live video — the real-time view is the scrcpy window itself.
export function createPhoneLive({ onFrame = () => {}, onMode = () => {}, pollMs = 2500 } = {}) {
  let timer = null;
  let running = false;
  let mode = 'off';

  async function streamAvailable() {
    try {
      const r = await fetch('/api/phone-stream', { method: 'HEAD' });
      return r.ok;
    } catch { return false; }
  }

  async function pollOnce() {
    try {
      const res = await fetch('/api/phone', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'screenshot' }),
      });
      const data = await res.json().catch(() => ({}));
      if (data.image) onFrame(data.image);
    } catch {}
  }

  return {
    get mode() { return mode; },
    async start() {
      if (running) return mode;
      running = true;
      if (await streamAvailable()) {
        mode = 'stream';
        onMode(mode);
        onFrame('/api/phone-stream');
        return mode;
      }
      mode = 'poll';
      onMode(mode);
      await pollOnce();
      timer = setInterval(() => { if (running) pollOnce(); }, pollMs);
      return mode;
    },
    stop() {
      running = false;
      mode = 'off';
      if (timer) { clearInterval(timer); timer = null; }
      onMode(mode);
    },
  };
}
