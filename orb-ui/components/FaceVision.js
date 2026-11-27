'use client';

// FaceVision — camera presence detection for the Ramalah orb UI.
// Uses @mediapipe/face_detection fully offline/local: the model + wasm are
// vendored at /public/mediapipe/ and locateFile points there, so nothing is
// fetched from the network at runtime.
//
// PRIVACY: video is NEVER recorded, uploaded, or sent anywhere. Frames are
// processed in the browser by MediaPipe and only a face centre/size (numbers)
// leaves the detector. The <video> element is created in code, never shown.
//
// SECURE CONTEXT: getUserMedia needs https or localhost. http://localhost:3000
// works; lvh.me does NOT (same rule as the orb mic). If the page is served
// over plain http on a LAN IP, the hook returns status 'no-camera' with an
// explanatory error.
//
// Statuses: 'off' | 'starting' | 'no-camera' | 'no-face' | 'seen'
// Return: { present, x, y, size, error, status }
//   x, y: normalized -1..1, face centre relative to frame centre
//         (x +1 = face on the right side of the frame, y +1 = lower half)
//   size: 0..1, face width relative to frame width.
//
// RECOGNITION (v3 #12) — opt-in via useFacePresence({ recognize: true }).
// When enabled, the hook also computes a coarse LOCAL face embedding:
// the detected face box is cropped from the video frame, downsampled to
// 32x32 grayscale and normalised into a vector. Enrolling Karim stores
// that vector in localStorage ONLY (key 'zaky-face-profile-v1'); matching
// is a cosine-similarity compare done in this tab. No image, vector or
// frame ever leaves the device.
// HONEST LIMITS: this is a coarse image-patch embedding, NOT a
// security-grade face recogniser (no dlib/InsightFace model — those need
// native binaries the browser cannot run). It answers "is this the same
// person who enrolled, in similar lighting" well enough for the orb to
// greet Karim by name when he sits down. It can confuse similar faces
// or fail in very different light, so it NEVER unlocks anything and
// NEVER refuses voice commands on its own — an unknown face just gets a
// neutral greeting and the dashboard stays locked only if Karim turns
// that setting on (dashboard patch spec, Batch G report). A real
// landmark-based embedding (MediaPipe Face Landmarker 468-point) is a
// marked TODO below: vendor @mediapipe/face_landmarker and swap
// faceEmbeddingFromVideo for a landmark embedding.
//
import { useCallback, useEffect, useRef, useState } from 'react';

export const FACE_PROFILE_KEY = 'zaky-face-profile-v1';
export const FACE_MATCH_THRESHOLD = 0.82; // cosine similarity, 32x32 patch
export const EMBED_SIZE = 32;

// Crop the detected face box from the live video frame and return a
// normalised grayscale embedding (length EMBED_SIZE*EMBED_SIZE, mean 0).
export function faceEmbeddingFromVideo(video, box) {
  if (!video || video.readyState < 2 || !box) return null;
  try {
    const vw = video.videoWidth || 640;
    const vh = video.videoHeight || 480;
    const bw = Math.max(8, (box.width || 0.2) * vw);
    const bh = Math.max(8, (box.height || 0.2) * vh);
    const bx = Math.max(0, (box.xCenter - box.width / 2) * vw);
    const by = Math.max(0, (box.yCenter - box.height / 2) * vh);
    const canvas = document.createElement('canvas');
    canvas.width = EMBED_SIZE;
    canvas.height = EMBED_SIZE;
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    if (!ctx) return null;
    ctx.drawImage(video, bx, by, bw, bh, 0, 0, EMBED_SIZE, EMBED_SIZE);
    const px = ctx.getImageData(0, 0, EMBED_SIZE, EMBED_SIZE).data;
    const vec = new Array(EMBED_SIZE * EMBED_SIZE);
    let mean = 0;
    for (let i = 0; i < vec.length; i++) {
      vec[i] = (px[i * 4] + px[i * 4 + 1] + px[i * 4 + 2]) / 3 / 255;
      mean += vec[i];
    }
    mean /= vec.length;
    let norm = 0;
    for (let i = 0; i < vec.length; i++) { vec[i] -= mean; norm += vec[i] * vec[i]; }
    norm = Math.sqrt(norm) || 1;
    for (let i = 0; i < vec.length; i++) vec[i] /= norm;
    return vec;
  } catch { return null; }
}

export function cosineSimilarity(a, b) {
  if (!a || !b || a.length !== b.length) return 0;
  let dot = 0;
  for (let i = 0; i < a.length; i++) dot += a[i] * b[i];
  return Math.max(-1, Math.min(1, dot)); // vectors are unit-normalised
}

