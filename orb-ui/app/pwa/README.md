# Ramalah Phone Companion PWA — pairing flow

No app store, no fees, no account. The PWA is a web page served by the
laptop's own orb server, installed on the phone from the browser.

## Install (Karim's steps, 2 minutes)

1. On the laptop, open the dashboard → **Pair phone** → a 6-digit code
   appears, plus a QR code (the QR encodes `http://<LAN-IP>:3000/pwa?code=XXXXXX`).
   The code lives 24 hours; only its SHA-256 hash is stored
   (`brain/pairing.json`).
2. Phone + laptop on the **same Wi-Fi**.
3. On the phone, scan the QR (or open `http://<LAN-IP>:3000/pwa` and type
   the code — the dashboard also shows the URL). The code is saved in the
   phone browser's localStorage.
4. Browser menu → **Add to Home screen** / **Install app**. The PWA opens
   full-screen with the orb and a big mic button.
5. To unpair: dashboard → Pair phone → Revoke. The phone's saved code
   stops working immediately.

## How it works

- Every chat request is `POST /api/chat` with header `x-zaky-pair-code`.
  The laptop validates the code (`orb-ui/lib/pair-auth.js`); an unpaired
  phone gets a plain rejection, never a chat reply. Localhost requests
  (the dashboard on the laptop itself) do not need a code.
- Voice: Web Speech API (ar-EG) when the phone browser has it; text
  input always works.
- Offline: the service worker (`public/pwa-sw.js`, source in
  `app/pwa/sw.js`) caches the page shell + icon, so `/pwa` opens even
  when the laptop is asleep. Chat honestly reports "laptop unreachable"
  — it never fakes a reply.
- The manifest is served as `/manifest.webmanifest` (copy in
  `app/pwa/manifest.json`); the page is `app/pwa/page.js`.

## Honest limits

- **Microphone on a LAN IP:** `getUserMedia` / SpeechRecognition need a
  secure context. `http://<LAN-IP>:3000` is NOT secure in Chrome, so the
  mic button may be unavailable on the phone and text becomes the
  fallback. (Localhost is treated as secure; a LAN IP is not.) A free
  Cloudflare Tunnel in front of the orb would fix this — a later step,
  not this batch.
- **Same Wi-Fi only.** The PWA cannot reach the laptop from outside the
  house. Remote reach is the cloud relay's job (`docs/cloud-relay.md`),
  not the PWA's.
- **No push notifications.** A PWA without a push server cannot buzz the
  phone; alerts still go through Telegram.
