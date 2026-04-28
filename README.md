# Just — Discord Bot (Python)

نسخة بايثون من بوت Just (XP، leveling، rank cards، أوامر الإدارة).

## المتطلبات

- Python 3.10+
- قاعدة بيانات PostgreSQL
- توكن بوت Discord مع تفعيل الـ **Privileged Gateway Intents** التالية:
  - `MESSAGE CONTENT INTENT`
  - `SERVER MEMBERS INTENT`
  - `PRESENCE INTENT` (اختياري)

## التشغيل المحلي

```bash
pip install -r requirements.txt

export DISCORD_BOT_TOKEN="..."
export DATABASE_URL="postgres://user:pass@host:5432/dbname"

python main.py
```

عند أول تشغيل، البوت ينشئ الجداول في قاعدة البيانات تلقائيًا.

## الأوامر

- `#id` / `#rank` — يعرض كرت الرتبة (نص + صوت)
- `#top` — أعلى 5 (الكل)
- `#top day` — أعلى 5 اليوم
- `#top week` — أعلى 5 الأسبوع
- `#help` — قائمة الأوامر
- `#setavatar` — (للأونر) تغيير صورة البوت
- `#fuckhelp` — أوامر السبام والإدارة

## الاستضافة

أي مزود بيدعم بايثون يشتغل (Replit, Railway, Render, VPS...).
نقطة البداية: **`main.py`**.
