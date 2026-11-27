# Telegram gateway setup — إعداد بوابة تيليجرام
<!-- Ramalah brain, component 1 of 7. No token values in this file — ever.
     The bot token goes ONLY into %LOCALAPPDATA%\hermes\.env (see .env.example). -->

> **الخلاصة:** هتعمل بوت من @BotFather، تاخد التوكن، تحطه في ملف `.env`،
> تشغّل البوابة، وتبعت أول رسالة. 10 دقايق تقريبًا. مفيش أي دفع.
>
> **Summary:** create a bot with @BotFather, paste its token into `.env`,
> start the gateway, send the first message. ~10 minutes. No payment.

## المتطلبات | Requirements
- Hermes installed (run `hermes-install.ps1` first) + `hermes --version` works.
- Telegram installed on your phone (Nothing Phone 1) and/or laptop.
- A Gemini API key already in `.env` (GOOGLE_API_KEY) — the brain must work
  in the terminal first (`hermes` replies) before Telegram is added.

## الخطوات | Steps

### 1. اعمل البوت | Create the bot
1. افتح Telegram وابحث عن **@BotFather** (علامة الصح الزرقا — الحساب الرسمي).
   Open Telegram and search for **@BotFather** (the verified, blue-check account).
2. ابعت `/newbot` — Send `/newbot`.
3. اختار اسم للبوت، مثلاً: `Zaky Karim` — Pick a display name, e.g. `Zaky Karim`.
4. اختار username لازم ينتهي بـ `bot`، مثلاً: `KarimZakyBot`
   Pick a username ending in `bot`, e.g. `KarimZakyBot`.
   (لو الاسم متاخد، جرّب اسم تاني — @BotFather هيقولك.)
5. @BotFather هيبعتلك **توكن** شكله كده: `123456789:AAE...`
   @BotFather replies with a **token** like `123456789:AAE...`
   **ده سرّ زي الباسورد — متبعتوش لحد، ومتحطوش في أي شات.**
   **This is a secret, like a password — never share it or paste it in any chat.**

### 2. حط التوكن في `.env` | Put the token in `.env`
1. افتح الملف `%LOCALAPPDATA%\hermes\.env` في Notepad.
   Open `%LOCALAPPDATA%\hermes\.env` in Notepad.
2. حط السطر ده (استبدل القيمة بس):
   Add this line (replace only the value):
   ```
   TELEGRAM_BOT_TOKEN=PASTE_YOUR_TELEGRAM_BOT_TOKEN_HERE
   ```
   ← حط التوكن الحقيقي مكان `PASTE_YOUR_TELEGRAM_BOT_TOKEN_HERE`
   ← paste the real token in place of `PASTE_YOUR_TELEGRAM_BOT_TOKEN_HERE`
3. احفظ واقفل الملف. Save and close.

### 3. هات الـ User ID بتاعك | Get your Telegram user ID
1. ابحث عن **@userinfobot** في Telegram وابعت أي رسالة.
   Search for **@userinfobot** in Telegram and send any message.
2. هيرد عليك برقم الـ ID بتاعك (رقم بس، مش @username).
   It replies with your numeric user ID (digits only, not your @username).
3. حط الرقم ده في `.env`:
   Put that number in `.env`:
   ```
   TELEGRAM_ALLOWED_USER_ID=PASTE_YOUR_TELEGRAM_NUMERIC_USER_ID_HERE
   ```
   ده اللي بيخلي **كريم بس** هو اللي يقدر يكلم Ramalah — أي حد تاني يتجاهله.
   This is what makes **only Karim** able to talk to Ramalah — anyone else is ignored.

### 4. شغّل البوابة | Start the gateway
في PowerShell (من أي مكان — بس لازم Hermes يكون متثبّت):
In PowerShell (from anywhere — Hermes must be installed):
```powershell
hermes gateway setup
```
- اختار Telegram من القايمة، واتأكد إن التوكن مقروء من `.env`.
  Choose Telegram from the list and confirm the token is read from `.env`.
- لو قال إن في حاجة ناقصة، راجع الخطوة 2 و 3.
  If it reports something missing, re-check steps 2 and 3.

بعدين شغّلها:
Then start it:
```powershell
hermes gateway start
```
- خلي النافذة دي مفتوحة — البوابة بتفضل شغالة طول ما النافذة مفتوحة.
  Keep this window open — the gateway stays up while the window is open.
- (تشغيل دائم في الخلفية ييجي بعدين مع مكوّن الـ scheduling — مش دلوقتي.)
  (Always-on background running comes later with the scheduling component.)

### 5. أول رسالة | First message
1. افتح Telegram وابحث عن اسم البوت بتاعك (مثلاً @KarimZakyBot) وابعت `/start`.
   Open Telegram, find your bot, and send `/start`.
2. ابعت: `أهلاً Zaky، انت شغال؟`
   Send: `أهلاً Zaky، انت شغال؟`
3. لو رد عليك بالعربي المصري — **البوابة شغالة. المخ جاهز.**
   If it answers in Egyptian Arabic — **the gateway is live. The brain works.**
4. جرّب سؤال تاني: `فكّرني أنا مين؟` — لازم يرد باسمك وشغلك من ملفات الذاكرة.
   Try: `فكّرني أنا مين؟` — it should answer with your name and work from memory.

## لو حاجة مش شغالة | Troubleshooting
| المشكلة | الحل |
|---|---|
| البوت مش بيرد خالص | اتأكد إن نافذة `hermes gateway start` لسه مفتوحة وشغالة؛ راجع التوكن في `.env` (مفيش مسافات حواليه)؛ اعمل restart للبوابة. |
| Bot doesn't reply at all | Check the `hermes gateway start` window is still open; check the token in `.env` (no spaces around it); restart the gateway. |
| بيرد على الغريب / anyone can use it | الـ `TELEGRAM_ALLOWED_USER_ID` غلط أو فاضي — هاته من @userinfobot وحطه صح، واعمل restart. |
| Replies to strangers | `TELEGRAM_ALLOWED_USER_ID` is wrong/empty — get it from @userinfobot, fix it, restart. |
| ردّه "quota / rate limit" | دي حدود الـ free tier بتاع Gemini — استنى شوية، أو بدّل الموديل في `config.yaml` لـ `gemini-3.5-flash-lite` ليوم واحد. **متفعّلش billing أبدًا.** |
| Quota / rate-limit reply | Gemini free-tier limits — wait a bit, or switch the model in `config.yaml` to `gemini-3.5-flash-lite` for a day. **Never enable billing.** |
| `hermes gateway setup` مش لاقي التوكن | اتأكد إن `.env` في `%LOCALAPPDATA%\hermes\.env` بالظبط، وإن السطر اسمه `TELEGRAM_BOT_TOKEN=` من غير مسافات. |
| `hermes gateway setup` can't find the token | Make sure `.env` is exactly at `%LOCALAPPDATA%\hermes\.env` and the line is `TELEGRAM_BOT_TOKEN=` with no spaces. |

## أمان | Security reminders
- التوكن = باسورد البوت. لو اتسرب، الغيه من @BotFather (`/revoke`) واعمل واحد جديد.
  The token IS the bot's password. If it ever leaks, revoke it in @BotFather (`/revoke`) and make a new one.
- متبعتش التوكن ولا مفتاح Gemini في أي شات — حتى لكريم نفسه على تيليجرام تاني.
  Never send the token or the Gemini key in any chat.
- البوت للاستخدام الشخصي بس — الـ allowed user هو كريم فقط.
  The bot is personal use only — the allowed user is Karim only.
