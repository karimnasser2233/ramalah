'use client';

// Ramalah VR Room — Iron Man JARVIS-lab VR room for the Meta Quest 3S.
// Client-only mount: the Three.js room module is dynamically imported
// inside useEffect, so `three` is never loaded during SSR and never
// imported at this file's top level.
import { useEffect, useRef, useState } from 'react';
import './vr.css';

export default function VrRoomPage() {
  const wrapRef = useRef(null);
  const canvasRef = useRef(null);
  const inputRef = useRef(null);
  const roomRef = useRef(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [xrSupported, setXrSupported] = useState(null); // null = checking
  const [mode, setMode] = useState('desktop'); // desktop | vr | vr-hand
  const [inVr, setInVr] = useState(false);
  const [muted, setMuted] = useState(false);
  const [lang, setLang] = useState('ar');
  const [lastReply, setLastReply] = useState('');
  const [lastVoiceCommand, setLastVoiceCommand] = useState('');
  const [activeAgent, setActiveAgent] = useState(null);
  const [entering, setEntering] = useState(false);
  const [enterError, setEnterError] = useState('');

  useEffect(() => {
    let cancelled = false;
    let room = null;
    (async () => {
      try {
        const mod = await import('./room.js');
        if (cancelled) return;
        room = await mod.initRoom(canvasRef.current, {
          onMode: (m) => {
            if (cancelled) return;
            setMode(m);
            setInVr(m === 'vr' || m === 'vr-hand');
          },
          onXrSupport: (ok) => {
            if (!cancelled) setXrSupported(ok);
          },
          onAgentChange: (name) => {
            if (!cancelled) setActiveAgent(name);
          },
          onChat: ({ a }) => {
            if (!cancelled) setLastReply(a || '');
          },
          onVoiceCommand: (cmd, result) => {
            if (!cancelled) setLastVoiceCommand(`${cmd} → ${result}`);
          },
          onControl: (r) => {
            // Control results are shown on the Status panel itself;
            // keep the overlay line for the last voice command only.
            if (!cancelled && r && r.ok === false) setLastVoiceCommand(`control failed: ${r.component || ''}`);
          },
          onLog: (msg) => {
            // Room diagnostics; kept in console, not shown to Karim.
            // eslint-disable-next-line no-console
            console.log('[vr-room]', msg);
          },
        });
        roomRef.current = room;
        if (!cancelled) setLoading(false);
      } catch (e) {
        if (!cancelled) {
          setLoadError(e && e.message ? e.message : String(e));
          setLoading(false);
        }
      }
    })();
    return () => {
      cancelled = true;
      try {
        room && room.dispose();
      } catch {}
      roomRef.current = null;
    };
  }, []);

  // Keep the room's muted/lang flags in sync with the overlay controls.
  useEffect(() => {
    try {
      roomRef.current && roomRef.current.setMuted(muted);
    } catch {}
  }, [muted]);

  useEffect(() => {
    try {
      roomRef.current && roomRef.current.setLang(lang);
    } catch {}
  }, [lang]);

  const onEnterVr = async () => {
    setEnterError('');
    setEntering(true);
    try {
      await roomRef.current.enterVR();
    } catch (e) {
      setEnterError(
        e && e.message ? e.message : 'Could not start a VR session — تعذّر بدء جلسة الواقع الافتراضي',
      );
    } finally {
      setEntering(false);
    }
  };

  const onExitVr = async () => {
    try {
      await roomRef.current.exitVR();
    } catch {}
  };

  const submitChat = (e) => {
    e.preventDefault();
    const text = inputRef.current ? inputRef.current.value.trim() : '';
    if (!text || !roomRef.current) return;
    inputRef.current.value = '';
    try {
      roomRef.current.sendChat(text);
    } catch {}
  };

  const modeLabel =
    mode === 'vr-hand'
      ? 'VR • hand tracking — الواقع الافتراضي • تتبّع اليد'
      : mode === 'vr'
        ? 'VR • controllers — الواقع الافتراضي • أذرع التحكم'
        : 'Desktop 360° — سطح المكتب';

  const xrLabel =
    xrSupported === null
      ? 'checking XR…'
      : xrSupported
        ? 'XR: yes'
        : 'XR: no (desktop 360° only)';

  return (
    <main className="vr-page">
      <div className="vr-canvas-wrap" ref={wrapRef}>
        <canvas ref={canvasRef} aria-label="Ramalah VR room — 3D scene" />
      </div>

      {loading && <div className="vr-loading">Loading the JARVIS lab… • جارٍ تحميل المختبر…</div>}

      {!loading && loadError && (
        <div className="vr-loading">
          Room failed to load: {loadError} — تعذّر تحميل الغرفة
        </div>
      )}

      <div className="vr-topbar">
        <h1 className="vr-title">
          RAMALAH VR ROOM<small>مختبر جارفيس • JARVIS LAB</small>
        </h1>
        <a className="vr-back-link" href="/">
          ← Orb • الأورب
        </a>
      </div>

      <div className="vr-overlay">
        <p className="vr-status-line" role="status">
          <span className={xrSupported ? 'ok' : 'bad'}>{xrLabel}</span>
          {' · '}
          {modeLabel}
          {activeAgent ? ` · Agent: ${activeAgent}` : ' · Agent: Ramalah'}
          {muted ? ' · 🔇 muted' : ''}
        </p>

        {enterError && (
          <p className="vr-status-line" role="alert">
            <span className="bad">{enterError}</span>
          </p>
        )}

        {lastReply && !inVr && (
          <p className="vr-status-line">Ramalah: {lastReply.slice(0, 140)}</p>
        )}

        {lastVoiceCommand && !inVr && (
          <p className="vr-status-line">Voice command: {lastVoiceCommand}</p>
        )}

        <div className="vr-actions">
          {!inVr ? (
            <button className="vr-btn" onClick={onEnterVr} disabled={entering || loading || !roomRef.current}>
              {entering ? 'Starting VR…' : '🥽 Enter VR — دخول الواقع الافتراضي'}
            </button>
          ) : (
            <button className="vr-btn orange" onClick={onExitVr}>
              Exit VR — خروج
            </button>
          )}
          <button
            className={`vr-btn ghost ${muted ? 'muted-on' : ''}`}
            onClick={() => setMuted((m) => !m)}
            aria-pressed={muted}
          >
            {muted ? '🔇 Unmute' : '🔊 Mute'}
          </button>
          <button className="vr-btn ghost" onClick={() => setLang((l) => (l === 'ar' ? 'en' : 'ar'))}>
            {lang === 'ar' ? 'EN' : 'عربي'}
          </button>
        </div>

        <form className="vr-chat-row" onSubmit={submitChat}>
          <input
            ref={inputRef}
            type="text"
            className="vr-chat-input"
            placeholder={lang === 'ar' ? 'اكتب لرمالة… (في النظارة استخدم الصوت)' : 'Type to Ramalah… (in-headset, use voice)'}
            autoComplete="off"
            aria-label="Chat with Ramalah"
          />
          <button type="submit" className="vr-btn orange">
            {lang === 'ar' ? 'إرسال' : 'Send'}
          </button>
        </form>

        <p className="vr-hint">
          Desktop: drag to look around, click a panel to use it. In the headset, point a controller
          (or pinch with hand tracking) at a panel button; hold the mic button on the Chat panel to
          talk. Text input works on desktop only — inside VR use voice + the quick prompts.
          Voice commands work everywhere: “status”, “mute”, “dashboard”, “agent Sherif”, “time”, “phone”.
          The Status panel buttons really restart the brain/orb (same supervisor API as the dashboard).
          <br />
          سطح المكتب: اسحب للنظر حولك وانقر على لوحة لاستخدامها. داخل النظارة: وجّه ذراع التحكم (أو
          اقرص بإصبعيك مع تتبّع اليد) نحو زر في لوحة؛ واضغط مطولًا زر الميكروفون في لوحة المحادثة
          للتحدث. الكتابة تعمل على سطح المكتب فقط — داخل النظارة استخدم الصوت والأوامر السريعة.
        </p>
      </div>
    </main>
  );
}
