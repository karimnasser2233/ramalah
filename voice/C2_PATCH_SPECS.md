# Batch C2 — patch specs for shared files (coordinator applies)

> **Rule:** Batch C2 did NOT edit these files directly. Each spec below
> gives the exact file, anchor `old_text`, and replacement `new_text`.
> Files not listed here need NO C2 change.

## 1. CRITICAL (Batch C flag, re-confirmed by C2): `orb-ui/app/api/voice/route.js`

**Problem:** POST overwrites `voice.json` with only `{ar, en}`. After
Batch C2, `voice.json` holds 15 top-level keys (wake_word, vad,
speaker_id, sherpa, voicebox, pipecat, …). One dashboard voice save
would WIPE all of them — wake-word model path, Silero threshold,
Voicebox profile, Pipecat mode, everything.

**File:** `orb-ui/app/api/voice/route.js`
**Anchor old_text:**
```js
  writeJson(FILE, { ar, en });
  return NextResponse.json({ ok: true, ar, en });
```
**Replacement new_text:**
```js
  // MERGE, never overwrite: voice.json now holds Batch C/C2 keys
  // (wake_word, vad, speaker_id, sherpa, voicebox, pipecat, ...).
  // Overwriting with {ar, en} alone would wipe them all.
  const current = readJson(FILE, DEFAULTS);
  writeJson(FILE, { ...current, ar, en });
  return NextResponse.json({ ok: true, ar, en });
```

**Also recommended (same file, GET):** return the full config so the
dashboard can display the new backends instead of only `ar`/`en`:
**Anchor old_text:**
```js
export async function GET() {
  const cfg = readJson(FILE, DEFAULTS);
  return NextResponse.json({
    ar: cfg.ar || DEFAULTS.ar,
    en: cfg.en || DEFAULTS.en,
    available: availableVoices(),
  });
}
```
**Replacement new_text:**
```js
export async function GET() {
  const cfg = readJson(FILE, DEFAULTS);
  return NextResponse.json({
    ar: cfg.ar || DEFAULTS.ar,
    en: cfg.en || DEFAULTS.en,
    available: availableVoices(),
    // Full config (Batch C/C2 keys) for the dashboard status cards.
    config: cfg,
  });
}
```

## 2. `brain/tools.json` — register the new `voice_pipeline` tool

Batch A merges new tools; the registry entry matches the existing
schema (`name` / `description_ar` / `description_en` / `purpose` /
`triggers`). Parameters live in `brain/tool_defs/voice_pipeline.json`
(already created by C2).

**File:** `brain/tools.json`
**Anchor old_text** (last entry, end of file):
```json
  {
    "name": "delegate_to",
    "description_ar": "تفويض مهمة لوكيل من فريق زكي.",
    "description_en": "Hand a task to a Zaky team specialist agent.",
    "purpose": "Delegate a task to a Zaky team specialist agent",
    "triggers": [
      "delegate",
      "ask sherif",
      "ask mazen",
      "ask momen",
      "ask ahmed",
      "team",
      "فوض",
      "اسأل شريف",
      "اسأل مازن",
      "الفريق"
    ]
  }
]
```
**Replacement new_text:** same block, then a comma after its closing
`}` and this entry before `]`:
```json
  {
    "name": "delegate_to",
    "description_ar": "تفويض مهمة لوكيل من فريق زكي.",
    "description_en": "Hand a task to a Zaky team specialist agent.",
    "purpose": "Delegate a task to a Zaky team specialist agent",
    "triggers": [
      "delegate",
      "ask sherif",
      "ask mazen",
      "ask momen",
      "ask ahmed",
      "team",
      "فوض",
      "اسأل شريف",
      "اسأل مازن",
      "الفريق"
    ]
  },
  {
    "name": "voice_pipeline",
    "description_ar": "حالة خط الصوت الجديد (Pipecat): هل هو مثبّت، وما حالة كل مرحلة (VAD/STT/LLM/TTS)، وأي وضع يعمل الآن.",
    "description_en": "Status of the new Pipecat voice pipeline: whether pipecat is installed, each stage's state, and which mode is live.",
    "purpose": "Report the Pipecat voice pipeline status",
    "triggers": [
      "voice pipeline",
      "pipecat",
      "pipeline status",
      "خط الصوت",
      "حالة الخط"
    ]
  }
]
```

## 3. `zaky-setup-all.bat` — NO CHANGE NEEDED

The script verifies the install; it contains no `pip install`
section, so there is no anchor to extend. C2 installs stay MANUAL
laptop steps (documented in `voice/requirements.txt` and
`voice/VOICE_PACKAGE.md` §13–17): openWakeWord, torch (CPU),
sherpa-onnx, `pipecat-ai[silero]`, and the Voicebox desktop app.
Do NOT add silent auto-installs to the setup batch — the big models
(XTTS ~1.8 GB, torch, sherpa models) must never download
unattended.

## 4. No C2 change — `brain/team.py`, `calls/zaky_brain.py`, `orb-ui/app/page.js`, `orb-ui/app/dashboard/page.js`

- `brain/team.py`, `calls/zaky_brain.py`: the Pipecat LLM stage
  calls the existing brain-server endpoint `POST /chat` — no change.
- `orb-ui/app/page.js`: no voice surface to change.
- `orb-ui/app/dashboard/page.js`: the voice status card already
  renders `status.voice`, which now includes the C2 backends
  (wake-word model, Silero, sherpa, Voicebox, Pipecat) via
  `voice_loop.voice_status_dict()` — no dashboard edit needed.
  (A future Pipecat on/off toggle would need a new API route; that
  is a separate step, not part of C2.)