export function loadFaceProfile() {
  try {
    const raw = localStorage.getItem(FACE_PROFILE_KEY);
    if (!raw) return null;
    const p = JSON.parse(raw);
    if (p && p.name && Array.isArray(p.vector) && p.vector.length === EMBED_SIZE * EMBED_SIZE) return p;
  } catch {}
  return null;
}

export function saveFaceProfile(vector, name = 'Karim') {
  try {
    localStorage.setItem(FACE_PROFILE_KEY, JSON.stringify({ name, vector, enrolled_at: new Date().toISOString() }));
    return true;
  } catch { return false; }
}

export function clearFaceProfile() {
  try { localStorage.removeItem(FACE_PROFILE_KEY); } catch {}
  return true;
}

export default function useFacePresence({ enabled = false, recognize = false } = {}) {
  const [state, setState] = useState({
    present: false,
    x: 0,
    y: 0,
    size: 0,
    error: null,
    status: 'off',
    identity: null, // 'Karim' | 'unknown' | null (null = not enrolled / recognition off)
    identityConfidence: 0,
    enrolled: false,
  });
  const stateRef = useRef(state);
  stateRef.current = state;
  const lastEmbeddingRef = useRef(null);
  const lastMatchAtRef = useRef(0);
  // retryNonce re-runs the camera effect without toggling `enabled`
  // (v4: the "Camera unavailable" state now has a Retry button).
  const [retryNonce, setRetryNonce] = useState(0);
  const retry = useCallback(() => setRetryNonce((n) => n + 1), []);

  // Enrol the face currently in front of the camera as Karim.
  // Uses the most recent embedding (≤ ~1 s old). Returns true on save.
  function enroll() {
    const vec = lastEmbeddingRef.current;
    if (!vec) return false;
    const ok = saveFaceProfile(vec, 'Karim');
    if (ok) setState((s) => ({ ...s, enrolled: true, identity: 'Karim', identityConfidence: 1 }));
    return ok;
  }

  function forgetIdentity() {
    clearFaceProfile();
    lastEmbeddingRef.current = null;
    setState((s) => ({ ...s, enrolled: false, identity: null, identityConfidence: 0 }));
    return true;
  }

  useEffect(() => {
    if (!enabled) {
      setState({ present: false, x: 0, y: 0, size: 0, error: null, status: 'off', identity: null, identityConfidence: 0, enrolled: !!loadFaceProfile() });
      return undefined;
    }
    let cancelled = false;
    let stream = null;
    let video = null;
    let detector = null;
    let intervalId = 0;
    let sending = false; // never overlap send() calls — cheap 200ms cadence

    setState((s) => ({ ...s, status: 'starting', error: null }));

    (async () => {
      try {
        // Explicit secure-context check (v4): getUserMedia needs https or
        // localhost. lvh.me is NOT a secure context, so the camera/mic
        // must be tested on http://localhost:3000 — say so plainly
        // instead of the browser's generic NotAllowedError.
        if (typeof window !== 'undefined' && window.isSecureContext === false) {
          if (!cancelled) {
            setState((s) => ({
              ...s,
              present: false,
              status: 'no-camera',
              error: 'Not a secure context — camera/mic need https or http://localhost:3000. lvh.me does not work; open http://localhost:3000 instead.',
            }));
          }
          return;
        }
        if (typeof window === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
          if (!cancelled) {
            setState((s) => ({
              ...s,
              present: false,
              status: 'no-camera',
              error: 'Camera API unavailable — open this page over https or http://localhost:3000 (lvh.me does not work).',
            }));
          }
          return;
        }

        // Dynamic import: keeps the MediaPipe bundle out of SSR entirely.
        const { FaceDetection } = await import('@mediapipe/face_detection');
        if (cancelled) return;

        stream = await navigator.mediaDevices.getUserMedia({
          video: { width: 640, height: 480 },
        });
        if (cancelled) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }

        video = document.createElement('video');
        video.muted = true;
        video.playsInline = true;
        video.width = 640;
        video.height = 480;
        video.srcObject = stream;
        await video.play();
        if (cancelled) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }

        detector = new FaceDetection({
          // All model/wasm files vendored locally — no network fetch.
          locateFile: (f) => `/mediapipe/${f}`,
        });
        detector.setOptions({ model: 'short', minDetectionConfidence: 0.5 });
        detector.onResults((results) => {
          if (cancelled) return;
          const det = results?.detections?.[0];
          if (!det?.boundingBox) {
            setState((s) => (s.status === 'seen' ? { ...s, present: false, status: 'no-face', size: 0, identity: null, identityConfidence: 0 } : s));
            return;
          }
          const box = det.boundingBox; // normalized 0..1, centre-based
          // Recognition (opt-in, local only): match ~once a second.
          let identity = null;
          let identityConfidence = 0;
          let enrolled = !!loadFaceProfile();
          if (recognize && video && Date.now() - lastMatchAtRef.current >= 1000) {
            lastMatchAtRef.current = Date.now();
            const vec = faceEmbeddingFromVideo(video, box);
            if (vec) {
              lastEmbeddingRef.current = vec;
              const profile = loadFaceProfile();
              if (profile) {
                const sim = cosineSimilarity(vec, profile.vector);
                identityConfidence = Math.round(sim * 100) / 100;
                identity = sim >= FACE_MATCH_THRESHOLD ? profile.name : 'unknown';
              }
            }
          } else if (recognize) {
            identity = stateRef.current.identity;
            identityConfidence = stateRef.current.identityConfidence;
          }
          setState({
            present: true,
            x: Math.max(-1, Math.min(1, (box.xCenter - 0.5) * 2)),
            y: Math.max(-1, Math.min(1, (box.yCenter - 0.5) * 2)),
            size: Math.max(0, Math.min(1, box.width || 0)),
            error: null,
            status: 'seen',
            identity,
            identityConfidence,
            enrolled,
          });
        });
        await detector.initialize();
        if (cancelled) return;

        // ~200ms cadence (not every frame) — cheap on CPU/battery.
        intervalId = window.setInterval(() => {
          if (cancelled || sending || !detector || !video || video.readyState < 2) return;
          sending = true;
          detector
            .send({ image: video })
            .catch(() => {})
            .finally(() => {
              sending = false;
            });
        }, 200);
        // First result decides seen vs no-face; until then show 'starting'
        // briefly, then fall back to 'no-face' if nothing arrives.
        window.setTimeout(() => {
          if (!cancelled && stateRef.current.status === 'starting') {
            setState((s) => ({ ...s, status: 'no-face' }));
          }
        }, 3000);
      } catch (err) {
        if (cancelled) return;
        const msg = err?.name === 'NotAllowedError'
          ? 'Camera permission denied — allow camera access and retry.'
          : err?.name === 'NotFoundError'
            ? 'No camera found on this device.'
            : `Camera unavailable: ${err?.message || err}`;
        setState((s) => ({ ...s, present: false, status: 'no-camera', error: msg }));
      }
    })();

    // Full cleanup (StrictMode double-mount safe): stop tracks, clear the
    // 200ms interval, close the detector, drop the video element.
    return () => {
      cancelled = true;
      if (intervalId) window.clearInterval(intervalId);
      if (stream) stream.getTracks().forEach((t) => t.stop());
      if (video) {
        video.pause();
        video.srcObject = null;
      }
      if (detector) {
        detector.close().catch(() => {});
        detector = null;
      }
    };
  }, [enabled, recognize, retryNonce]);

  // enroll / forgetIdentity / retry are stable closures over refs; safe to return.
  return { ...state, enroll, forgetIdentity, retry };
}

// Convenience alias: recognition on by default.
export function useFaceRecognition({ enabled = false } = {}) {
  return useFacePresence({ enabled, recognize: true });
}

// Small presentational chip: shows the vision status in Arabic + English.
// When recognition matched Karim, it greets him by name.
export function FaceVisionChip({ status, present, identity }) {
  const seen = status === 'seen' || present;
  const label = seen && identity === 'Karim'
    ? 'أهلاً يا كريم · Welcome back, Karim'
    : seen && identity === 'unknown'
      ? 'وجه غير معروف · Unknown face — hello, guest'
      : seen
        ? 'شايفك يا كريم · I see you, Karim'
    : status === 'no-camera'
      ? 'الكاميرا مش متاحة · Camera unavailable'
      : status === 'starting'
        ? 'بشغّل الكاميرا… · Starting camera…'
        : status === 'off'
          ? 'الرؤية مطفية · Vision off'
          : '…waiting · بستنى أشوفك';
  return (
    <div className={`face-vision-chip${seen ? ' seen' : ''}`} role="status" aria-live="polite">
      <span className={`face-vision-dot${seen ? ' seen' : ''}`} aria-hidden="true" />
      {label}
    </div>
  );
}
