// Client-side hook point for the brain backend.
// Two transports, one message shape (see PROTOCOL.md):
//   1. HTTP (default, used by the UI today): POST /api/chat { message, lang }
//      -> { reply, mode: 'demo' | 'live', state }
//   2. WebSocket (optional, for streaming / wake-word events):
//      ws://localhost:3001 — same JSON envelope, type 'user_message' /
//      'zaky_reply' / 'state' / 'wake' / 'error'.
//
// The UI always works without a backend: if the fetch fails or the WS is
// unreachable it falls back to the local mock responder and stays in
// demo mode. Nothing here needs an API key.

export async function sendChatMessage(message, lang) {
  const res = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, lang }),
  });
  if (!res.ok) throw new Error(`chat API HTTP ${res.status}`);
  return res.json();
}

// Minimal WebSocket client. Returns the socket; callers attach handlers.
// Usage:
//   const ws = connectZakyWs({
//     onReply: (msg) => ..., onState: (s) => ..., onError: (e) => ...,
//   });
export function connectZakyWs(handlers = {}) {
  const url =
    process.env.NEXT_PUBLIC_ZAKY_WS_URL || 'ws://localhost:3001';
  let ws;
  try {
    ws = new WebSocket(url);
  } catch (e) {
    handlers.onError && handlers.onError(e);
    return null;
  }
  ws.onopen = () => handlers.onOpen && handlers.onOpen();
  ws.onmessage = (event) => {
    let data;
    try {
      data = JSON.parse(event.data);
    } catch {
      return;
    }
    if (data.type === 'zaky_reply' && handlers.onReply) handlers.onReply(data);
    else if (data.type === 'state' && handlers.onState) handlers.onState(data.state);
    else if (data.type === 'error' && handlers.onError) handlers.onError(data);
  };
  ws.onerror = (e) => handlers.onError && handlers.onError(e);
  ws.onclose = () => handlers.onClose && handlers.onClose();
  return ws;
}

export function wsSend(ws, message, lang) {
  if (!ws || ws.readyState !== WebSocket.OPEN) return false;
  ws.send(JSON.stringify({ type: 'user_message', message, lang, ts: Date.now() }));
  return true;
}
