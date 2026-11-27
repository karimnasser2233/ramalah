/**
 * Ramalah VR Room — Three.js scene builder for the Meta Quest 3S.
 *
 * Iron Man JARVIS-lab style: dark metallic room, hexagonal floor,
 * orange (#ff9a3c) + cyan (#00d4ff) HUD glow, arc-reactor ring overhead.
 *
 * PERFORMANCE BUDGET (Quest 3S standalone, target 72fps):
 * - Low-poly everything (planes, torus, icosahedron, points).
 * - MAX 3 lights: 1 ambient + 1 directional + 1 point (reactor).
 * - NO shadows, NO post-processing, NO external assets.
 * - All textures are generated on 2D canvases at runtime.
 * - Six panels, each one 1024x640 CanvasTexture, redrawn only when
 *   their data changes (dirty flag) — never per frame.
 * - Particles / starfield are single THREE.Points draws.
 *
 * INTERACTION
 * - WebXR: renderer.xr enabled, immersive-vr session with
 *   optionalFeatures ['local-floor', 'hand-tracking']. Controllers
 *   (getController 0/1) get a ray line + select events. Hand tracking:
 *   the Quest Browser fires the same `select` events on a pinch, so
 *   pinch works as a click with no extra code; if a session reports an
 *   input source with `.hand`, the mode line says "hand tracking".
 *   There is no hand-mesh rendering (kept out for the perf budget).
 * - Desktop 360°: pointer-drag to look around, click to raycast panels.
 * - Every panel is independently controllable: each panel mesh has its
 *   own CanvasTexture and its own button hit-rects; a raycast hit is
 *   mapped through that panel's UV to canvas pixels, so a button on one
 *   panel can never trigger another panel.
 *
 * CHAT / VOICE
 * - sendChat(text) POSTs to /api/chat (same contract as the orb page),
 *   shows Q/A on the Chat panel, and speaks the reply with
 *   speechSynthesis (muted flag respected, lang ar-EG by default).
 * - Hold-to-talk mic on the Chat panel uses Web Speech API (ar-EG).
 *   If the browser has no SpeechRecognition, the mic button shows a
 *   hint instead of breaking.
 *
 * All network calls are wrapped in try/catch and render honest
 * "unavailable" text on the panel when the backend is unreachable.
 *
 * VR ROOM v2 HOOKS (Batch G #8 / #168 / #184) — WORKING vs SCAFFOLD:
 * WORKING: voice-command hook (handleVoiceCommand: status / mute /
 *   dashboard / agent / time, Arabic + English, from the mic transcript
 *   or typed; unrecognised speech still goes to chat); team-agent
 *   avatars as named 3D figures standing in the room (highlight follows
 *   the active agent); phone live-screen toggle (polls /api/phone
 *   screenshot every 2.5 s); REAL controls on the Status panel
 *   (Restart brain / Restart orb / Mute call the same /api/supervisor
 *   routes as the dashboard, #184) — all of these work from the desktop
 *   360-degree fallback too, no headset needed.
 * SCAFFOLD: true live phone video — the phone panel tries
 *   /api/phone-stream first (Batch B's 127.0.0.1:8765/stream.mjpg,
 *   still frames at ~2.5 fps, NOT live video — the real-time view is
 *   the scrcpy window itself) and falls back to 2.5 s screenshot
 *   polling when the serve endpoint is not running
 *   (see orb-ui/lib/phone-stream.js for the contract); full WebXR hand
 *   tracking beyond pinch-as-click (hand meshes, grab gestures) is
 *   still out of scope for this batch.
 */

import * as THREE from 'three';

const ORANGE = '#ff9a3c';
const CYAN = '#00d4ff';
const PANEL_W = 1024;
const PANEL_H = 640;

const AGENTS = [
  { name: 'Sherif', ar: 'شريف', role: 'Researcher', roleAr: 'باحث' },
  { name: 'Mazen', ar: 'مازن', role: 'Developer', roleAr: 'مطوّر' },
  { name: "Mo'men", ar: 'مؤمن', role: 'Content', roleAr: 'محتوى' },
  { name: 'Ahmed', ar: 'أحمد', role: 'Support', roleAr: 'دعم' },
];

const QUICK_PROMPTS = [
  { ar: 'ما حالة النظام؟', en: 'System status?' },
  { ar: 'لخّص آخر ما في الذاكرة', en: 'Summarise memory' },
  { ar: 'ما الجديد اليوم؟', en: "What's new today?" },
];

const isArabic = (s) => /[\u0600-\u06FF]/.test(s || '');

function makeCanvas(w, h) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  return c;
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

/** Word-wrap text to a max width; returns array of lines. */
function wrapText(ctx, text, maxWidth) {
  const words = String(text || '').split(/\s+/).filter(Boolean);
  const lines = [];
  let line = '';
  for (const word of words) {
    const test = line ? `${line} ${word}` : word;
    if (ctx.measureText(test).width > maxWidth && line) {
      lines.push(line);
      line = word;
    } else {
      line = test;
    }
  }
  if (line) lines.push(line);
  return lines;
}

/** Draw one line, RTL-aware: Arabic lines align right with direction rtl. */
function drawLine(ctx, text, x, y, maxWidth) {
  const arabic = isArabic(text);
  ctx.save();
  ctx.direction = arabic ? 'rtl' : 'ltr';
  ctx.textAlign = arabic ? 'right' : 'left';
  ctx.fillText(text, arabic ? x + maxWidth : x, y, maxWidth);
  ctx.restore();
}

