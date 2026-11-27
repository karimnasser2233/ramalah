'use client';

import { useEffect, useRef } from 'react';

// Chat panel: history (user + Ramalah, timestamps), text input, mic button.
// Speech recognition (Web Speech API) is attempted when the mic button is
// held; if the browser has none, the button falls back to push-to-talk
// simulated listening. Speech synthesis reads Ramalah replies aloud unless muted.
export default function ChatPanel({
  messages,
  onSend,
  state,
  setState,
  muted,
  strings,
  lang,
  micStream,
  setMicStream,
}) {
  const inputRef = useRef(null);
  const endRef = useRef(null);
  const recogRef = useRef(null);

  useEffect(() => {
    endRef.current && endRef.current.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const fmtTime = (ts) =>
    new Date(ts).toLocaleTimeString(lang === 'ar' ? 'ar-EG' : 'en-GB', {
      hour: '2-digit',
      minute: '2-digit',
    });

  const startListening = async () => {
    setState('listening');
    // Mic stream for the waveform analyser.
    try {
      if (!micStream) {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        setMicStream(stream);
      }
    } catch {
      // Mic denied: waveform stays simulated, recognition still attempted.
    }
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SR) {
      const recog = new SR();
      recog.lang = lang === 'ar' ? 'ar-EG' : 'en-US';
      recog.interimResults = false;
      recog.maxAlternatives = 1;
      recog.onresult = (e) => {
        const text = e.results[0][0].transcript;
        onSend(text);
      };
      recog.onerror = () => setState('idle');
      recog.onend = () => {
        if (state === 'listening') setState('idle');
      };
      recogRef.current = recog;
      try {
        recog.start();
      } catch {
        setState('idle');
      }
    } else {
      // No speech recognition in this browser: hold = listening indicator.
      setTimeout(() => setState('idle'), 4000);
    }
  };

  const stopListening = () => {
    try {
      recogRef.current && recogRef.current.stop();
    } catch {}
    setState('idle');
  };

  const submit = (e) => {
    e.preventDefault();
    const text = inputRef.current.value.trim();
    if (!text) return;
    inputRef.current.value = '';
    onSend(text);
  };

  return (
    <section className="chat-panel" aria-label="Conversation">
      <div className="chat-history">
        {messages.length === 0 && (
          <p className="chat-empty">{strings.chatEmpty}</p>
        )}
        {messages.map((m) => (
          <div key={m.id} className={`msg msg-${m.role}`}>
            <div className="msg-body">{m.text}</div>
            <div className="msg-meta">
              {m.role === 'user' ? (lang === 'ar' ? 'كريم' : 'Karim') : 'RAMALAH'} · {fmtTime(m.ts)}
              {m.mode ? ` · ${m.mode === 'demo' ? strings.demoBadge : strings.liveBadge}` : ''}
            </div>
          </div>
        ))}
        {state === 'thinking' && (
          <div className="msg msg-zaky">
            <div className="msg-body typing">● ● ●</div>
          </div>
        )}
        <div ref={endRef} />
      </div>

      <form className="chat-input-row" onSubmit={submit}>
        <button
          type="button"
          className={`mic-btn ${state === 'listening' ? 'mic-live' : ''}`}
          title={strings.holdToTalk}
          aria-label={strings.holdToTalk}
          onMouseDown={startListening}
          onMouseUp={stopListening}
          onTouchStart={startListening}
          onTouchEnd={stopListening}
        >
          🎙
        </button>
        <input
          ref={inputRef}
          type="text"
          className="chat-input"
          placeholder={strings.inputPlaceholder}
          autoComplete="off"
        />
        <button type="submit" className="send-btn">
          {strings.send}
        </button>
      </form>
      <p className="mic-hint">
        {state === 'listening'
          ? strings.listeningHint
          : micStream
            ? strings.micLive
            : strings.micDenied}
      </p>
    </section>
  );
}
