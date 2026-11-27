# حزمة الصوت — Voice Package (v3 #7/#8/#9/#10 + v3b Part B + #153)

> **الشكوى الأصلية:** `voice_loop.py` كان يعمل باستمرار مع `--loop` ويسمع كل
> شيء قرب الميكروفون، فيتكلم من نفسه دون أمر. هذه الحزمة هي الإصلاح — ليست
> مفتاحاً واحداً، بل سبع طبقات فوق بعضها.

## القاعدة المجتمعة (The Combined Rule)

**Ramalah يتكلم فقط عندما تتحقق كل الشروط:**

1. **(أ) سُمعت كلمة التنبيه** — "يا رمالة" / "Ramalah" (أو الضغط-للتحدث)؛
   العبارات القديمة "يا ذكي" / "zaky" ما زالت تعمل كأسماء بديلة (alias).
2. **(ب) المتكلم هو كريم** — فحص بصمة الصوت عند تسجيلها؛
3. **(ج) خارج ساعات الهدوء** — 22:00–07:00 (كلمة التنبيه توقظ حتى في الهدوء)؛
4. **(د) ليس أثناء كلامه هو** — بوابة الصدى تغلق الميكروفون أثناء تشغيل TTS.

**الضغط-للتحدث (push-to-talk) يتجاوز (أ) و(ج) و(د) — ولا يتجاوز الكتم أبداً،
ولا يتجاوز فحص المتكلم عندما يكون التطبيق مفعّلاً.**

كل شرط له مفتاح في `voice/voice.json` (انظر §8)، وكل طبقة تتدهور بأمان عند
غياب مكتبتها: لا شيء هنا يكسر الحلقة إن لم يكن مثبّتاً.

## 1. كلمة التنبيه — `voice/wakeword.py` (v3 #7 + Batch C2 #164)

- الحلقة في وضع **سلبي** (passive) تسمع فقط بحثاً عن "يا رمالة" /
  "رمالة" / "ramalah" / "hey ramalah" (والقديمة "يا ذكي" / "zaky" كبديل)؛
  المحادثة لا تبدأ إلا عند سماعها.
- الخلفية السريعة: **openWakeWord** إن كان مثبّتاً ووجد ملف نموذج مخصص
  `voice/wakewords/ya-zaky.onnx` (يُدرَّب من عينات قليلة لكريم يقول "يا ذكي"
  — ملاحظة v4: النموذج المدرَّب الحالي ما زال على عبارة "يا ذكي" القديمة؛
  حتى يُعاد تدريبه، عبارة "يا رمالة" تعمل عبر خلفية whisper-window النصية)
  — انظر §13). النموذج يُحمَّل مرة واحدة ويُحفَظ (cached)؛ العتبة في
  `voice.json` (`wake_word.threshold`، الافتراضي 0.5).
- الخلفية الافتراضية: **whisper-window** — نوافذ صوتية قصيرة (~2.5 ث) تُنسَخ
  بـ faster-whisper ويُطابَق نصها. أبطأ (ثوانٍ لكل نافذة) لكنها لا تحتاج
  شيئاً غير نموذج STT الموجود أصلاً.
- المطابقة متسامحة: التشكيل والتطويل يُحذفان، أشكال الألف توحَّد
  (أ إ آ ← ا)، ة ← ه، ى ← ي.
- بدون ميكروفون / بدون STT: المستمع يعلن عدم توفره، والحلقة تعود لفحص كلمة
  التنبيه داخل نص جملة واحدة مسجلة ببوابة الطاقة — ولا تنهار أبداً.

## 2. الضغط-للتحدث — push-to-talk (v3b Part B #1)

- `voice.json`: `"push_to_talk": {"enabled": false, "key": "ctrl+alt+space"}`.
- فعّله من سطر الأوامر: `python voice_loop.py --loop --push-to-talk`، أو من
  الإعدادات. عند تفعيله **لا تستمع الحلقة إطلاقاً** إلا أثناء الضغط على
  المفتاح (يحتاج `pynput` — اختياري) أو أثناء الضغط على زر الميكروفون في
  الـ orb (يكتب ملف `voice/.ptt` أثناء الضغط — انظر patch spec للوحة التحكم
  في التقرير النهائي للدفعة).

