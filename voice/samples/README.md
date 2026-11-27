# Sample audio

Generated locally on 26 Nov 2026 with **Piper TTS** (free, offline) in this VM —
no cloud service, no recording of a human voice.

| File | Text | Voice | Duration | Size |
|---|---|---|---|---|
| `en_hello_karim.wav` | "Hello Karim, this is Zaky. I am ready to help you today." | en_US-lessac-medium | 3.5 s | 151 KB |
| `ar_hello_karim.wav` | "أهلاً كريم، أنا ذكي. جاهز أساعدك النهاردة." | ar_JO-kareem-medium | 5.5 s | 237 KB |

Both are 16-bit mono WAV, 22050 Hz (Piper's native sample rate for these voices).

## How they were made

```bash
python - <<'EOF'
from piper import PiperVoice
import wave
for model, text, out in [
    ("../voices/en_US-lessac-medium.onnx",
     "Hello Karim, this is Zaky. I am ready to help you today.",
     "en_hello_karim.wav"),
    ("../voices/ar_JO-kareem-medium.onnx",
     "أهلاً كريم، أنا ذكي. جاهز أساعدك النهاردة.",
     "ar_hello_karim.wav"),
]:
    v = PiperVoice.load(model)
    with wave.open(out, "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2)
        wf.setframerate(v.config.sample_rate)
        for chunk in v.synthesize(text):
            wf.writeframes(chunk.audio_int16_bytes)
EOF
```

Or simply run `python voice_loop.py --test`, which re-synthesises replies
from these samples.

## To make your own samples (Karim's laptop)

```powershell
python voice_loop.py --file samples\ar_hello_karim.wav --out my_reply.wav
# or synthesise any text via the Synthesizer class in voice_loop.py
```

Note: the Arabic voice is Kareem (Jordanian MSA) — Piper ships no Egyptian
dialect voice. The words are Egyptian dialect; the accent is MSA. That is a
Piper limitation, not a bug — see `elevenlabs-upgrade.md` if a more natural
Egyptian voice is ever wanted (paid).