function hexFloorTexture() {
  const c = makeCanvas(256, 256);
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#0a0e14';
  ctx.fillRect(0, 0, 256, 256);
  ctx.strokeStyle = 'rgba(0, 212, 255, 0.35)';
  ctx.lineWidth = 2;
  const r = 32;
  const w = Math.sqrt(3) * r;
  for (let row = -1; row < 5; row++) {
    for (let col = -1; col < 5; col++) {
      const cx = col * w + (row % 2 ? w / 2 : 0) + 16;
      const cy = row * r * 1.5 + 16;
      ctx.beginPath();
      for (let i = 0; i < 6; i++) {
        const a = (Math.PI / 3) * i + Math.PI / 6;
        const px = cx + r * 0.86 * Math.cos(a);
        const py = cy + r * 0.86 * Math.sin(a);
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.stroke();
    }
  }
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(10, 10);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function wallTexture() {
  const c = makeCanvas(512, 256);
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#070a10';
  ctx.fillRect(0, 0, 512, 256);
  ctx.strokeStyle = 'rgba(255, 154, 60, 0.16)';
  ctx.lineWidth = 2;
  for (let x = 0; x <= 512; x += 64) {
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, 256);
    ctx.stroke();
  }
  ctx.strokeStyle = 'rgba(0, 212, 255, 0.22)';
  ctx.beginPath();
  ctx.moveTo(0, 40);
  ctx.lineTo(512, 40);
  ctx.moveTo(0, 216);
  ctx.lineTo(512, 216);
  ctx.stroke();
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(6, 1);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function particleTexture() {
  const c = makeCanvas(64, 64);
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
  g.addColorStop(0, 'rgba(255,255,255,1)');
  g.addColorStop(0.4, 'rgba(0,212,255,0.7)');
  g.addColorStop(1, 'rgba(0,212,255,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 64, 64);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/**
 * initRoom(canvas, callbacks)
 * callbacks: { onMode(mode), onXrSupport(bool), onLog(msg),
 *              onVoiceCommand(cmd, handled), onControl(result),
 *              getLang() -> 'ar' | 'en' }
 * Returns { dispose, setSpeaking, setPresence, sendChat, enterVR,
 *           exitVR, setMuted, setLang, getState, runVoiceCommand }.
 */
export async function initRoom(canvas, callbacks = {}) {
  const log = (m) => {
    try {
      callbacks.onLog && callbacks.onLog(m);
    } catch {}
  };

  // ---------- renderer / scene / camera ----------
  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: true,
    powerPreference: 'high-performance',
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(canvas.clientWidth || window.innerWidth, canvas.clientHeight || window.innerHeight);
  renderer.xr.enabled = true;
  renderer.xr.setReferenceSpaceType('local-floor');
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.1;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x02040a);
  scene.fog = new THREE.FogExp2(0x02040a, 0.028);

  const camera = new THREE.PerspectiveCamera(
    70,
    (canvas.clientWidth || window.innerWidth) / (canvas.clientHeight || window.innerHeight),
    0.1,
    100,
  );
  camera.position.set(0, 0, 0);
  // Rig carries yaw (desktop drag) so the headset pose stays relative.
  const rig = new THREE.Group();
  rig.position.set(0, 1.6, 0);
  rig.add(camera);
  scene.add(rig);

  // ---------- lights: exactly 3 (ambient + directional + point) ----------
  scene.add(new THREE.AmbientLight(0x88aaff, 0.55));
  const dirLight = new THREE.DirectionalLight(0xffffff, 1.1);
  dirLight.position.set(2, 5, 2);
  scene.add(dirLight);
  const reactorLight = new THREE.PointLight(0xff9a3c, 45, 14, 2);
  reactorLight.position.set(0, 3.1, 0);
  scene.add(reactorLight);

  const disposables = [];
  const track = (o) => {
    disposables.push(o);
    return o;
  };

  // ---------- room shell ----------
  const floor = new THREE.Mesh(
    track(new THREE.CircleGeometry(9, 48)),
    track(
      new THREE.MeshStandardMaterial({
        map: hexFloorTexture(),
        color: 0xffffff,
        roughness: 0.85,
        metalness: 0.35,
      }),
    ),
  );
  floor.rotation.x = -Math.PI / 2;
  scene.add(floor);

  const wall = new THREE.Mesh(
    track(new THREE.CylinderGeometry(9, 9, 5.5, 48, 1, true)),
    track(
      new THREE.MeshBasicMaterial({
        map: wallTexture(),
        side: THREE.BackSide,
        transparent: true,
        opacity: 0.85,
      }),
    ),
  );
  wall.position.y = 2.75;
  scene.add(wall);

  // Floor console ring (cyan).
  const floorRing = new THREE.Mesh(
    track(new THREE.TorusGeometry(1.35, 0.02, 8, 64)),
    track(new THREE.MeshBasicMaterial({ color: 0x00d4ff })),
  );
  floorRing.rotation.x = Math.PI / 2;
  floorRing.position.y = 0.02;
  scene.add(floorRing);

  // ---------- arc-reactor ring overhead ----------
  const reactorGroup = new THREE.Group();
  reactorGroup.position.set(0, 3.2, 0);
  const reactorOuter = new THREE.Mesh(
    track(new THREE.TorusGeometry(0.95, 0.07, 12, 64)),
    track(
      new THREE.MeshStandardMaterial({
        color: 0x331a00,
        emissive: 0xff9a3c,
        emissiveIntensity: 2.2,
        roughness: 0.4,
        metalness: 0.6,
      }),
    ),
  );
  reactorOuter.rotation.x = Math.PI / 2;
  const reactorInner = new THREE.Mesh(
    track(new THREE.TorusGeometry(0.55, 0.045, 12, 64)),
    track(
      new THREE.MeshStandardMaterial({
        color: 0x00222e,
        emissive: 0x00d4ff,
        emissiveIntensity: 2.6,
        roughness: 0.4,
        metalness: 0.6,
      }),
    ),
  );
  reactorInner.rotation.x = Math.PI / 2;
  const reactorCore = new THREE.Mesh(
    track(new THREE.CircleGeometry(0.3, 32)),
    track(
      new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.95 }),
    ),
  );
  reactorCore.rotation.x = Math.PI / 2;
  reactorCore.position.y = -0.02;
  reactorGroup.add(reactorOuter, reactorInner, reactorCore);
  scene.add(reactorGroup);

  // ---------- particles + starfield (single draw each) ----------
  const spriteTex = particleTexture();
  function makePoints(count, spread, yMin, yMax, color, size) {
    const pos = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const r = Math.random() * spread;
      const a = Math.random() * Math.PI * 2;
      pos[i * 3] = Math.cos(a) * r;
      pos[i * 3 + 1] = yMin + Math.random() * (yMax - yMin);
      pos[i * 3 + 2] = Math.sin(a) * r;
    }
    const geo = track(new THREE.BufferGeometry());
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    const mat = track(
      new THREE.PointsMaterial({
        color,
        size,
        map: spriteTex,
        transparent: true,
        opacity: 0.85,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        sizeAttenuation: true,
      }),
    );
    return new THREE.Points(geo, mat);
  }
  const particles = makePoints(320, 6.5, 0.2, 4.5, 0x00d4ff, 0.05);
  scene.add(particles);
  const stars = makePoints(600, 30, -2, 18, 0xffffff, 0.12);
  scene.add(stars);

  // ---------- central orb (pulses while Ramalah speaks) ----------
  const orb = new THREE.Mesh(
    track(new THREE.IcosahedronGeometry(0.26, 1)),
    track(
      new THREE.MeshStandardMaterial({
        color: 0x06222e,
        emissive: 0x00d4ff,
        emissiveIntensity: 1.6,
        roughness: 0.25,
        metalness: 0.4,
        flatShading: true,
      }),
    ),
  );
  orb.position.set(0, 1.55, -1.5);
  scene.add(orb);
  const orbHalo = new THREE.Mesh(
    track(new THREE.TorusGeometry(0.42, 0.012, 8, 64)),
    track(new THREE.MeshBasicMaterial({ color: 0xff9a3c })),
  );
  orbHalo.position.copy(orb.position);
  scene.add(orbHalo);

  // =====================================================================
  // PANELS — six floating holograms in an arc ~2.5 m in front of the user
  // =====================================================================
  const state = {
    lang: 'ar',
    muted: false,
    activeAgent: null, // null = general Ramalah
    lastQ: '',
    lastA: '',
    thinking: false,
    micState: 'idle', // idle | listening | unsupported
    micHint: '',
    status: null,
    statusError: '',
    statusUpdatedAt: '',
    memory: [],
    memoryError: '',
    phoneInfo: '',
    phoneImg: null, // HTMLImageElement for the last screenshot
    phoneError: '',
    phoneLive: false, // live-screen polling on/off (#168)
    phoneLiveTimer: null,
    phoneStreamMode: '', // 'stream' | 'poll' | '' — how the live screen arrives
    controlMsg: '', // last real-control result (#184)
    lastVoiceCommand: '',
    presence: 'awake',
    speakingAmp: 0,
    xrMode: 'desktop',
    handTracking: false,
  };

  // --- panel drawing helpers (shared) ---
  function panelBase(ctx, titleEn, titleAr, accent) {
    ctx.clearRect(0, 0, PANEL_W, PANEL_H);
    const g = ctx.createLinearGradient(0, 0, 0, PANEL_H);
    g.addColorStop(0, 'rgba(6, 18, 30, 0.96)');
    g.addColorStop(1, 'rgba(2, 8, 16, 0.96)');
    ctx.fillStyle = g;
    roundRect(ctx, 4, 4, PANEL_W - 8, PANEL_H - 8, 28);
    ctx.fill();
    ctx.strokeStyle = accent;
    ctx.lineWidth = 4;
    ctx.shadowColor = accent;
    ctx.shadowBlur = 18;
    roundRect(ctx, 4, 4, PANEL_W - 8, PANEL_H - 8, 28);
    ctx.stroke();
    ctx.shadowBlur = 0;
    // header
    ctx.fillStyle = accent;
    ctx.font = 'bold 40px system-ui, sans-serif';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'alphabetic';
    ctx.fillText(titleEn, 36, 62);
    ctx.font = 'bold 34px system-ui, sans-serif';
    ctx.direction = 'rtl';
    ctx.textAlign = 'right';
    ctx.fillText(titleAr, PANEL_W - 36, 62);
    ctx.direction = 'ltr';
    ctx.textAlign = 'left';
    ctx.strokeStyle = 'rgba(255,255,255,0.18)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(36, 84);
    ctx.lineTo(PANEL_W - 36, 84);
    ctx.stroke();
  }

  function drawButton(ctx, btn) {
    const active = btn.active;
    ctx.save();
    roundRect(ctx, btn.x, btn.y, btn.w, btn.h, 14);
    ctx.fillStyle = active ? 'rgba(255,154,60,0.35)' : 'rgba(0,212,255,0.14)';
    ctx.fill();
    ctx.strokeStyle = active ? ORANGE : CYAN;
    ctx.lineWidth = active ? 4 : 2.5;
    ctx.shadowColor = active ? ORANGE : CYAN;
    ctx.shadowBlur = active ? 16 : 8;
    ctx.stroke();
    ctx.shadowBlur = 0;
    ctx.fillStyle = active ? '#ffd9a8' : '#eaf8ff';
    ctx.font = `bold ${btn.fontSize || 30}px system-ui, sans-serif`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    const label = btn.labelAr && state.lang === 'ar' ? btn.labelAr : btn.label;
    ctx.fillText(label, btn.x + btn.w / 2, btn.y + btn.h / 2 + 2, btn.w - 20);
    ctx.restore();
  }

  function drawBodyText(ctx, lines, x, y, maxWidth, fontPx, color, lineGap) {
    ctx.fillStyle = color;
    ctx.font = `${fontPx}px system-ui, sans-serif`;
    ctx.textBaseline = 'alphabetic';
    let cy = y;
    for (const line of lines) {
      drawLine(ctx, line, x, cy, maxWidth);
      cy += lineGap;
    }
    return cy;
  }

  function unavailable(ctx, y) {
    drawBodyText(
      ctx,
      wrapText(ctx, 'غير متاح — الباك-إند لا يرد / unavailable — backend not responding', PANEL_W - 72),
      36, y, PANEL_W - 72, 30, '#ff8a7a', 42,
    );
  }

  // --- per-panel draw functions (each rebuilds its own buttons list) ---
  function drawChat(ctx, panel) {
    panelBase(ctx, 'CHAT', 'المحادثة', CYAN);
    const btns = [];
    let y = 108;
    // active agent chip
    const agentLabel = state.activeAgent
      ? `Agent: ${state.activeAgent}  •  الوكيل: ${state.activeAgent}`
      : 'Agent: Ramalah (general)  •  رمالة (عام)';
    drawBodyText(ctx, [agentLabel], 36, y + 22, PANEL_W - 72, 28, ORANGE, 36);
    y += 52;
    // last Q / A
    if (state.lastQ) {
      drawBodyText(ctx, wrapText(ctx, `You / أنت: ${state.lastQ}`, PANEL_W - 72), 36, y + 24, PANEL_W - 72, 29, '#9fd8ef', 38);
      y += wrapText(ctx, `You / أنت: ${state.lastQ}`, PANEL_W - 72).length * 38 + 8;
    }
    if (state.thinking) {
      drawBodyText(ctx, ['Ramalah is thinking…  •  رمالة يفكّر…'], 36, y + 24, PANEL_W - 72, 29, '#ffd9a8', 38);
      y += 46;
    } else if (state.lastA) {
      const lines = wrapText(ctx, `Ramalah: ${state.lastA}`, PANEL_W - 72).slice(0, 4);
      drawBodyText(ctx, lines, 36, y + 24, PANEL_W - 72, 29, '#eaf8ff', 38);
      y += lines.length * 38 + 8;
    } else {
      drawBodyText(ctx, ['Ask me anything — اسألني أي شيء'], 36, y + 24, PANEL_W - 72, 29, '#7fb6c9', 38);
      y += 46;
    }
    // quick prompts (3 stacked buttons)
    const qy = 400;
    QUICK_PROMPTS.forEach((q, i) => {
      const b = {
        id: `quick-${i}`, x: 36, y: qy + i * 56, w: PANEL_W - 72, h: 46,
        label: q.en, labelAr: q.ar, fontSize: 27, action: () => sendChat(q.ar),
      };
      btns.push(b);
      drawButton(ctx, b);
    });
    // mic hold-to-talk
    const mic = {
      id: 'mic', x: 36, y: 576, w: PANEL_W - 72, h: 48,
      label: state.micState === 'listening' ? '● Listening… release to send' : '🎙 Hold to talk — اضغط وتحدّث',
      labelAr: state.micState === 'listening' ? '● أستمع… ارفع للإرسال' : '🎙 اضغط وتحدّث',
      fontSize: 28, active: state.micState === 'listening',
      onPress: () => startListening(), onRelease: () => stopListening(),
    };
    btns.push(mic);
    drawButton(ctx, mic);
    if (state.micHint) {
      drawBodyText(ctx, [state.micHint], 36, 570, PANEL_W - 72, 24, '#ff8a7a', 30);
    }
    panel.buttons = btns;
  }

  function drawStatus(ctx, panel) {
    panelBase(ctx, 'STATUS', 'الحالة', CYAN);
    const btns = [];
    const refresh = {
      id: 'refresh-status', x: PANEL_W - 236, y: 104, w: 200, h: 44,
      label: 'Refresh', labelAr: 'تحديث', fontSize: 26,
      action: () => fetchStatus(true),
    };
    btns.push(refresh);
    drawButton(ctx, refresh);
    // REAL CONTROLS (#184): same /api/supervisor routes as the dashboard.
    const controls = [
      { id: 'restart-brain', label: 'Restart brain', labelAr: 'إعادة تشغيل المخ', action: () => controlAction('restart', 'brain') },
      { id: 'restart-orb', label: 'Restart orb', labelAr: 'إعادة تشغيل الأورب', action: () => controlAction('restart', 'orb') },
      { id: 'mute-voice', label: 'Mute voice', labelAr: 'كتم الصوت', action: () => controlAction('mute', null) },
    ];
    controls.forEach((c, i) => {
      const b = { ...c, x: 36 + i * 244, y: 104, w: 224, h: 44, fontSize: 24 };
      btns.push(b);
      drawButton(ctx, b);
    });
    if (state.controlMsg) {
      drawBodyText(ctx, [state.controlMsg], 36, 160, PANEL_W - 72, 24, '#ffd9a8', 30);
    }
    let y = 186;
    if (state.statusError) {
      unavailable(ctx, y + 30);
    } else if (state.status) {
      const s = state.status;
      const rows = [
        ['Brain', s.brain?.status, s.brain?.detail],
        ['Phone', s.phone?.status, s.phone?.detail],
        ['Orb', s.orb, ''],
        ['Ollama', s.ollama, ''],
        ['Telegram', s.telegram, ''],
        ['Voice', s.voice, ''],
        ['Gestures', s.gestures, ''],
        ['Calls', s.calls, ''],
      ];
      ctx.font = '30px system-ui, sans-serif';
      for (const [name, val, detail] of rows) {
        const v = String(val || 'unknown');
        const good = /running|connected|on-demand/i.test(v);
        ctx.fillStyle = good ? '#3dff9e' : '#ff8a7a';
        ctx.beginPath();
        ctx.arc(56, y + 12, 10, 0, Math.PI * 2);
        ctx.fill();
        drawBodyText(ctx, [`${name}: ${v}${detail ? ` — ${detail}` : ''}`], 80, y + 24, PANEL_W - 120, 29, '#eaf8ff', 38);
        y += 46;
      }
      if (state.statusUpdatedAt) {
        drawBodyText(ctx, [`Updated ${state.statusUpdatedAt}  •  آخر تحديث`], 36, y + 20, PANEL_W - 72, 24, '#7fb6c9', 30);
      }
    } else {
      drawBodyText(ctx, ['Loading…  •  جارٍ التحميل…'], 36, y + 30, PANEL_W - 72, 29, '#7fb6c9', 38);
    }
    panel.buttons = btns;
  }

  function drawPhone(ctx, panel) {
    panelBase(ctx, 'PHONE', 'الهاتف', ORANGE);
    const btns = [];
    const defs = [
      { id: 'battery', label: 'Battery', labelAr: 'البطارية', action: () => phoneAction('battery') },
      { id: 'lock', label: 'Lock', labelAr: 'قفل', action: () => phoneAction('lock') },
      { id: 'unlock', label: 'Unlock', labelAr: 'فتح', action: () => phoneAction('unlock') },
      { id: 'screenshot', label: 'Screenshot', labelAr: 'لقطة شاشة', action: () => phoneAction('screenshot') },
    ];
    defs.forEach((d, i) => {
      const b = {
        ...d, x: 36 + i * 244, y: 108, w: 224, h: 52, fontSize: 27,
      };
      btns.push(b);
      drawButton(ctx, b);
    });
    // Live screen (#168): scrcpy stream when Batch B lands it, else
    // 2.5 s screenshot polling. The mode line says which one it is.
    const liveBtn = {
      id: 'live-toggle', x: 36, y: 168, w: 452, h: 52, fontSize: 26,
      label: state.phoneLive ? '● LIVE — stop' : '▶ Live screen',
      labelAr: state.phoneLive ? '● مباشر — إيقاف' : '▶ شاشة مباشرة',
      active: state.phoneLive,
      action: () => togglePhoneLive(),
    };
    btns.push(liveBtn);
    drawButton(ctx, liveBtn);
    if (state.phoneLive && state.phoneStreamMode) {
      drawBodyText(ctx, [`live via ${state.phoneStreamMode === 'stream' ? 'scrcpy stream' : 'screenshot polling (~2.5 s) — scrcpy stream not available yet'}`], 504, 200, PANEL_W - 540, 24, '#7fb6c9', 30);
    }
    let y = 232;
    if (state.phoneError) {
      drawBodyText(ctx, wrapText(ctx, state.phoneError, PANEL_W - 72), 36, y + 24, PANEL_W - 72, 28, '#ff8a7a', 38);
      y += 50;
    } else if (state.phoneInfo) {
      const lines = wrapText(ctx, state.phoneInfo, PANEL_W - 72).slice(0, 3);
      drawBodyText(ctx, lines, 36, y + 24, PANEL_W - 72, 28, '#eaf8ff', 38);
      y += lines.length * 38 + 8;
    } else {
      drawBodyText(ctx, ['Tap a button — اضغط زرًا'], 36, y + 24, PANEL_W - 72, 28, '#7fb6c9', 38);
      y += 50;
    }
    // screenshot image area (drawn only if a screenshot was fetched)
    if (state.phoneImg) {
      const iw = 420;
      const ih = Math.round((iw * state.phoneImg.height) / Math.max(1, state.phoneImg.width));
      const h = Math.min(ih, 300);
      const w = Math.round((h * state.phoneImg.width) / Math.max(1, state.phoneImg.height));
      ctx.save();
      ctx.strokeStyle = CYAN;
      ctx.lineWidth = 3;
      ctx.strokeRect(36, y + 8, w, h);
      ctx.drawImage(state.phoneImg, 36, y + 8, w, h);
      ctx.restore();
    }
    panel.buttons = btns;
  }

  function drawTeam(ctx, panel) {
    panelBase(ctx, 'TEAM', 'الفريق', ORANGE);
    const btns = [];
    AGENTS.forEach((a, i) => {
      const col = i % 2;
      const row = Math.floor(i / 2);
      const x = 36 + col * 484;
      const y = 112 + row * 240;
      const active = state.activeAgent === a.name;
      const b = {
        id: `agent-${a.name}`, x, y, w: 452, h: 214, active,
        label: `${a.name} — ${a.role}`, labelAr: `${a.ar} — ${a.roleAr}`,
        fontSize: 30, action: () => setActiveAgent(a.name),
      };
      btns.push(b);
      // card body (drawn by drawButton as the frame) + subtitle
      drawButton(ctx, b);
      ctx.fillStyle = active ? '#ffd9a8' : '#9fd8ef';
      ctx.font = '26px system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText(
        active ? '● ACTIVE — الوكيل الحالي' : 'Tap to activate — اضغط للتفعيل',
        x + 226, y + 150,
      );
      ctx.fillText(a.roleAr, x + 226, y + 190);
      ctx.textAlign = 'left';
    });
    panel.buttons = btns;
  }

  function drawMemory(ctx, panel) {
    panelBase(ctx, 'MEMORY', 'الذاكرة', CYAN);
    const btns = [];
    const refresh = {
      id: 'refresh-memory', x: PANEL_W - 236, y: 104, w: 200, h: 44,
      label: 'Refresh', labelAr: 'تحديث', fontSize: 26,
      action: () => fetchMemory(true),
    };
    btns.push(refresh);
    drawButton(ctx, refresh);
    let y = 150;
    if (state.memoryError) {
      unavailable(ctx, y);
    } else if (!state.memory.length) {
      drawBodyText(ctx, ['No facts yet — لا توجد حقائق بعد'], 36, y + 24, PANEL_W - 72, 29, '#7fb6c9', 38);
    } else {
      ctx.font = '27px system-ui, sans-serif';
      for (const f of state.memory.slice(0, 7)) {
        const lines = wrapText(ctx, `• ${f.text || ''}`, PANEL_W - 72).slice(0, 2);
        drawBodyText(ctx, lines, 36, y + 22, PANEL_W - 72, 27, '#eaf8ff', 36);
        y += lines.length * 36 + 8;
        if (f.added) {
          drawBodyText(ctx, [`  ${f.added}${f.source ? ` — ${f.source}` : ''}`], 36, y + 4, PANEL_W - 72, 22, '#7fb6c9', 28);
          y += 30;
        }
        if (y > 580) break;
      }
    }
    panel.buttons = btns;
  }

  function drawClock(ctx, panel) {
    panelBase(ctx, 'CLOCK', 'الساعة', CYAN);
    const btns = [];
    const now = new Date();
    const timeAr = now.toLocaleTimeString('ar-EG', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    const timeEn = now.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    const dateAr = now.toLocaleDateString('ar-EG', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
    const dateEn = now.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
    ctx.fillStyle = '#eaf8ff';
    ctx.font = 'bold 120px system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.shadowColor = CYAN;
    ctx.shadowBlur = 24;
    ctx.fillText(timeEn, PANEL_W / 2, 280);
    ctx.shadowBlur = 0;
    ctx.font = 'bold 44px system-ui, sans-serif';
    ctx.fillStyle = ORANGE;
    ctx.fillText(timeAr, PANEL_W / 2, 350);
    ctx.font = '32px system-ui, sans-serif';
    ctx.fillStyle = '#9fd8ef';
    ctx.fillText(dateEn, PANEL_W / 2, 440);
    ctx.direction = 'rtl';
    ctx.fillText(dateAr, PANEL_W / 2, 500);
    ctx.direction = 'ltr';
    ctx.textAlign = 'left';
    ctx.font = '26px system-ui, sans-serif';
    ctx.fillStyle = '#7fb6c9';
    ctx.textAlign = 'center';
    ctx.fillText('RAMALAH • JARVIS LAB • Cairo time — توقيت القاهرة', PANEL_W / 2, 580);
    ctx.textAlign = 'left';
    panel.buttons = btns;
  }

  // --- panel objects ---
  const panelDefs = [
    { id: 'chat', draw: drawChat, accent: CYAN },
    { id: 'status', draw: drawStatus, accent: CYAN },
    { id: 'phone', draw: drawPhone, accent: ORANGE },
    { id: 'team', draw: drawTeam, accent: ORANGE },
    { id: 'memory', draw: drawMemory, accent: CYAN },
    { id: 'clock', draw: drawClock, accent: CYAN },
  ];

  const panels = [];
  const panelMeshes = [];
  // Arc ~2.5 m in front of the user, spread across the field of view.
  const anglesDeg = [-62, -37, -12, 12, 37, 62];
  panelDefs.forEach((def, i) => {
    const c = makeCanvas(PANEL_W, PANEL_H);
    const ctx = c.getContext('2d');
    const tex = track(new THREE.CanvasTexture(c));
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
    const mat = track(
      new THREE.MeshBasicMaterial({
        map: tex,
        transparent: true,
        opacity: 0.97,
        side: THREE.DoubleSide,
      }),
    );
    const mesh = new THREE.Mesh(track(new THREE.PlaneGeometry(1.5, 0.94)), mat);
    const a = (anglesDeg[i] * Math.PI) / 180;
    mesh.position.set(Math.sin(a) * 2.5, 1.62, -Math.cos(a) * 2.5);
    mesh.lookAt(0, 1.62, 0);
    // Slight tilt back for a hologram feel.
    mesh.rotateX(-0.04);
    scene.add(mesh);
    const panel = { ...def, canvas: c, ctx, tex, mesh, buttons: [], dirty: true };
    panels.push(panel);
    panelMeshes.push(mesh);
    mesh.userData.panel = panel;
  });

  // Team-agent avatars (#8): one simple standing figure per agent
  // (cylinder body + sphere head + name sprite), in a row behind the
  // panels. Low-poly on purpose — the Quest perf budget allows it.
  // The active agent's figure glows orange; the rest stay cyan-grey.
  const avatarRefs = {};
  function makeAgentAvatars() {
    AGENTS.forEach((a, i) => {
      const g = new THREE.Group();
      const x = (i - 1.5) * 1.1;
      const bodyMat = track(new THREE.MeshStandardMaterial({ color: 0x0e3a4a, roughness: 0.6, metalness: 0.4 }));
      const body = new THREE.Mesh(track(new THREE.CylinderGeometry(0.16, 0.22, 0.85, 12)), bodyMat);
      body.position.y = 0.45;
      g.add(body);
      const headMat = track(new THREE.MeshStandardMaterial({ color: 0x9beaff, roughness: 0.35, metalness: 0.2, emissive: 0x062a3a }));
      const head = new THREE.Mesh(track(new THREE.SphereGeometry(0.15, 16, 12)), headMat);
      head.position.y = 1.05;
      g.add(head);
      const label = makeTextSprite(`${a.name} · ${a.ar}`, '#00d4ff');
      label.position.y = 1.45;
      label.scale.set(0.9, 0.22, 1);
      g.add(label);
      g.position.set(x, 0, -3.4);
      scene.add(g);
      avatarRefs[a.name] = { group: g, bodyMat, headMat };
    });
  }
  function makeTextSprite(text, color) {
    const c = document.createElement('canvas');
    c.width = 512; c.height = 128;
    const ctx = c.getContext('2d');
    ctx.fillStyle = 'rgba(2,6,12,0.85)';
    ctx.fillRect(0, 0, 512, 128);
    ctx.fillStyle = color;
    ctx.font = 'bold 52px system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, 256, 64);
    const tex = track(new THREE.CanvasTexture(c));
    tex.colorSpace = THREE.SRGBColorSpace;
    const mat = track(new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false }));
    return new THREE.Sprite(mat);
  }
  function highlightAgentAvatar(name) {
    for (const [n, ref] of Object.entries(avatarRefs)) {
      const active = n === name;
      ref.bodyMat.color.setHex(active ? 0xff9a3c : 0x0e3a4a);
      ref.headMat.emissive.setHex(active ? 0x7a3c00 : 0x062a3a);
      ref.group.scale.setScalar(active ? 1.12 : 1);
    }
  }
  makeAgentAvatars();

  function redrawPanel(panel) {
    try {
      panel.draw(panel.ctx, panel);
      panel.tex.needsUpdate = true;
      panel.dirty = false;
    } catch (e) {
      log(`panel ${panel.id} draw failed: ${e.message}`);
    }
  }
  function redrawAll() {
    panels.forEach(redrawPanel);
  }
  function panelById(id) {
    return panels.find((p) => p.id === id);
  }

  // =====================================================================
  // NETWORK — all behind try/catch, honest "unavailable" on failure
  // =====================================================================
  let disposed = false;

  async function fetchStatus(manual) {
    try {
      const res = await fetch('/api/status');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (disposed) return;
      state.status = data;
      state.statusError = '';
      state.statusUpdatedAt = new Date().toLocaleTimeString('en-GB');
    } catch (e) {
      if (disposed) return;
      state.status = null;
      state.statusError = e.message || 'unavailable';
    }
    redrawPanel(panelById('status'));
    void manual;
  }

  async function fetchMemory(manual) {
    try {
      const res = await fetch('/api/memory');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (disposed) return;
      state.memory = Array.isArray(data.facts) ? data.facts : [];
      state.memoryError = '';
    } catch (e) {
      if (disposed) return;
      state.memory = [];
      state.memoryError = e.message || 'unavailable';
    }
    redrawPanel(panelById('memory'));
    void manual;
  }

  async function phoneAction(action) {
    state.phoneInfo = `${action}…`;
    state.phoneError = '';
    redrawPanel(panelById('phone'));
    try {
      const res = await fetch('/api/phone', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
      if (disposed) return;
      state.phoneInfo = data.output
        ? `${action}: ${String(data.output).slice(0, 220)}`
        : `${action}: OK`;
      if (data.image) {
        const img = new Image();
        img.onload = () => {
          if (disposed) return;
          state.phoneImg = img;
          redrawPanel(panelById('phone'));
        };
        img.onerror = () => {
          state.phoneError = 'Screenshot image failed to load';
          redrawPanel(panelById('phone'));
        };
        img.src = data.image;
      }
    } catch (e) {
      if (disposed) return;
      state.phoneInfo = '';
      state.phoneError = `${action} failed: ${e.message || 'unavailable'} — غير متاح`;
    }
    redrawPanel(panelById('phone'));
  }

  // Live phone screen (#168): prefer the scrcpy stream, fall back to
  // screenshot polling. Touch injection is NOT done here — taps go
  // through /api/phone (Batch B's transport) via phoneAction('tap').
  async function phoneStreamAvailable() {
    try {
      const res = await fetch('/api/phone-stream', { method: 'HEAD' });
      return res.ok;
    } catch { return false; }
  }

  function togglePhoneLive() {
    if (state.phoneLive) {
      state.phoneLive = false;
      if (state.phoneLiveTimer) { clearInterval(state.phoneLiveTimer); state.phoneLiveTimer = null; }
      state.phoneStreamMode = '';
      redrawPanel(panelById('phone'));
      return;
    }
    state.phoneLive = true;
    state.phoneStreamMode = 'poll';
    redrawPanel(panelById('phone'));
    phoneStreamAvailable().then((ok) => {
      if (disposed || !state.phoneLive) return;
      if (ok) {
        state.phoneStreamMode = 'stream';
        const img = new Image();
        img.onload = () => { if (!disposed) { state.phoneImg = img; redrawPanel(panelById('phone')); } };
        img.src = '/api/phone-stream';
        redrawPanel(panelById('phone'));
      }
    });
    phoneAction('screenshot');
    state.phoneLiveTimer = setInterval(() => {
      if (disposed || !state.phoneLive || state.phoneStreamMode === 'stream') return;
      phoneAction('screenshot');
    }, 2500);
  }

  // Real controls (#184): restart a component via the supervisor API,
  // or mute the voice loop locally. Result is shown on the Status panel.
  async function controlAction(action, component) {
    if (action === 'mute') {
      try { callbacks.onControl && callbacks.onControl({ action: 'mute' }); } catch {}
      setMuted(true);
      state.controlMsg = 'Voice muted — تم كتم الصوت';
      redrawPanel(panelById('status'));
      return;
    }
    state.controlMsg = `${action} ${component}…`;
    redrawPanel(panelById('status'));
    try {
      const res = await fetch('/api/supervisor', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, component }),
      });
      const data = await res.json().catch(() => ({}));
      if (disposed) return;
      state.controlMsg = data.ok
        ? `${component} restarted (PID ${data.pid || '?'}) — تمت إعادة التشغيل`
        : `${component}: ${data.error || 'failed'} — فشل`;
      try { callbacks.onControl && callbacks.onControl({ action, component, ok: !!data.ok }); } catch {}
    } catch (e) {
      if (disposed) return;
      state.controlMsg = `${component} failed: ${e.message || 'unreachable'} — غير متاح`;
    }
    redrawPanel(panelById('status'));
  }

  // =====================================================================
  // CHAT + TTS + VOICE
  // =====================================================================
  let recog = null;
  let ampTimer = null;

  function setSpeaking(amp) {
    state.speakingAmp = amp;
  }

  function speak(text) {
    if (state.muted || !('speechSynthesis' in window) || !text) {
      setSpeaking(0);
      return;
    }
    try {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = state.lang === 'ar' ? 'ar-EG' : 'en-US';
      u.onstart = () => {
        setSpeaking(0.6);
        clearInterval(ampTimer);
        ampTimer = setInterval(() => {
          setSpeaking(0.35 + Math.random() * 0.6);
        }, 180);
      };
      const stop = () => {
        clearInterval(ampTimer);
        setSpeaking(0);
      };
      u.onend = stop;
      u.onerror = stop;
      window.speechSynthesis.speak(u);
    } catch {
      setSpeaking(0);
    }
  }

  // Voice-command hook (Batch G #8): commands intercepted BEFORE chat.
  // Arabic + English. Returns true when the text was a command.
  const VOICE_COMMANDS = [
    { re: /^(status|system status|الحالة|حالة النظام|ايه اخبار النظام)/i, run: () => { fetchStatus(true); return 'status'; } },
    { re: /^(mute|silence|اكتم|اسكت|كتم)/i, run: () => { setMuted(true); return 'mute'; } },
    { re: /^(unmute|تكلم|شغل الصوت)/i, run: () => { setMuted(false); return 'unmute'; } },
    { re: /^(dashboard|open dashboard|لوحة التحكم|افتح لوحة التحكم)/i, run: () => { try { window.open('/dashboard', '_blank'); } catch {} return 'dashboard'; } },
    { re: /^(time|what time|الساعة|الساعة كام)/i, run: () => { const t = new Date().toLocaleTimeString('ar-EG'); speak(`الساعة ${t}`); return 'time'; } },
    { re: /^(agent|switch to|وكيل|بدل الوكيل)\s+(.+)/i, run: (m) => { const name = (m[2] || '').trim(); const hit = AGENTS.find((a) => a.name.toLowerCase() === name.toLowerCase() || a.ar === name); if (hit) { setActiveAgent(hit.name); return `agent:${hit.name}`; } return 'agent:not-found'; } },
    { re: /^(phone|show phone|الهاتف|اعرض الهاتف)/i, run: () => { phoneAction('battery'); return 'phone'; } },
  ];

  function handleVoiceCommand(text) {
    const clean = String(text || '').trim();
    if (!clean) return false;
    for (const c of VOICE_COMMANDS) {
      const m = clean.match(c.re);
      if (m) {
        let result = '';
        try { result = c.run(m) || c.re.toString(); } catch { result = 'error'; }
        state.lastVoiceCommand = `${clean} -> ${result}`;
        try { callbacks.onVoiceCommand && callbacks.onVoiceCommand(clean, result); } catch {}
        log(`voice command: ${state.lastVoiceCommand}`);
        return true;
      }
    }
    return false;
  }

  async function sendChat(text) {
    const clean = String(text || '').trim();
    if (!clean || state.thinking) return;
    state.lastQ = clean;
    state.thinking = true;
    state.lastA = '';
    redrawPanel(panelById('chat'));
    const message = state.activeAgent ? `[Ask ${state.activeAgent}] ${clean}` : clean;
    try {
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message, lang: state.lang }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (disposed) return;
      state.lastA = data.reply || '';
      try {
        callbacks.onChat && callbacks.onChat({ q: clean, a: state.lastA });
      } catch {}
      speak(state.lastA);
    } catch {
      if (disposed) return;
      state.lastA = 'غير متاح — الباك-إند لا يرد / unavailable — backend not responding';
    }
    state.thinking = false;
    redrawPanel(panelById('chat'));
  }

  function startListening() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      state.micState = 'unsupported';
      state.micHint = 'Voice input not supported in this browser — استخدم الكتابة';
      redrawPanel(panelById('chat'));
      return;
    }
    try {
      recog && recog.stop();
    } catch {}
    try {
      recog = new SR();
      recog.lang = state.lang === 'ar' ? 'ar-EG' : 'en-US';
      recog.interimResults = false;
      recog.maxAlternatives = 1;
      recog.onresult = (e) => {
        const text = e.results[0][0].transcript;
        if (!text) return;
        if (!handleVoiceCommand(text)) sendChat(text);
      };
      recog.onerror = () => {
        state.micState = 'idle';
        redrawPanel(panelById('chat'));
      };
      recog.onend = () => {
        if (state.micState === 'listening') state.micState = 'idle';
        redrawPanel(panelById('chat'));
      };
      recog.start();
      state.micState = 'listening';
      state.micHint = '';
    } catch {
      state.micState = 'idle';
    }
    redrawPanel(panelById('chat'));
  }

  function stopListening() {
    try {
      recog && recog.stop();
    } catch {}
    if (state.micState === 'listening') {
      state.micState = 'idle';
      redrawPanel(panelById('chat'));
    }
  }

  function setActiveAgent(name) {
    state.activeAgent = state.activeAgent === name ? null : name;
    highlightAgentAvatar(state.activeAgent);
    try {
      callbacks.onAgentChange && callbacks.onAgentChange(state.activeAgent);
    } catch {}
    redrawPanel(panelById('team'));
    redrawPanel(panelById('chat'));
  }

  // =====================================================================
  // INTERACTION — raycast hit-test per panel, per-button hit rects
  // =====================================================================
  const raycaster = new THREE.Raycaster();
  const pointerNDC = new THREE.Vector2();
  let pressedButton = null;
  let pressedPanel = null;

  function hitButtonFromUV(panel, uv) {
    if (!uv) return null;
    const x = uv.x * PANEL_W;
    const y = (1 - uv.y) * PANEL_H;
    return panel.buttons.find((b) => x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h) || null;
  }

  function handleIntersects(intersects) {
    if (!intersects.length) return null;
    const hit = intersects[0];
    const panel = hit.object.userData.panel;
    if (!panel) return null;
    return { panel, button: hitButtonFromUV(panel, hit.uv) };
  }

  function pressAt(intersects) {
    const found = handleIntersects(intersects);
    if (!found || !found.button) return false;
    pressedButton = found.button;
    pressedPanel = found.panel;
    if (pressedButton.onPress) pressedButton.onPress();
    return true;
  }

  function releasePress() {
    if (!pressedButton) return;
    const b = pressedButton;
    pressedButton = null;
    pressedPanel = null;
    if (b.onRelease) {
      b.onRelease();
    } else if (b.action) {
      try {
        b.action();
      } catch (e) {
        log(`button action failed: ${e.message}`);
      }
    }
  }

  function clickAt(intersects) {
    const found = handleIntersects(intersects);
    if (!found || !found.button) return false;
    if (found.button.onPress) {
      // Hold-to-talk style button: press + release immediately on click.
      found.button.onPress();
      setTimeout(() => {
        if (found.button.onRelease) found.button.onRelease();
      }, 50);
      return true;
    }
    if (found.button.action) {
      try {
        found.button.action();
      } catch (e) {
        log(`button action failed: ${e.message}`);
      }
      return true;
    }
    return false;
  }

  // --- XR controllers ---
  const controllers = [];
  function makeControllerRay() {
    const geo = track(new THREE.BufferGeometry());
    geo.setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 0, -5)]);
    const line = new THREE.Line(
      geo,
      track(new THREE.LineBasicMaterial({ color: 0x00d4ff, transparent: true, opacity: 0.8 })),
    );
    line.name = 'controller-ray';
    return line;
  }
  for (let i = 0; i < 2; i++) {
    const c = renderer.xr.getController(i);
    c.add(makeControllerRay());
    c.addEventListener('selectstart', () => {
      const m = new THREE.Matrix4().extractRotation(c.matrixWorld);
      raycaster.ray.origin.setFromMatrixPosition(c.matrixWorld);
      raycaster.ray.direction.set(0, 0, -1).applyMatrix4(m);
      pressAt(raycaster.intersectObjects(panelMeshes, false));
    });
    c.addEventListener('selectend', () => releasePress());
    // 'select' (quick pinch/tap) as a click fallback.
    c.addEventListener('select', () => {
      if (pressedButton) return; // already handled by selectstart/selectend
      const m = new THREE.Matrix4().extractRotation(c.matrixWorld);
      raycaster.ray.origin.setFromMatrixPosition(c.matrixWorld);
      raycaster.ray.direction.set(0, 0, -1).applyMatrix4(m);
      clickAt(raycaster.intersectObjects(panelMeshes, false));
    });
    c.addEventListener('connected', (e) => {
      if (e.data && e.data.hand) {
        state.handTracking = true;
        try {
          callbacks.onMode && callbacks.onMode('vr-hand');
        } catch {}
        log('hand tracking input source connected');
      }
    });
    scene.add(c);
    controllers.push(c);
  }

  // --- Desktop: pointer-drag look-around + click raycast ---
  let yaw = 0;
  let pitch = 0;
  let dragging = false;
  let downX = 0;
  let downY = 0;
  let moved = 0;

  function setPointerNDC(e) {
    const rect = canvas.getBoundingClientRect();
    pointerNDC.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    pointerNDC.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  }

  const onPointerDown = (e) => {
    dragging = true;
    moved = 0;
    downX = e.clientX;
    downY = e.clientY;
    try {
      canvas.setPointerCapture(e.pointerId);
    } catch {}
  };
  const onPointerMove = (e) => {
    if (!dragging) return;
    const dx = e.clientX - downX;
    const dy = e.clientY - downY;
    moved = Math.max(moved, Math.abs(e.clientX - downX) + Math.abs(e.clientY - downY));
    downX = e.clientX;
    downY = e.clientY;
    yaw -= dx * 0.0032;
    pitch -= dy * 0.0032;
    pitch = Math.max(-1.1, Math.min(1.1, pitch));
    rig.rotation.y = yaw;
    camera.rotation.x = pitch;
  };
  const onPointerUp = (e) => {
    dragging = false;
    if (moved < 6) {
      setPointerNDC(e);
      raycaster.setFromCamera(pointerNDC, camera);
      clickAt(raycaster.intersectObjects(panelMeshes, false));
    }
  };
  canvas.addEventListener('pointerdown', onPointerDown);
  canvas.addEventListener('pointermove', onPointerMove);
  canvas.addEventListener('pointerup', onPointerUp);
  canvas.addEventListener('pointercancel', onPointerUp);

  // =====================================================================
  // XR SESSION
  // =====================================================================
  let xrSession = null;

  async function enterVR() {
    if (!('xr' in navigator)) throw new Error('WebXR not available in this browser');
    const supported = await navigator.xr.isSessionSupported('immersive-vr');
    if (!supported) throw new Error('Immersive VR not supported on this device');
    const session = await navigator.xr.requestSession('immersive-vr', {
      optionalFeatures: ['local-floor', 'hand-tracking'],
    });
    xrSession = session;
    session.addEventListener('end', () => {
      xrSession = null;
      state.xrMode = 'desktop';
      try {
        callbacks.onMode && callbacks.onMode('desktop');
      } catch {}
    });
    session.addEventListener('inputsourceschange', () => {
      const hands = (session.inputSources || []).some((s) => s.hand);
      state.handTracking = hands;
      try {
        callbacks.onMode && callbacks.onMode(hands ? 'vr-hand' : 'vr');
      } catch {}
    });
    await renderer.xr.setSession(session);
    state.xrMode = 'vr';
    try {
      callbacks.onMode && callbacks.onMode('vr');
    } catch {}
    return session;
  }

  async function exitVR() {
    if (xrSession) {
      try {
        await xrSession.end();
      } catch {}
      xrSession = null;
    }
  }

  // XR support probe (for the page status line).
  try {
    if ('xr' in navigator && navigator.xr.isSessionSupported) {
      navigator.xr
        .isSessionSupported('immersive-vr')
        .then((ok) => {
          try {
            callbacks.onXrSupport && callbacks.onXrSupport(!!ok);
          } catch {}
        })
        .catch(() => {
          try {
            callbacks.onXrSupport && callbacks.onXrSupport(false);
          } catch {}
        });
    } else {
      callbacks.onXrSupport && callbacks.onXrSupport(false);
    }
  } catch {}

  // =====================================================================
  // LOOPS / TIMERS
  // =====================================================================
  const onResize = () => {
    const w = canvas.clientWidth || window.innerWidth;
    const h = canvas.clientHeight || window.innerHeight;
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
  };
  window.addEventListener('resize', onResize);

  const statusTimer = setInterval(() => fetchStatus(false), 10000);
  const clockTimer = setInterval(() => redrawPanel(panelById('clock')), 1000);
  const memoryTimer = setInterval(() => fetchMemory(false), 60000);

  // Initial data + first draw.
  fetchStatus(false);
  fetchMemory(false);
  redrawAll();

  const clock = new THREE.Clock();
  function animate() {
    const t = clock.getElapsedTime();
    // Orb pulse: idle breathing + speaking amplitude.
    const amp = state.speakingAmp;
    const base = 1 + Math.sin(t * 1.6) * 0.04 + amp * 0.28;
    orb.scale.setScalar(state.presence === 'sleep' ? 0.85 : base);
    orb.material.emissiveIntensity = state.presence === 'sleep' ? 0.35 : 1.6 + amp * 2.2;
    orb.rotation.y = t * 0.4;
    orbHalo.rotation.z = t * 0.5;
    orbHalo.rotation.x = Math.PI / 2 + Math.sin(t * 0.7) * 0.25;
    reactorGroup.rotation.y = t * 0.15;
    reactorLight.intensity = 45 + Math.sin(t * 2) * 6;
    particles.rotation.y = t * 0.02;
    stars.rotation.y = t * 0.004;
    renderer.render(scene, camera);
  }
  renderer.setAnimationLoop(animate);

  function setPresence(mode) {
    state.presence = mode === 'sleep' ? 'sleep' : 'awake';
    const dim = state.presence === 'sleep';
    panels.forEach((p) => {
      p.mesh.material.opacity = dim ? 0.35 : 0.97;
    });
    redrawAll();
  }

  function setMuted(m) {
    state.muted = !!m;
    if (state.muted) {
      try {
        window.speechSynthesis.cancel();
      } catch {}
      setSpeaking(0);
    }
  }

  function setLang(l) {
    state.lang = l === 'en' ? 'en' : 'ar';
    redrawAll();
  }

  function getState() {
    return {
      mode: state.xrMode,
      handTracking: state.handTracking,
      activeAgent: state.activeAgent,
      speaking: state.speakingAmp > 0,
      presence: state.presence,
      lastVoiceCommand: state.lastVoiceCommand,
      phoneLive: state.phoneLive,
      controlMsg: state.controlMsg,
    };
  }

  // =====================================================================
  // DISPOSE — StrictMode-safe: cancels loop, timers, listeners, GL
  // =====================================================================
  function dispose() {
    disposed = true;
    clearInterval(statusTimer);
    clearInterval(clockTimer);
    clearInterval(memoryTimer);
    if (state.phoneLiveTimer) clearInterval(state.phoneLiveTimer);
    clearInterval(ampTimer);
    try {
      recog && recog.stop();
    } catch {}
    try {
      window.speechSynthesis && window.speechSynthesis.cancel();
    } catch {}
    try {
      renderer.setAnimationLoop(null);
    } catch {}
    canvas.removeEventListener('pointerdown', onPointerDown);
    canvas.removeEventListener('pointermove', onPointerMove);
    canvas.removeEventListener('pointerup', onPointerUp);
    canvas.removeEventListener('pointercancel', onPointerUp);
    window.removeEventListener('resize', onResize);
    if (xrSession) {
      try {
        xrSession.end().catch(() => {});
      } catch {}
      xrSession = null;
    }
    scene.traverse((obj) => {
      if (obj.geometry) obj.geometry.dispose();
      if (obj.material) {
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        mats.forEach((m) => {
          if (m.map) m.map.dispose();
          m.dispose();
        });
      }
    });
    disposables.forEach((d) => {
      try {
        d.dispose && d.dispose();
      } catch {}
    });
    try {
      renderer.dispose();
    } catch {}
  }

  return {
    dispose,
    setSpeaking,
    setPresence,
    sendChat,
    enterVR,
    exitVR,
    setMuted,
    setLang,
    getState,
    runVoiceCommand: handleVoiceCommand,
    togglePhoneLive,
    controlAction,
  };
}