## 3. ضبط VAD — (v3b Part B #2 + Batch C2 #165)

- `voice.json`: `"vad": {"method": "auto", "threshold": 0.65, "min_speech_s": 0.8, "silero": {"enabled": true, "threshold": 0.5}}`.
- عتبة أشد من القديمة (القديم: RMS ثابت 500؛ الجديد: 0.65 ← ~1175 على مقياس
  int16)، **وأقل مدة كلام 0.8 ثانية** — همهمة التلفزيون والقعقعة وأنصاف
  الكلمات لا تفتح دوراً أبداً.
- **Silero VAD هو الأساسي الآن** (`voice/silero_vad.py`): إطارات 30 مللي
  ثانية (512 عينة @ 16 kHz)، احتمال كلام 0–1 لكل إطار، عتبة 0.5. يُحمَّل
  عبر `torch.hub` (CPU فقط يكفي؛ النموذج ~1 MB). بدونه، VAD طاقي
  (energy-based) بدون أي مكتبة إضافية. الفئة `VadGate` في `voice_loop.py`
  قابلة للاختبار بدون صوت، ولها خاصية `backend` ("silero" أو "energy").

## 4. بصمة الصوت — `voice/speaker_id.py` (v3 #8 + Part B #3)

- التسجيل مرة واحدة من كريم (20–30 ث، جمل عادية، غرفة عادية):
  `python speaker_id.py --enroll karim-recording.wav`
