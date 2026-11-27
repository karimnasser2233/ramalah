'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Orb from '@/components/Orb';
import Waveform from '@/components/Waveform';
import ChatPanel from '@/components/ChatPanel';
import StatusBar from '@/components/StatusBar';
import { getStrings } from '@/lib/i18n';
import { sendChatMessage } from '@/lib/zaky-client';
import dynamic from 'next/dynamic';
import { FaceVisionChip } from '@/components/FaceVision';
import useFacePresence from '@/components/FaceVision';

const Face3D = dynamic(() => import('@/components/Face3D'), { ssr: false });

// Orb states: idle | listening | thinking | speaking
export default function Home() {
  const [lang, setLang] = useState('ar');  // Arabic-first (v4 Ramalah)
  const [state, setState] = useState('idle');
  const [messages, setMessages] = useState([]);
  const [mode, setMode] = useState(null); // null = not probed yet; never flash DEMO before the first /api/chat answer (v4 fix)
  const [muted, setMuted] = useState(false);
  const [awake, setAwake] = useState(true);
  const [micStream, setMicStream] = useState(null);
  const [clockTick, setClockTick] = useState(0);
  const [showFace, setShowFace] = useState(false);
  const [amplitude, setAmplitude] = useState(0.1);
  const vision = useFacePresence({ enabled: showFace, recognize: true });
  // Proactive presence (#14): in the morning window, a face present for
  // 3 s wakes the orb and shows the day's brief once. At night the orb dims.
  const presenceRef = useRef(null);
  if (!presenceRef.current && typeof window !== 'undefined') {
    const { createPresenceWatcher } = require('@/lib/presence');
    presenceRef.current = createPresenceWatcher({
      onMorningBrief: () => { setAwake(true); setShowFace(true); /* fetch + show brief: reuse the brief loader */ try { window.dispatchEvent(new CustomEvent('zaky-show-brief')); } catch {} },
      onWake: () => setAwake(true),
      onNightDim: () => setAwake(false),
    });
  }
  useEffect(() => { if (showFace) presenceRef.current && presenceRef.current.sample(!!vision.present); }, [vision.present, showFace]);
  // Gesture actions (#13): the Python loop posts gestures; the orb page
  // listens for the dispatched event and shows the action on screen.
  const [lastGesture, setLastGesture] = useState('');
  useEffect(() => {
    const h = (e) => { const { gesture, action, notImplemented } = e.detail || {}; setLastGesture(notImplemented ? `${gesture}: ${action} — not implemented yet (classifier patch pending)` : `${gesture} → ${action}`); if (action === 'MUTE') setMuted((m) => !m); if (action === 'WAKE') setAwake(true); if (action === 'STOP') setAwake(false); if (action === 'SHOW_DASHBOARD') window.open('/dashboard', '_blank'); };
    window.addEventListener('zaky-gesture', h);
    return () => window.removeEventListener('zaky-gesture', h);
  }, []);

  // Amplitude: REAL envelope from the mic when a mic stream exists
  // (AnalyserNode over the existing `micStream`, same source as Waveform),
  // else a flat fallback: speaking ? 0.6 : 0.1.
  useEffect(() => {
    if (!micStream || !showFace) {
      setAmplitude(state === 'speaking' ? 0.6 : 0.1);
      return undefined;
    }
    let ctx;
    let raf = 0;
    let analyser;
    let data;
    try {
      ctx = new (window.AudioContext || window.webkitAudioContext)();
      const src = ctx.createMediaStreamSource(micStream);
      analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      data = new Uint8Array(analyser.frequencyBinCount);
      src.connect(analyser);
      const tick = () => {
        analyser.getByteTimeDomainData(data);
        let peak = 0;
        for (let i = 0; i < data.length; i++)
          peak = Math.max(peak, Math.abs(data[i] - 128) / 128);
        setAmplitude(Math.max(0.05, Math.min(1, peak * 1.6)));
        raf = requestAnimationFrame(tick);
      };
      tick();
    } catch {
      setAmplitude(state === 'speaking' ? 0.6 : 0.1);
    }
    return () => {
      cancelAnimationFrame(raf);
      try {
        ctx && ctx.close();
      } catch {}
    };
  }, [micStream, showFace, state]);
  const idRef = useRef(0);
  const strings = getStrings(lang);

  // Re-render once a minute so the status clock stays fresh.
  useEffect(() => {
    const t = setInterval(() => setClockTick((n) => n + 1), 15000);
    return () => clearInterval(t);
  }, []);
  void clockTick;

  // On load, ask the backend whether the brain is connected so the UI
  // shows LIVE right away instead of DEMO until the first message.
  useEffect(() => {
    let cancelled = false;
    fetch('/api/chat')
      .then((r) => r.json())
      .then((d) => {
        if (!cancelled && d.mode) setMode(d.mode);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  // Apply dir/lang to <html> for RTL Arabic.
  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr';
  }, [lang]);

  // Stop mic tracks on unmount.
  useEffect(
    () => () => {
      micStream && micStream.getTracks().forEach((t) => t.stop());
    },
    [micStream],
  );

  const speak = useCallback(
    (text) => {
      if (muted || !('speechSynthesis' in window)) return;
      try {
        window.speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(text);
        u.lang = lang === 'ar' ? 'ar-EG' : 'en-US';
        u.onend = () => setState((s) => (s === 'speaking' ? 'idle' : s));
        window.speechSynthesis.speak(u);
      } catch {}
    },
    [muted, lang],
  );

  const onSend = useCallback(
    async (text) => {
      const userMsg = {
        id: ++idRef.current,
        role: 'user',
        text,
        ts: Date.now(),
      };
      setMessages((m) => [...m, userMsg]);
      setState('thinking');
      try {
        const data = await sendChatMessage(text, lang);
        setMode(data.mode || 'demo');
        const zakyMsg = {
          id: ++idRef.current,
          role: 'zaky',
          text: data.reply || '',
          ts: Date.now(),
          mode: data.mode || 'demo',
        };
        setMessages((m) => [...m, zakyMsg]);
        setState('speaking');
        speak(data.reply || '');
        // Fall back to idle shortly after speaking starts if TTS is off.
        setTimeout(() => setState((s) => (s === 'speaking' ? 'idle' : s)), 6000);
      } catch {
        setMode('demo');
        setMessages((m) => [
          ...m,
          {
            id: ++idRef.current,
            role: 'zaky',
            text:
              lang === 'ar'
                ? 'وضع تجريبي: الباك-إند مش متوصل، فده رد محاكاة محلي.'
                : 'Demo mode: backend unreachable, so this is a local simulated reply.',
            ts: Date.now(),
            mode: 'demo',
          },
        ]);
        setState('idle');
      }
    },
    [lang, speak],
  );

  const clearChat = () => {
    setMessages([]);
    setState('idle');
  };

  const toggleMute = () => {
    if (!muted && 'speechSynthesis' in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {}
    }
    setMuted((m) => !m);
  };

  const stateLabel =
    !awake
      ? strings.sleep
      : state === 'listening'
        ? strings.statusListening
        : state === 'thinking'
          ? strings.statusThinking
          : state === 'speaking'
            ? strings.statusSpeaking
            : muted
              ? strings.statusMuted
              : strings.statusIdle;

  return (
    <main className="zaky-app" dir={lang === 'ar' ? 'rtl' : 'ltr'}>
      <div className="top-bar">
        <div className="brand">
          <h1>{strings.title}</h1>
          <p>{strings.subtitle}</p>
        </div>
        <div className="lang-toggle" role="group" aria-label="Language / اللغة">
          <button
            className={lang === 'en' ? 'active' : ''}
            onClick={() => setLang('en')}
          >
            EN
          </button>
          <button
            className={lang === 'ar' ? 'active' : ''}
            onClick={() => setLang('ar')}
          >
            عربي
          </button>
        </div>
      </div>

      <StatusBar mode={mode} strings={strings} lang={lang} />
      {mode !== null && (
        <p className={mode === 'live' ? 'live-note' : 'demo-note'}>
          {mode === 'live' ? strings.liveNote : strings.demoNote}
        </p>
      )}

      <div className="orb-stage">
        <Orb state={awake ? state : 'idle'} />
        <div className="orb-state-label">{stateLabel}</div>
      </div>

      <Waveform active={state === 'listening' || state === 'speaking'} micStream={micStream} />

      {showFace && (
        <>
          <Face3D
            amplitude={amplitude}
            lookAt={{ x: vision.x, y: vision.y }}
            present={vision.present}
            speaking={state === 'speaking'}
          />
          <FaceVisionChip status={vision.status} present={vision.present} identity={vision.identity} />
          {vision.status === 'no-camera' && vision.error && (
            <p className="face-vision-note">{vision.error} <button onClick={() => vision.retry()}>Retry camera — إعادة المحاولة</button></p>
          )}
          {vision.enrolled ? (
            <p className="face-vision-note">Face enrolled — {vision.identity === 'Karim' ? 'hello, Karim ✓' : vision.identity === 'unknown' ? 'unknown face' : 'waiting…'} <button onClick={() => vision.forgetIdentity()}>Forget my face</button></p>
          ) : (
            <p className="face-vision-note"><button onClick={() => { if (vision.enroll()) alert('Face enrolled — Ramalah will greet you by name.'); else alert('No face in view — sit in front of the camera and try again.'); }}>Enrol my face — سجّل وجهي</button></p>
          )}
          {lastGesture && <p className="face-vision-note">Gesture: {lastGesture}</p>}
        </>
      )}

      <div className="control-bar">
        <button className="primary" onClick={() => setAwake((a) => !a)}>
          {awake ? `⏻ ${strings.sleep}` : `⏻ ${strings.wake}`}
        </button>
        <button onClick={toggleMute}>{muted ? `🔇 ${strings.unmute}` : `🔊 ${strings.mute}`}</button>
        <button onClick={() => setShowFace((v) => !v)}>
          {showFace ? '👁 Hide 3D Face' : '👁 3D Face'}
        </button>
        <a className="dash-link" href="/dashboard">
          ⚙ Dashboard
        </a>
        <button className="danger" onClick={clearChat}>
          🗑 {strings.clear}
        </button>
      </div>

      <ChatPanel
        messages={messages}
        onSend={onSend}
        state={awake ? state : 'idle'}
        setState={setState}
        muted={muted}
        strings={strings}
        lang={lang}
        micStream={micStream}
        setMicStream={setMicStream}
      />

      <p className="footer-note">
        Ramalah orb UI v4.0.0 · runs locally · free & open source · no accounts, no keys, no payments
      </p>
    </main>
  );
}
