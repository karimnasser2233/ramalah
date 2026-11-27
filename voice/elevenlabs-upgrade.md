# ElevenLabs upgrade — OPTIONAL / PAID

> **Do not do this unless Karim explicitly asks for it.** The default voice
> loop (faster-whisper + Piper) is free, local and fully working. ElevenLabs
> only buys a more natural voice (including a closer Egyptian-Arabic feel)
> at a recurring cost. Nothing in `voice_loop.py` requires it.

## What changes

Only the TTS step: replace `Synthesizer` (Piper) with an ElevenLabs API call.
STT stays faster-whisper (local, free). The `respond()` brain hook is untouched.

## Cost (as of Nov 2026 — verify on elevenlabs.io/pricing before buying)

- **Turbo v2.5 model: ~$0.04 per 1,000 characters** (≈ $0.30–0.40 per
  10,000 chars; a typical 100-character reply ≈ $0.004, under half a cent).
- Cheapest plan: **Starter $5/month** — includes 30,000 characters/month
  (≈ 300 short replies), then extra characters are billed. Free tier exists
  (10,000 chars/month) but is too small for daily use and is non-commercial.
- **No payments rule applies**: do not subscribe, do not enter a card,
  without Karim's explicit go-ahead each time.

## Setup (only if Karim approves)

1. Create an account at https://elevenlabs.io (email sign-up, free tier first).
2. Copy an API key from Profile → API Keys.
3. Pick a voice: Voices → Voice Library → filter Arabic (or clone a voice —
   Instant Voice Cloning needs a 1-minute clean recording; Professional
   cloning is a paid add-on).
4. Note the **voice ID** (voice page → ID) and the model ID
   (`eleven_turbo_v2_5` for cheapest/fastest; `eleven_multilingual_v2` for
   best Arabic quality, higher cost).
5. Store the key in a `.env` file in this folder — **never in code**:

```env
# ~/workspace/zaky/voice/.env   (NEVER commit / share this file)
ELEVENLABS_API_KEY=sk_...your key...
ELEVENLABS_VOICE_AR=<arabic voice id>
ELEVENLABS_VOICE_EN=<english voice id>
ELEVENLABS_MODEL=eleven_turbo_v2_5
```

## Code swap (drop-in replacement for `Synthesizer.synthesize`)

```python
# pip install elevenlabs python-dotenv
import os
from elevenlabs.client import ElevenLabs

client = ElevenLabs(api_key=os.environ["ELEVENLABS_API_KEY"])

def synthesize_elevenlabs(text: str, out_path: str, lang: str = "en") -> str:
    voice_id = (os.environ["ELEVENLABS_VOICE_AR"] if lang == "ar"
                else os.environ["ELEVENLABS_VOICE_EN"])
    audio = client.text_to_speech.convert(
        voice_id=voice_id,
        model_id=os.environ.get("ELEVENLABS_MODEL", "eleven_turbo_v2_5"),
        text=text,
        output_format="mp3_44100_128",
    )
    with open(out_path, "wb") as f:
        for chunk in audio:
            f.write(chunk)
    return out_path  # mp3 — play it, or convert with ffmpeg to wav
```

Then in `run_turn()`, use this function instead of `tts.synthesize(...)`
when `ELEVENLABS_API_KEY` is set, falling back to Piper otherwise.
Keep Piper as the offline fallback — if the internet drops or the quota
runs out, Ramalah should still speak.

## Reverting

Delete the `.env` (or unset the key) and the loop is back to free Piper.
Nothing else changes.