- الخلفية: **sherpa-onnx أولاً** (Batch C2 #169، انظر §15) إن وُجدت حزمة
  sherpa-onnx + ملف نموذج المتكلم في `voice/sherpa-models/`، ثم
  Resemblyzer إن وُجد، وإلا **spectral fallback** بمكتبة Python
  القياسية فقط (RMS + zero-crossing + spectral centroid + تقدير النبرة،
  مقارنة cosine). ليست إثباتاً بيومترياً — لكنها تفرّق كريم عن غيره أفضل
  بكثير من الصدفة، وهي **مضبوطة عمداً لئلا تحجب كريم أبداً**: بدون تسجيل
  تسمح بكل شيء؛ وعند فشل القياس تسمح وتسجّل؛ والرفض لا يحدث إلا عند تفعيل
  `speaker_id.enforce: true` في الإعدادات (الافتراضي `false`).
- ملف التسجيل `voice/speaker_karim.json` يحوي أرقاماً فقط (لا صوت)، ويُنشأ
  على جهاز كريم — **لا يُشحَن في الـ zip ولا يُرفَع لأي مكان**.

## 5. الكتم — mute (Part B #4)

- زر الكتم = ملف `voice/.muted`؛ الحلقة تفحصه كل دورة. إلغاء الكتم يحذفه.
- الطرق: مفتاح ساخن `Ctrl+Alt+M` (يحتاج `pynput` — اختياري)، زر في لوحة
  التحكم (patch spec في التقرير)، أو من سطر الأوامر:
  `python voice_loop.py --mute` / `--unmute`، أو أداة الدماغ `voice_mute`.
- الكتم يتجاوز كل شيء — حتى الضغط-للتحدث لا يلغيه.

## 6. ساعات الهدوء + مهلة المحادثة (Part B #5 و #6)

- ساعات الهدوء: `22:00–07:00` افتراضياً (`quiet_hours` في الإعدادات، قابلة
  للتعطيل). الحلقة تنام تلقائياً وتبقى في الاستماع السلبي؛ **كلمة التنبيه
  أو الـ orb توقظها** حتى في الهدوء.
- مهلة المحادثة: `timeout_s: 30` — بعد 30 ثانية دون كلام موجّه إلى Ramalah،
  تعود الحلقة إلى الاستماع السلبي (كلمة تنبيه فقط). الفئة `VoiceGate`
  تحسبها من طوابع زمنية قابلة للحقن في الاختبارات.

## 7. بوابة الصدى + المقاطعة (Part B #7 + v3 #9)

- **بوابة الصدى:** أثناء تشغيل TTS يرفع `play_wav` علم `TTS_PLAYING`،
  و`record_utterance` ترفض التسجيل فوراً. صوت Ramalah لا يعود إلى أذنه أبداً.
- **المقاطعة (barge-in):** `play_wav_interruptible()` يشغّل الرد دون حجب،
  ويراقب الميكروفون: كلام مستمر فوق عتبة عالية (1.5× عتبة VAD لمدة 0.4 ث)
  يوقف TTS ويعيد فتح الميكروفون. **حد صريح:** بمكبرات صوت عالية قد يسمع
  الميكروفون صوت Ramalah نفسه؛ المقاطعة أوثق بسماعات الرأس أو بميكروفون بعيد
  عن السماعات. العتبة العالية + مدة 0.4 ث هي ما يمنع الصدى العادي من قطع
  الكلام.

## 8. صوت Ramalah نفسه — `voice/clone.py` (v3 #10 + #153 + Batch C2 #167)

المحرك في `voice.json`: `"engine": "piper"` (الافتراضي) أو `"xtts"` أو
`"voicebox"`. ترتيب المحركات الآن: **voicebox ← xtts ← piper** — كل
محرك يسقط إلى الذي بعده عند غيابه. Voicebox (انظر §16) مفضّل فقط عند
توفره + وجود profile + موافقة كريم (نفس بوابة الموافقة في الخطوة 4).
الخطوات الأربع — بالترتيب، ولا يُتخطى أي منها:

| الخطوة | الأمر | ماذا يحدث |
|---|---|---|
| **1. سجّل** | `python clone.py --record --seconds 120` | 1–3 دقائق من كريم يتكلم بالعامية المصرية، غرفة هادئة (أو سجّل على الهاتف وانسخ الملف) |
| **2. سجّل العينة** | `python clone.py --enroll karim-voice.wav` | تُسجَّل العينة كمصدر استنساخ، الحالة `pending_approval`. لا يُنزَّل أي نموذج هنا |
| **3. جرّب** | `python clone.py --test "أهلاً كريم، أنا ذكي"` | يُصنَّع صوت تجريبي (XTTS إن مثبّت، وإلا Piper). أول تشغيل لـ XTTS ينزّل النموذج (~1.8 GB) على **اللابتوب فقط** |
| **4. وافق** | `python clone.py --approve` | **كريم وحده** يقرر أن الصوت المستنسخ جيد بما يكفي؛ ثم غيّر `engine` إلى `"xtts"` في `voice.json` |

**القاعدة الصلبة:** المحرك الفعلي هو `voicebox` فقط عندما تتحقق:
إعداد `engine=voicebox` + profile مضبوط + موافقة كريم + Voicebox
يعمل على اللابتوب؛ و`xtts` فقط عندما تتحقق الأربعة معاً:
إعداد `engine=xtts` + عينة مسجلة + موافقة كريم + XTTS مثبّت. أي نقص ←
Piper (صوت Kareem الأردني MSA — البديل الدائم). إلغاء الموافقة:
`python clone.py --revoke` يعيد Piper فوراً. **لا يُنزَّل أي نموذج كبير
على جهاز التطوير (VM) أبداً.**

## 8b. مستوى الصوت + الرد التجريبي الصاخب (v4)

- **مستوى الصوت `volume` (0.0–1.5، الافتراضي 1.0):** كسب (gain) يُطبَّق على
  تشغيل Piper في `play_wav` و`play_wav_interruptible` — الصوت يُسمع فعلاً
  بالمستوى الذي اختاره كريم. يُضبط من منزلق (slider) في الداشبورد
  (`/api/voice`) ويُحفظ في `voice.json`؛ أعد تشغيل الحلقة ليُطبَّق.
- **الرد التجريبي (mock) صاخب وليس صامتاً (v4):** إن لم يكن هناك مخ حقيقي
  موصول (`RAMALAH_BRAIN_MODULE` غير مضبوط — أو فشل المخ)، الحلقة ترد بردود
  صدى "سمعتك، قلت: ..." لكنها **تطبع تحذيراً صريحاً عند كل دور** وتُظهر
  `"brain": {"mode": "mock"}` في `voice_status_dict()` — فلا يعود الرد
  التجريبي صامتاً أبداً. شغّل `voice/zaky-voice.bat` للمخ الحقيقي.

## 9. الإعدادات الكاملة — `voice/voice.json`

```json
{
  "ar": "ar_JO-kareem-medium", "en": "en_US-lessac-medium",
  "engine": "piper",
  "wake_word": {"enabled": true, "phrases": ["يا رمالة", "رمالة", "ramalah", "hey ramalah", "يا ذكي", "يا زكي", "zaky", "hey zaky"], "method": "auto", "model": "wakewords/ya-zaky.onnx", "threshold": 0.5},
  "push_to_talk": {"enabled": false, "key": "ctrl+alt+space", "flag_file": ".ptt"},
  "vad": {"method": "auto", "threshold": 0.65, "min_speech_s": 0.8, "silero": {"enabled": true, "threshold": 0.5}},
  "speaker_id": {"enabled": true, "enforce": false, "threshold": 0.70, "enrollment": "speaker_karim.json", "backend": "auto"},
  "sherpa": {"enabled": true, "models_dir": "sherpa-models", "speaker_model": "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx", "stt_language": "ar", "tts_model": ""},
  "voicebox": {"enabled": true, "base_url": "http://127.0.0.1:17493", "client_id": "zaky", "profile": "Karim", "engine_ar": "chatterbox-multilingual", "engine_en": "kokoro"},
  "pipecat": {"enabled": false, "transport": "local", "stt": "faster-whisper", "llm_url": "http://127.0.0.1:8000", "tts": "voicebox"},
  "quiet_hours": {"enabled": true, "start": "22:00", "end": "07:00"},
  "timeout_s": 30,
  "mute": {"hotkey": "ctrl+alt+m", "flag_file": ".muted"},
  "echo_gate": {"enabled": true}
}
```

ملف `voice.json` قديم (فيه `ar`/`en` فقط) ما زال يعمل: القيم الافتراضية
في `voice_loop.py` تملأ كل مفتاح ناقص.

## 10. أدوات الدماغ الجديدة (Batch A يدمجها — لا تعديل هنا)

- `brain/tool_defs/voice_mute.json` + `brain/tools_impl/voice_mute.py`
- `brain/tool_defs/voice_status.json` + `brain/tools_impl/voice_status.py`
- `brain/tool_defs/voice_enroll.json` + `brain/tools_impl/voice_enroll.py`
- `brain/tool_defs/voice_pipeline.json` + `brain/tools_impl/voice_pipeline.py` (Batch C2 #171: حالة خط Pipecat — قراءة فقط، لا تشغّل شيئاً)
- كل أداة تعرّض `run(args, ctx) -> {"ok","result","error"}` ولا ترفع استثناءً أبداً.

## 11. الأوامر الجديدة في الحلقة

```bat
python voice_loop.py --loop                    :: الحلقة المحمية (الافتراضي)
python voice_loop.py --loop --push-to-talk     :: وضع الضغط-للتحدث فقط
python voice_loop.py --loop --no-wake-word     :: السلوك القديم (غير مستحسن)
python voice_loop.py --mute / --unmute        :: كتم / إلغاء كتم
python voice_loop.py --status                  :: حالة البوابات JSON
```

## 12. الاختبارات (بدون ميكروفون ولا نماذج)

```bat
python -m unittest discover -s voice\tests -v
```

تغطي: منطق كلمة التنبيه، ساعات الهدوء (تواريخ وهمية)، المهلة، بوابة
الصدى، أقل مدة كلام VAD، بصمة الصوت (fallback)، مسار fallback للاستنساخ،
رياضيات الصدى والتحقق من الكابلات — **زائد اختبارات Batch C2 في
`voice/tests/test_voice_c2.py`**: تدهور Silero/sherpa/Voicebox/Pipecat
بأمان عند غياب مكتباتها، جمع عينات كلمة التنبيه والتدريب بدون نموذج
وهمي، ترتيب محركات الاستنساخ voicebox ← xtts ← piper، ومفاتيح
`voice.json` الجديدة. كل ما يحتاج Windows أو أجهزة صوت
حقيقية موسوم "untested-on-Windows" في تقرير الدفعة — لم يُدَّعَ التحقق
منه هنا.

## 13. تدريب كلمة التنبيه "يا رمالة" — openWakeWord (Batch C2 #164)

التفاصيل الكاملة في `voice/wakewords/README.md`. المختصر:

| الخطوة | الأمر (على اللابتوب) | الوقت |
|---|---|---|
| سجّل العينات | `cd voice\wakewords` ثم `python collect_samples.py` | ~5 دقائق |
| تحقق | `python collect_samples.py --check` | ثوانٍ |
| جهّز | `python train_ya_zaky.py --prepare` | ثوانٍ |
| درّب | `python train_ya_zaky.py --run` | طويل (حسب المدرّب) |

- العينات: ~20 مقطعاً على الأقل (16 kHz، mono)، كريم يقول "يا رمالة" /
  "يا رمالة" وجملاً قصيرة بها، بصوت عادي في غرفة هادئة، مع تنويع في
  السرعة والعلو. تُحفظ في `voice/wakewords/samples/` مع `manifest.json`.
- التدريب يحتاج أيضاً **آلاف الأمثلة السلبية** (كلام آخر / موسيقى /
  ضجيج) — لا تأتي من كريم؛ المدرّب يوفّرها. ودفتر التدريب الرسمي
  (Colab) أُبلغ عنه أنه متعطّل، لذلك `--run` يجرّب المدخل الرسمي
  أولاً، وإن لم يوجد يطبع خطوات المدرّب المجتمعي المحلي
  (`nibor1896/custom-wakeword-trainer`) — **ولا يكتب نموذجاً وهمياً
  أبداً**. الملف `voice/wakewords/ya-zaky.onnx` يُنشأ على لابتوب كريم
  فقط ولا يُشحَن.
- عند وجود النموذج، يفضّله `wakeword.py` تلقائياً (عتبة
  `wake_word.threshold` = 0.5)؛ بدونه تعود الحلقة إلى whisper-window.

## 14. Silero VAD الأساسي — `voice/silero_vad.py` (Batch C2 #165)

- `VadGate` في `voice_loop.py` يستخدم الآن `silero_vad.py`: إطارات
  512 عينة (32 مللي ثانية @ 16 kHz)، احتمال كلام لكل إطار، عتبة
  `vad.silero.threshold` = 0.5. خاصية `backend` في `VadGate` تقول
  "silero" أو "energy".
- التثبيت (لابتوب فقط، مجاني):
  `pip install torch --index-url https://download.pytorch.org/whl/cpu`
  ثم يُنزَّل نموذج Silero (~1 MB) عند أول استخدام عبر `torch.hub`
  إلى كاش torch. **لا يُنزَّل شيء على الـ VM.**
- يبقى `min_speech_s` = 0.8 ث والمقاطعة (barge-in) كما هي: كلام مستمر
  فوق 1.5× العتبة لمدة 0.4 ث يوقف TTS.

## 15. sherpa-onnx — بصمة الصوت + البديل الكامل دون إنترنت (Batch C2 #169)

- **بصمة الصوت:** `speaker_id.py` يفضّل sherpa-onnx الآن
  (`SpeakerEmbeddingExtractor`) عند تثبيت الحزمة + وجود ملف النموذج
  في `voice/sherpa-models/` (الملف الافتراضي:
  `3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx` من صفحة
  إصدارات sherpa-onnx، قسم "speaker-recongition-models"). بدون الحزمة
  أو الملف، يعود إلى Resemblyzer ثم الـ spectral fallback — **ونفس
  قاعدة "لا تحجب كريم أبداً"**: بدون تسجيل يُسمَح؛ وعند غياب النموذج
  بعد تسجيل sherpa يُسمَح ويُسجَّل السبب (لا يمكن مقارنة متجه 192-بعداً
  بمتجه 5 أبعاد).
- **البديل الكامل:** `voice/sherpa_fallback.py` — STT (Whisper ONNX)
  وTTS (Kokoro/VITS ONNX) وVAD (Silero ONNX) في runtime واحد، يُستخدم
  عند غياب faster-whisper / Piper / torch. الحالة:
  `python sherpa_fallback.py` (أو `voice_status`).
- التثبيت (لابتوب فقط، مجاني): `pip install sherpa-onnx` + تنزيل
  ملفات النماذج إلى `voice/sherpa-models/` (أسماؤها في
  `voice.json` تحت `sherpa`). لا شيء يُنزَّل تلقائياً.

## 16. Voicebox — الصوت المستنسخ عبر sidecar (Batch C2 #167)

- **لا نبني استنساخاً من الصفر.** Voicebox تطبيق سطح مكتب (Tauri +
  FastAPI sidecar) يثبَّت على اللابتوب؛ Ramalah يناديه عبر REST على
  `http://127.0.0.1:17493`: ‏`POST /generate` للصوت كملف،
  `POST /speak` للتشغيل المباشر، `GET /engines` و`GET /profiles`
  للاستعلام. خادم MCP على `/mcp` (أداة `voicebox_speak`) — للمشغّلات
  التي تفهم MCP؛ `voicebox.py` يوفّر `mcp_config_snippet()` لنسخ
  الإعدادات منها.
- المحركات: العربية ← **Chatterbox Multilingual**، الإنجليزية ←
  **Kokoro** (سريع، CPU)، الاستنساخ ← **Qwen3-TTS**. جودة Kokoro
  بالعربية **غير مؤكدة** — Chatterbox هو الرهان الآمن للعربية.
- **تحذير Kokoro (مهم):** مستودع GitHub ‏hexgrad/Kokoro-82M يعيد
  404 — لا تستخدمه أبداً. Kokoro يأتي من حزمة `kokoro` في pip ومن
  نموذج hexgrad/Kokoro-82M على Hugging Face. مستودع Podchat أيضاً
  404 ولا يُستخدم في أي مكان.
- التفعيل: ثبّت Voicebox على اللابتوب، أنشئ profile باسم "Karim"
  (أو غيّر `voicebox.profile` في `voice.json`)، جرّب
  `python clone.py --test "أهلاً كريم، أنا ذكي"`، وافق
  (`--approve`)، ثم غيّر `engine` إلى `"voicebox"`.
- أنماط Tauri للتطبيق (tray، الـ pill العائم، الـ updater) موثقة
  لخطوة الـ v4 shell في `voice/VOICEBOX_TAURI_NOTE.md` — دراسة فقط،
  لا بناء للـ shell هنا.

## 17. خط Pipecat — `voice/pipecat_pipeline.py` (Batch C2 #171)

- **الخط الجديد** (بديل `voice_loop.py`، وليس بديلاً فورياً عنه):
  `mic → Silero VAD → STT (faster-whisper، بديل sherpa) → LLM
  (brain server POST /chat على 127.0.0.1:8000) → TTS (voicebox ←
  xtts ← piper)` مع مقاطعة وتولّي أدوار. البوابات (كلمة التنبيه،
  بصمة الصوت، ساعات الهدوء، الكتم، بوابة الصدى) تبقى **خارج** الخط:
  هي التي تقرر متى تبدأ محادثة؛ الخط يدير المحادثة نفسها.
- **لا يُحذف `voice_loop.py`**: يبقى هو الحلقة الحية حتى يُتحقَّق
  من Pipecat على ويندوز حقيقي. `pipecat.enabled: false` في
  `voice.json` افتراضياً.
- الأوامر (تعمل على الـ VM بدون تثبيت Pipecat):
  ```bat
  python pipecat_pipeline.py --describe   :: قائمة المراحل
  python pipecat_pipeline.py --check      :: حالة كل مرحلة
  python pipecat_pipeline.py --file in.wav :: دور واحد عبر الخط (بديل متسلسل)
  python pipecat_pipeline.py --streaming  :: الخط الحقيقي (لابتوب، UNTESTED-ON-WINDOWS)
  ```
- التثبيت (لابتوب فقط): `pip install "pipecat-ai[silero]"`.
  أداة الدماغ `voice_pipeline` تعرض الحالة (قراءة فقط).
