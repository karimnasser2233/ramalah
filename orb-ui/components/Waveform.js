'use client';

import { useEffect, useRef, useState } from 'react';

// Voice waveform: animated bars on canvas.
// Live from the mic via WebAudio AnalyserNode when permission is granted;
// otherwise a simulated waveform (clearly labelled by the parent).
// Props: active (bool) — animate strongly when listening/speaking,
//        micStream (MediaStream | null).
export default function Waveform({ active, micStream }) {
  const canvasRef = useRef(null);
  const [live, setLive] = useState(false);
  const analyserRef = useRef(null);
  const audioCtxRef = useRef(null);

  useEffect(() => {
    if (!micStream) {
      setLive(false);
      return undefined;
    }
    let ctx;
    try {
      ctx = new (window.AudioContext || window.webkitAudioContext)();
      const src = ctx.createMediaStreamSource(micStream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      src.connect(analyser);
      analyserRef.current = analyser;
      audioCtxRef.current = ctx;
      setLive(true);
    } catch {
      setLive(false);
    }
    return () => {
      try {
        ctx && ctx.close();
      } catch {}
      analyserRef.current = null;
    };
  }, [micStream]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    const ctx2d = canvas.getContext('2d');
    let raf;
    let t = 0;
    const bars = 48;
    const data = new Uint8Array(128);

    const draw = () => {
      t += 0.06;
      const w = canvas.width;
      const h = canvas.height;
      ctx2d.clearRect(0, 0, w, h);
      const bw = w / bars;
      for (let i = 0; i < bars; i++) {
        let level;
        if (live && analyserRef.current) {
          analyserRef.current.getByteFrequencyData(data);
          const idx = Math.floor((i / bars) * 96);
          level = data[idx] / 255;
        } else {
          // Simulated: layered sines + noise, calm when idle.
          const amp = active ? 0.85 : 0.25;
          level =
            amp *
            Math.abs(
              Math.sin(i * 0.55 + t * 2.2) * 0.55 +
                Math.sin(i * 0.21 - t * 1.4) * 0.35 +
                (Math.sin(i * 1.7 + t * 3.1) * 0.1),
            );
        }
        const bh = Math.max(3, level * h * 0.92);
        const x = i * bw + bw * 0.18;
        const y = (h - bh) / 2;
        const grad = ctx2d.createLinearGradient(0, y, 0, y + bh);
        grad.addColorStop(0, '#22d3ee');
        grad.addColorStop(1, '#a78bfa');
        ctx2d.fillStyle = grad;
        ctx2d.fillRect(x, y, bw * 0.64, bh);
      }
      raf = requestAnimationFrame(draw);
    };
    draw();
    return () => cancelAnimationFrame(raf);
  }, [active, live]);

  return (
    <div className="waveform-wrap">
      <canvas ref={canvasRef} width={560} height={72} className="waveform" aria-label="Voice waveform" />
      <div className="waveform-label">{live ? '● MIC LIVE' : '○ SIMULATED'}</div>
    </div>
  );
}
