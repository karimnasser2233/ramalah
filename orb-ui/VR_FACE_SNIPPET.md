# VR Face — integration snippet for `app/page.js`

> DO NOT touch the LIVE-on-load `useEffect` (the `/api/chat` fetch) or
> `StatusBar` when pasting this. Paste the four blocks below into the
> existing `Home()` component / JSX only. `Face3D` is loaded with
> `next/dynamic` + `ssr: false` because Three.js needs `window`/WebGL.

## 1. Imports — add at the top of `app/page.js`

```js
import dynamic from 'next/dynamic';
import { FaceVisionChip } from '@/components/FaceVision';
import useFacePresence from '@/components/FaceVision';

const Face3D = dynamic(() => import('@/components/Face3D'), { ssr: false });
```

## 2. State + hooks — add inside `Home()`, next to the other `useState` lines

```js
const [showFace, setShowFace] = useState(false);
const [amplitude, setAmplitude] = useState(0.1);
const vision = useFacePresence({ enabled: showFace });

// Amplitude: REAL envelope from the mic when a mic stream exists
// (AnalyserNode over the existing `micStream`, same source as Waveform),
// else a flat fallback: speaking ? 0.6 : 0.1.
useEffect(() => {
  if (!micStream || !showFace) { setAmplitude(state === 'speaking' ? 0.6 : 0.1); return undefined; }
  let ctx; let raf = 0; let analyser; let data;
  try {
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    const src = ctx.createMediaStreamSource(micStream);
    analyser = ctx.createAnalyser(); analyser.fftSize = 256;
    data = new Uint8Array(analyser.frequencyBinCount);
    src.connect(analyser);
    const tick = () => {
      analyser.getByteTimeDomainData(data);
      let peak = 0;
      for (let i = 0; i < data.length; i++) peak = Math.max(peak, Math.abs(data[i] - 128) / 128);
      setAmplitude(Math.max(0.05, Math.min(1, peak * 1.6)));
      raf = requestAnimationFrame(tick);
    };
    tick();
  } catch { setAmplitude(state === 'speaking' ? 0.6 : 0.1); }
  return () => { cancelAnimationFrame(raf); try { ctx && ctx.close(); } catch {} };
}, [micStream, showFace, state]);
```

## 3. Toggle button — add inside the existing `.control-bar` div

```jsx
<button onClick={() => setShowFace((v) => !v)}>
  {showFace ? '👁 Hide 3D Face' : '👁 3D Face'}
</button>
```

## 4. Face + vision chip — add right after the `<Waveform ... />` line

```jsx
{showFace && (
  <>
    <Face3D
      amplitude={amplitude}
      lookAt={{ x: vision.x, y: vision.y }}
      present={vision.present}
      speaking={state === 'speaking'}
    />
    <FaceVisionChip status={vision.status} present={vision.present} />
  </>
)}
```

## Wiring summary

| Face3D prop | Source in `page.js` |
|---|---|
| `amplitude` | AnalyserNode envelope from existing `micStream` (block 2); fallback `speaking ? 0.6 : 0.1` when no mic stream |
| `speaking` | `state === 'speaking'` (existing orb state) |
| `lookAt` / `present` | `useFacePresence({ enabled: showFace })` — camera only starts when the 3D Face toggle is on |
| `showFace` | New toggle button in the control bar; face + vision are fully off until then |

## Notes

- Vision needs a secure context: `http://localhost:3000` works, `lvh.me` does not.
- Video is never recorded or uploaded — MediaPipe runs locally in the browser.
- `Face3D` is presentational only (no API calls, no mic); the camera belongs
  to `FaceVision`, the mic envelope to the snippet above.
