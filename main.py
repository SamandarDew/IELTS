#!/usr/bin/env python3
# coding: utf-8
"""
IELTS Tutor — main.py (fixed)
- 3-til menyu (uz/en/ru)
- tasks.json dan Week/Day
- Video darslar: kategoriyalar → list
- Speaking submit (pending) -> audio saqlanadi va adminga yuboriladi
- Writing auto-check (gpt-4o-mini) -> JSON natija: overall + TR/CC/LR/GRA + comments + corrected_text
- Admin komandalar: /admin, /users, /broadcast, /settask, /post_channel, /progress, /penalty_reset
- ✅ Qoʻshimcha: 📈 Band kalkulyator (Listening, Reading AC, Reading GT)
- ✅ Tuzatildi: Statistikam va Sozlamalar menyulari ishlaydi
"""

import os
import json
import logging
import re
from datetime import datetime

import telebot
from telebot import types
import openai

# load settings from settings.py
try:
    from settings import BOT_TOKEN, OPENAI_API_KEY, ADMIN_ID, CHANNEL_ID
except Exception as e:
    raise SystemExit("Create settings.py with BOT_TOKEN, OPENAI_API_KEY, ADMIN_ID, CHANNEL_ID") from e

if not BOT_TOKEN:
    raise SystemExit("BOT_TOKEN missing in settings.py")

bot = telebot.TeleBot(BOT_TOKEN)
openai.api_key = OPENAI_API_KEY if OPENAI_API_KEY else None

# files and dirs
DATA_FILE = "user_data.json"
TASKS_FILE = "tasks.json"
VOICE_DIR = "voices"
os.makedirs(VOICE_DIR, exist_ok=True)

# logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ielts_tutor")

# helpers
def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except Exception as e:
        logger.exception("load_json %s error: %s", path, e)
        return {}

def save_json(path, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.exception("save_json %s error: %s", path, e)

users = load_json(DATA_FILE)
tasks = load_json(TASKS_FILE)

# languages & texts
LANGS = {"uz": "🇺🇿 O‘zbek", "en": "🇬🇧 English", "ru": "🇷🇺 Русский"}
DEFAULT_LANG = "uz"

TEXT = {
    "choose_language": {"uz": "Tilni tanlang:", "en": "Choose language:", "ru": "Выберите язык:"},
    "language_set": {"uz": "Til o‘rnatildi ✅", "en": "Language set ✅", "ru": "Язык установлен ✅"},
    "main_menu": {"uz": "Asosiy menyu:", "en": "Main menu:", "ru": "Главное меню:"},
    "no_task": {"uz": "❌ Vazifa topilmadi.", "en": "❌ Task not found.", "ru": "❌ Задание не найдено."},
    "ask_speaking": {
        "uz": "🎤 Iltimos, audio yuboring (voice yoki audio).",
        "en": "🎤 Please send your speaking audio (voice or audio).",
        "ru": "🎤 Пожалуйста, пришлите аудио (voice или audio)."
    },
    "speaking_received": {
        "uz": "✅ Audio qabul qilindi — o‘qituvchi tekshiradi.",
        "en": "✅ Audio received — teacher will review.",
        "ru": "✅ Аудио принято — преподаватель проверит."
    },
    "writing_received": {
        "uz": "✍️ Writing qabul qilindi. Baholash boshlandi — bir necha soniya kuting.",
        "en": "✍️ Writing received. Evaluation started — please wait a few seconds.",
        "ru": "✍️ Письмо получено. Оценка началась — подождите несколько секунд."
    }
}

# user util
def ensure_user(uid, username=None):
    uid = str(uid)
    if uid not in users:
        users[uid] = {
            "username": username or "",
            "language": DEFAULT_LANG,
            "tasks_done": 0,
            "penalties": 0,
            "wake_time": "06:30",
            "sleep_time": "23:00",
            "current_week": 1,
            "current_day": 1,
            "user_audios": [],
            "writing_submissions": [],
            "pending_writing": None,
            "pending_voice": False,
            "pending_calc": None,      # "listening","reading_ac","reading_gt"
            "pending_setting": None    # "wake_time","sleep_time","language"
        }
        save_json(DATA_FILE, users)

def lang_of(uid):
    return users.get(str(uid), {}).get("language", DEFAULT_LANG)

def is_admin(user_id):
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False

# keyboards
def language_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    for code, label in LANGS.items():
        kb.add(label)
    return kb

def main_menu_kb(lang):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    if lang == "uz":
        kb.add("🧠 Vazifalar", "📸 Vazifa topshirish")
        kb.add("✍️ Writing (Auto Check)", "🎤 Speaking topshirish")
        kb.add("🎥 Video darslar", "📊 Statistikam")
        kb.add("📈 Band kalkulyator", "⚙️ Sozlamalar")
    elif lang == "ru":
        kb.add("🧠 Задания", "📸 Отправить задание")
        kb.add("✍️ Writing (Авто-проверка)", "🎤 Отправить speaking")
        kb.add("🎥 Видео уроки", "📊 Статистика")
        kb.add("📈 Band калькулятор", "⚙️ Настройки")
    else:
        kb.add("🧠 Tasks", "📸 Submit Task")
        kb.add("✍️ Writing (Auto Check)", "🎤 Submit Speaking")
        kb.add("🎥 Video Lessons", "📊 My Stats")
        kb.add("📈 Band calculator", "⚙️ Settings")
    return kb

def weeks_kb(lang, upto=10):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    for i in range(1, upto+1):
        kb.add(f"Week {i}")
    if lang == "uz": kb.add("🔙 Asosiy menyu")
    elif lang == "ru": kb.add("🔙 Главное меню")
    else: kb.add("🔙 Main menu")
    return kb

def days_kb(lang):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    for d in range(1, 8):
        kb.add(f"Day {d}")
    if lang == "uz": kb.add("🔙 Hafta tanlash")
    elif lang == "ru": kb.add("🔙 Выбрать неделю")
    else: kb.add("🔙 Choose week")
    return kb

def settings_kb(lang):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    if lang == "uz":
        kb.add("🕒 Wake time", "🌙 Sleep time")
        kb.add("🔁 Tilni o'zgartirish", "🔙 Asosiy menyu")
    elif lang == "ru":
        kb.add("🕒 Wake time", "🌙 Sleep time")
        kb.add("🔁 Сменить язык", "🔙 Главное меню")
    else:
        kb.add("🕒 Wake time", "🌙 Sleep time")
        kb.add("🔁 Change language", "🔙 Main menu")
    return kb

def band_calc_kb(lang):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    if lang == "uz":
        kb.add("🎧 Listening", "📖 Reading (AC)")
        kb.add("📗 Reading (GT)", "🔙 Asosiy menyu")
    elif lang == "ru":
        kb.add("🎧 Listening", "📖 Reading (AC)")
        kb.add("📗 Reading (GT)", "🔙 Главное меню")
    else:
        kb.add("🎧 Listening", "📖 Reading (AC)")
        kb.add("📗 Reading (GT)", "🔙 Main menu")
    return kb

# start & language
@bot.message_handler(commands=["start"])
def cmd_start(m):
    ensure_user(m.chat.id, m.from_user.username or m.from_user.first_name)
    bot.send_message(m.chat.id, TEXT["choose_language"][DEFAULT_LANG], reply_markup=language_keyboard())

@bot.message_handler(func=lambda m: m.text in LANGS.values())
def choose_language(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username or m.from_user.first_name)
    for code, label in LANGS.items():
        if m.text == label:
            users[uid]["language"] = code
            save_json(DATA_FILE, users)
            bot.send_message(m.chat.id, TEXT["language_set"][code], reply_markup=main_menu_kb(code))
            bot.send_message(m.chat.id, TEXT["main_menu"][code], reply_markup=main_menu_kb(code))
            return

# tasks
@bot.message_handler(func=lambda m: m.text in ["🧠 Vazifalar","🧠 Задания","🧠 Tasks"])
def open_tasks(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    bot.send_message(m.chat.id, {"uz":"Hafta tanlang:","ru":"Выберите неделю:","en":"Choose a week:"}[lang_of(uid)],
                     reply_markup=weeks_kb(lang_of(uid)))

@bot.message_handler(func=lambda m: m.text and m.text.startswith("Week "))
def pick_week(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    try:
        week = int(m.text.split()[1])
    except:
        bot.send_message(m.chat.id, "Invalid week")
        return
    users[uid]["current_week"] = week
    save_json(DATA_FILE, users)
    bot.send_message(m.chat.id, f"Week {week} — " + {"uz":"Kun tanlang:","ru":"Выберите день:","en":"Choose a day:"}[lang_of(uid)],
                     reply_markup=days_kb(lang_of(uid)))

@bot.message_handler(func=lambda m: m.text and m.text.startswith("Day "))
def show_day_task(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    week = users[uid].get("current_week", 1)
    try:
        day = int(m.text.split()[1])
    except:
        bot.send_message(m.chat.id, "Invalid day")
        return
    users[uid]["current_day"] = day
    save_json(DATA_FILE, users)
    task = tasks.get(f"week_{week}", {}).get(f"day_{day}", None)
    if not task:
        bot.send_message(m.chat.id, TEXT["no_task"][lang_of(uid)])
        return
    lines = []
    if task.get("title"): lines.append(f"📌 {task['title']}")
    if task.get("text"): lines.append(task["text"])
    if task.get("homework"): lines.append("📝 Homework: " + task["homework"])
    if task.get("motivation"): lines.append("💡 " + task["motivation"])
    if task.get("speaking_prompt"): lines.append("🎤 Speaking prompt: " + task["speaking_prompt"])
    text = "\n\n".join(lines)
    markup = None
    if task.get("video"):
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("📹 Video dars", url=task["video"]))
    bot.send_message(m.chat.id, text, reply_markup=markup)

# submit photo
@bot.message_handler(func=lambda m: m.text in ["📸 Vazifa topshirish","📸 Отправить задание","📸 Submit Task"])
def ask_for_photo(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    bot.send_message(m.chat.id, {"uz":"Vazifangizning rasmini yuboring 📸","ru":"Отправьте фото задания 📸","en":"Send your task photo 📸"}[lang_of(uid)])

@bot.message_handler(content_types=['photo'])
def receive_photo(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    file_id = m.photo[-1].file_id
    entry = {"type": "photo", "file_id": file_id, "timestamp": datetime.utcnow().isoformat()}
    users[uid].setdefault("submissions", []).append(entry)
    users[uid]["tasks_done"] = users[uid].get("tasks_done", 0) + 1
    save_json(DATA_FILE, users)
    bot.reply_to(m, {"uz":"✅ Vazifa qabul qilindi!","ru":"✅ Задание принято!","en":"✅ Task received!"}[lang_of(uid)])
    bot.send_message(m.chat.id, TEXT["main_menu"][lang_of(uid)], reply_markup=main_menu_kb(lang_of(uid)))

# VIDEO CATALOG (UZ + EN mix), professional format
VIDEO_CATALOG = {
    "Writing": [
        {"title":"Band 7 Opinion Essay (🇺🇿)","level":"6.5–7.5","note":"Structure + thesis + examples","url":"https://www.youtube.com/watch?v=Hg4g9nJq8z4"},
        {"title":"How to get Band 8+ in Task 2 (🇬🇧)","level":"7–8.5","note":"Advanced phrases & cohesion","url":"https://www.youtube.com/watch?v=abc123xyz"}
    ],
    "Speaking": [
        {"title":"Cue-card Tricks (🇺🇿)","level":"6–7","note":"1-min plan & practice","url":"https://www.youtube.com/watch?v=BpChtS_gJ5I"},
        {"title":"Fluency Practice (🇬🇧)","level":"7–8","note":"Fluency exercises & fillers","url":"https://www.youtube.com/watch?v=some_speaking"}
    ],
    "Listening": [
        {"title":"Listening Tips – Part 1 (🇬🇧)","level":"6–8","note":"Gist and detail focus","url":"https://www.youtube.com/watch?v=OGZmbIbbdwA"},
        {"title":"Map Questions Strategy (🇺🇿)","level":"6–7","note":"Map labeling tips","url":"https://www.youtube.com/watch?v=some_map"}
    ],
    "Reading": [
        {"title":"Skimming & Scanning (🇺🇿)","level":"6–7","note":"Speed techniques","url":"https://www.youtube.com/watch?v=some_reading"},
        {"title":"True/False/Not Given (🇬🇧)","level":"7–8","note":"Inference techniques","url":"https://www.youtube.com/watch?v=some_tfng"}
    ],
    "Grammar": [
        {"title":"Grammar for Band 7+ (🇬🇧)","level":"7–8","note":"Complex structures & accuracy","url":"https://www.youtube.com/watch?v=yq9OX0IGa3c"}
    ]
}

@bot.message_handler(func=lambda m: m.text in ["🎥 Video darslar","🎥 Video Lessons","🎥 Видео уроки"])
def video_categories(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add("✍️ Writing", "🗣 Speaking")
    kb.add("🎧 Listening", "📖 Reading")
    kb.add("🔤 Grammar")
    kb.add("🔙 Asosiy menyu")
    bot.send_message(m.chat.id, {"uz":"Video kategoriya tanlang:","en":"Choose video category:","ru":"Выберите категорию:"}[lang_of(uid)], reply_markup=kb)

@bot.message_handler(func=lambda m: m.text in ["✍️ Writing","🗣 Speaking","🎧 Listening","📖 Reading","🔤 Grammar",
                                              "Writing","Speaking","Listening","Reading","Grammar"])
def video_list(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    mapping = {
        "✍️ Writing":"Writing","Writing":"Writing",
        "🗣 Speaking":"Speaking","Speaking":"Speaking",
        "🎧 Listening":"Listening","Listening":"Listening",
        "📖 Reading":"Reading","Reading":"Reading",
        "🔤 Grammar":"Grammar","Grammar":"Grammar"
    }
    key = mapping.get(m.text)
    if not key or key not in VIDEO_CATALOG:
        bot.send_message(m.chat.id, "No videos in this category.")
        return
    vids = VIDEO_CATALOG[key]
    text = f"📚 {key} — Video darslar\n\n"
    for v in vids:
        text += f"▶️ {v['title']}\nDaraja: {v['level']}\nIzoh: {v['note']}\n{v['url']}\n\n"
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add("🔙 Video kategoriya", "🔙 Asosiy menyu")
    bot.send_message(m.chat.id, text, reply_markup=kb)

@bot.message_handler(func=lambda m: m.text in ["🔙 Video kategoriya","🔙 Asosiy menyu"])
def back_video_or_main(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    if m.text == "🔙 Video kategoriya":
        video_categories(m)
    else:
        bot.send_message(m.chat.id, TEXT["main_menu"][lang_of(uid)], reply_markup=main_menu_kb(lang_of(uid)))

# speaking flow: set pending then accept audio and forward to admin
@bot.message_handler(func=lambda m: m.text in ["🎤 Speaking topshirish","🎤 Submit Speaking","🎤 Отправить speaking"])
def start_speaking_flow(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    users[uid]["pending_voice"] = True
    save_json(DATA_FILE, users)
    bot.send_message(m.chat.id, TEXT["ask_speaking"][lang_of(uid)])

@bot.message_handler(content_types=['voice','audio'])
def handle_voice(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    if not users[uid].get("pending_voice", False):
        bot.send_message(m.chat.id, {"uz":"Menyu -> 🎤 Speaking topshirish ni tanlang.","en":"Use menu -> 🎤 Submit Speaking.","ru":"Выберите меню -> 🎤 Отправить speaking."}[lang_of(uid)])
        return
    try:
        if m.content_type == "voice":
            file_id = m.voice.file_id
            file_info = bot.get_file(file_id)
            file_bytes = bot.download_file(file_info.file_path)
            ext = "ogg"
        else:
            file_id = m.audio.file_id
            file_info = bot.get_file(file_id)
            file_bytes = bot.download_file(file_info.file_path)
            ext = "mp3"
        week = users[uid].get("current_week",1)
        day = users[uid].get("current_day",1)
        fname = f"{uid}_wk{week}_d{day}_{int(datetime.utcnow().timestamp())}.{ext}"
        path = os.path.join(VOICE_DIR, fname)
        with open(path, "wb") as wf:
            wf.write(file_bytes)
        record = {"type": m.content_type, "file_id": file_id, "local_path": path, "timestamp": datetime.utcnow().isoformat(), "week": week, "day": day}
        users[uid].setdefault("user_audios", []).append(record)
        users[uid]["pending_voice"] = False
        save_json(DATA_FILE, users)
        bot.reply_to(m, TEXT["speaking_received"][lang_of(uid)])
        # forward to admin: send file + user info
        try:
            caption = f"📥 New speaking submission\nUser: @{users[uid].get('username','')} ({uid})\nWeek {week} Day {day}\nTime: {record['timestamp']}"
            # send as voice or audio accordingly
            if m.content_type == "voice":
                bot.send_voice(int(ADMIN_ID), file_id, caption=caption)
            else:
                bot.send_audio(int(ADMIN_ID), file_id, caption=caption)
        except Exception as e:
            logger.exception("Forward to admin failed: %s", e)
            try:
                bot.send_message(int(ADMIN_ID), f"New speaking from @{users[uid].get('username','')} ({uid}). File saved at: {path}")
            except Exception:
                logger.exception("Notify admin failed")
        # optional: do STT & quick eval if OpenAI available (non-blocking)
        if openai.api_key:
            try:
                with open(path, "rb") as audio_file:
                    transcript_text = None
                    try:
                        resp = openai.Audio.transcribe(model="gpt-4o-transcribe", file=audio_file)
                        transcript_text = resp.get("text") if isinstance(resp, dict) else getattr(resp, "text", None)
                    except Exception:
                        audio_file.seek(0)
                        resp = openai.Transcription.create(file=audio_file, model="whisper-1")
                        transcript_text = resp.get("text")
                if transcript_text:
                    bot.send_message(m.chat.id, {"uz":f"📌 Nutqingiz matni:\n{transcript_text}", "en":f"📌 Transcript:\n{transcript_text}", "ru":f"📌 Транскрипт:\n{transcript_text}"}[lang_of(uid)])
                    score = evaluate_speaking_text(transcript_text)
                    if score:
                        bot.send_message(m.chat.id, {"uz":f"⭐ Speaking band (taxminiy): {score}", "en":f"⭐ Speaking band (approx): {score}", "ru":f"⭐ Оценка (прибл.): {score}"}[lang_of(uid)])
            except Exception as e:
                logger.exception("STT error: %s", e)
    except Exception as e:
        logger.exception("Voice handling error: %s", e)
        bot.reply_to(m, {"uz":"Audio saqlashda xato. Iltimos qayta yuboring.","en":"Error saving audio. Please try again.","ru":"Ошибка при сохранении аудио. Попробуйте ещё раз."}[lang_of(uid)])

# speaking eval helper (text-based)
def evaluate_speaking_text(text):
    if not openai.api_key:
        return None
    prompt = (
        "You are an IELTS speaking examiner. Given the transcript, estimate the IELTS Speaking band (0.0-9.0) "
        "based on Fluency & Coherence, Lexical Resource, Grammatical Range & Accuracy, Pronunciation (use text clues). "
        "Return ONE number like 6.5."
        f"\n\nTranscript:\n\"\"\"{text}\"\"\"\n\nAnswer with a single number:"
    )
    try:
        resp = openai.ChatCompletion.create(model="gpt-4o-mini", messages=[{"role":"user","content":prompt}], temperature=0.0, max_tokens=8)
        out = resp["choices"][0]["message"]["content"].strip()
        m = re.search(r"(\d+(?:\.\d+)?)", out)
        if m:
            return m.group(1)
    except Exception as e:
        logger.exception("OpenAI speaking eval error: %s", e)
    return None

# writing grader (rubric)
def grade_writing_with_openai(text, task_type="task2"):
    if not openai.api_key:
        return {"overall_band":5.5,"task_response_band":5.5,"coherence_band":5.5,"lexical_resource_band":5.5,"grammar_band":5.5,"comments":["OpenAI not configured."],"corrected_text":text,"errors":[]}
    prompt = f"""
You are an experienced IELTS writing examiner. Evaluate the text below using official IELTS Writing Band Descriptors.
Return ONLY a JSON object with keys:
- overall_band (float 0.0-9.0)
- task_response_band (float)
- coherence_band (float)
- lexical_resource_band (float)
- grammar_band (float)
- comments (array of short suggestions)
- corrected_text (improved version)
- errors (array up to 5 objects with: sentence, issue, suggestion)

Text:
\"\"\"{text}\"\"\" 
Task type: {task_type}
Respond JSON only.
"""
    try:
        resp = openai.ChatCompletion.create(model="gpt-4o-mini", messages=[{"role":"system","content":"You are a strict IELTS examiner. Output JSON only."},{"role":"user","content":prompt}], temperature=0.0, max_tokens=900)
        raw = resp["choices"][0]["message"]["content"].strip()
        try:
            parsed = json.loads(raw)
            return parsed
        except Exception:
            # try extract JSON substring
            m = re.search(r"\{.*\}", raw, re.S)
            if m:
                try:
                    return json.loads(m.group(0))
                except Exception:
                    logger.warning("Could not parse JSON substring from OpenAI.")
            logger.warning("OpenAI returned non-JSON response: %s", raw[:400])
            return {"overall_band":6.0,"task_response_band":6.0,"coherence_band":6.0,"lexical_resource_band":6.0,"grammar_band":6.0,"comments":["Approximate bands (parse error)."],"corrected_text":text,"errors":[]}
    except Exception as e:
        logger.exception("OpenAI grading error: %s", e)
        return {"overall_band":5.5,"task_response_band":5.5,"coherence_band":5.5,"lexical_resource_band":5.5,"grammar_band":5.5,"comments":["OpenAI error."],"corrected_text":text,"errors":[]}

# Writing handlers
@bot.message_handler(func=lambda m: m.text in ["✍️ Writing (Auto Check)","✍️ Writing (Авто-проверка)","✍️ Writing (Auto Check)"])
def ask_writing_type(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    lang = lang_of(uid)
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    if lang == "uz":
        kb.add("Task 1 — Academic","Task 2 — Essay")
        kb.add("🔙 Asosiy menyu")
        bot.send_message(m.chat.id, "Qaysi writing topshirmoqchisiz? (Task 1 yoki Task 2)", reply_markup=kb)
    elif lang == "ru":
        kb.add("Task 1 — Academic","Task 2 — Essay")
        kb.add("🔙 Главное меню")
        bot.send_message(m.chat.id, "Какое задание отправляете? (Task 1 или Task 2)", reply_markup=kb)
    else:
        kb.add("Task 1 — Academic","Task 2 — Essay")
        kb.add("🔙 Main menu")
        bot.send_message(m.chat.id, "Which writing task? (Task 1 or Task 2)", reply_markup=kb)

@bot.message_handler(func=lambda m: m.text in ["Task 1 — Academic","Task 2 — Essay"])
def writing_task_choice(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    users[uid]["pending_writing"] = "task1" if m.text.startswith("Task 1") else "task2"
    save_json(DATA_FILE, users)
    bot.send_message(m.chat.id, {"uz":"Iltimos, yozma ishni matn shaklida yuboring.","ru":"Пожалуйста, отправьте текст.","en":"Please send your writing text now."}[lang_of(uid)])

# Band calculator entry
@bot.message_handler(func=lambda m: m.text in ["📈 Band kalkulyator","📈 Band calculator","📈 Band калькулятор"])
def open_band_calc(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    bot.send_message(m.chat.id, {"uz":"Qaysi bo‘lim uchun band hisoblamoqchisiz?","en":"Which test do you want to calculate band for?","ru":"Для какого раздела вы хотите рассчитать балл?"}[lang_of(uid)], reply_markup=band_calc_kb(lang_of(uid)))

# Band calc selection handlers
@bot.message_handler(func=lambda m: m.text in ["🎧 Listening","🎧 Listening"])
def choose_listening(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    users[uid]["pending_calc"] = "listening"
    save_json(DATA_FILE, users)
    bot.send_message(m.chat.id, {"uz":"Listening uchun 0–40 oralig‘ida to‘g‘ri javoblar sonini kiriting:","en":"Enter number correct (0–40) for Listening:","ru":"Введите количество правильных ответов (0–40) для Listening:"}[lang_of(uid)])

@bot.message_handler(func=lambda m: m.text in ["📖 Reading (AC)","📖 Reading (AC)"])
def choose_reading_ac(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    users[uid]["pending_calc"] = "reading_ac"
    save_json(DATA_FILE, users)
    bot.send_message(m.chat.id, {"uz":"Reading (Academic) uchun 0–40 oralig‘ida to‘g‘ri javoblar sonini kiriting:","en":"Enter number correct (0–40) for Reading (Academic):","ru":"Введите количество правильных ответов (0–40) для Reading (Academic):"}[lang_of(uid)])

@bot.message_handler(func=lambda m: m.text in ["📗 Reading (GT)","📗 Reading (GT)"])
def choose_reading_gt(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    users[uid]["pending_calc"] = "reading_gt"
    save_json(DATA_FILE, users)
    bot.send_message(m.chat.id, {"uz":"Reading (GT) uchun 0–40 oralig‘ida to‘g‘ri javoblar sonini kiriting:","en":"Enter number correct (0–40) for Reading (GT):","ru":"Введите количество правильных ответов (0–40) для Reading (GT):"}[lang_of(uid)])

# settings entry
@bot.message_handler(func=lambda m: m.text in ["⚙️ Sozlamalar","⚙️ Settings","⚙️ Настройки"])
def open_settings(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    bot.send_message(m.chat.id, {"uz":"Sozlamalar:", "en":"Settings:", "ru":"Настройки:"}[lang_of(uid)], reply_markup=settings_kb(lang_of(uid)))

# stats handler
@bot.message_handler(func=lambda m: m.text in ["📊 Statistikam","📊 My Stats","📊 Статистика"])
def show_stats(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    u = users[str(m.chat.id)]
    msg = (
        f"📊 Sizning statistika:\n"
        f"✅ Topshirilgan vazifalar: {u.get('tasks_done',0)}\n"
        f"⚠️ Jarimalar: {u.get('penalties',0)}\n"
        f"⏰ Wake time: {u.get('wake_time','06:30')}\n"
        f"🌙 Sleep time: {u.get('sleep_time','23:00')}\n"
        f"🧾 Writing topshiriqlar: {len(u.get('writing_submissions',[]))}\n"
        f"🎤 Speaking topshiriqlar: {len(u.get('user_audios',[]))}"
    )
    bot.send_message(m.chat.id, msg)

# writing & speaking handled above; now extend catch-all to handle pending_calc and settings/writing
@bot.message_handler(func=lambda m: True, content_types=['text'])
def catch_all_text(m):
    uid = str(m.chat.id)
    ensure_user(uid, m.from_user.username)
    text = m.text.strip()

    # back to main menu
    if text in ["🔙 Asosiy menyu","🔙 Главное меню","🔙 Main menu"]:
        # clear any pending states for safety
        users[uid]["pending_writing"] = None
        users[uid]["pending_voice"] = False
        users[uid]["pending_calc"] = None
        users[uid]["pending_setting"] = None
        save_json(DATA_FILE, users)
        bot.send_message(m.chat.id, TEXT["main_menu"][lang_of(uid)], reply_markup=main_menu_kb(lang_of(uid)))
        return

    # language quick-change
    if text in LANGS.values():
        choose_language(m)
        return

    # pending setting flows
    if text in ["🕒 Wake time","🌙 Sleep time","🔁 Tilni o'zgartirish","🔁 Change language","🔁 Сменить язык"]:
        # set pending_setting accordingly
        uid = str(m.chat.id)
        ensure_user(uid, m.from_user.username)
        if "Wake" in text or "Wake" in text or "Wake" in text:
            users[uid]["pending_setting"] = "wake_time"
            save_json(DATA_FILE, users)
            bot.send_message(m.chat.id, {"uz":"Iltimos yangi wake time kiriting (HH:MM):","en":"Please enter new wake time (HH:MM):","ru":"Введите новое время пробуждения (HH:MM):"}[lang_of(uid)])
            return
        if "Sleep" in text or "Sleep" in text or "Sleep" in text:
            users[uid]["pending_setting"] = "sleep_time"
            save_json(DATA_FILE, users)
            bot.send_message(m.chat.id, {"uz":"Iltimos yangi sleep time kiriting (HH:MM):","en":"Please enter new sleep time (HH:MM):","ru":"Введите новое время сна (HH:MM):"}[lang_of(uid)])
            return
        # change language shortcut
        users[uid]["pending_setting"] = "language"
        save_json(DATA_FILE, users)
        bot.send_message(m.chat.id, TEXT["choose_language"][lang_of(uid)], reply_markup=language_keyboard())
        return

    # pending calc: expecting numeric 0-40
    if users[uid].get("pending_calc"):
        try:
            val = int(text)
            if not (0 <= val <= 40):
                raise ValueError
        except:
            bot.send_message(m.chat.id, {"uz":"Iltimos 0 dan 40 gacha son kiriting.","en":"Please enter a number between 0 and 40.","ru":"Пожалуйста, введите число от 0 до 40."}[lang_of(uid)])
            return

        kind = users[uid]["pending_calc"]
        users[uid]["pending_calc"] = None
        save_json(DATA_FILE, users)

        def score_from_ranges(correct):
            # mapping similar to listening mapping used earlier
            ranges = [
                (4, 2.5), (9, 3.0), (12, 4.0), (15, 4.5), (18, 5.0),
                (22, 5.5), (26, 6.0), (29, 6.5), (32, 7.0),
                (34, 7.5), (36, 8.0), (38, 8.5)
            ]
            score = 9.0
            for limit, band in ranges:
                if correct <= limit:
                    score = band
                    break
            return score

        # For Reading, Academic and GT slight differences exist in reality.
        # Here we'll reuse same mapping as Listening for simplicity (commonly used).
        band = score_from_ranges(val)
        if kind == "listening":
            bot.send_message(m.chat.id, {"uz":f"🎧 Listening: {val}/40 → Taxminiy band: {band}",
                                         "en":f"🎧 Listening: {val}/40 → Estimated band: {band}",
                                         "ru":f"🎧 Listening: {val}/40 → Оценочный балл: {band}"}[lang_of(uid)])
            return
        elif kind == "reading_ac":
            bot.send_message(m.chat.id, {"uz":f"📖 Reading (AC): {val}/40 → Taxminiy band: {band}",
                                         "en":f"📖 Reading (AC): {val}/40 → Estimated band: {band}",
                                         "ru":f"📖 Reading (AC): {val}/40 → Оценочный балл: {band}"}[lang_of(uid)])
            return
        elif kind == "reading_gt":
            bot.send_message(m.chat.id, {"uz":f"📗 Reading (GT): {val}/40 → Taxminiy band: {band}",
                                         "en":f"📗 Reading (GT): {val}/40 → Estimated band: {band}",
                                         "ru":f"📗 Reading (GT): {val}/40 → Оценочный балл: {band}"}[lang_of(uid)])
            return

    # pending setting input (wake/sleep)
    if users[uid].get("pending_setting"):
        key = users[uid]["pending_setting"]
        users[uid]["pending_setting"] = None
        # language handled earlier
        if key in ["wake_time","sleep_time"]:
            # basic validation HH:MM
            if not re.match(r"^\d{1,2}:\d{2}$", text):
                bot.send_message(m.chat.id, {"uz":"Format HH:MM bo‘lishi kerak (masalan 06:30).","en":"Time must be in HH:MM format (e.g. 06:30).","ru":"Формат должен быть HH:MM (например, 06:30)."}[lang_of(uid)])
                users[uid]["pending_setting"] = key
                save_json(DATA_FILE, users)
                return
            users[uid][key] = text
            save_json(DATA_FILE, users)
            bot.send_message(m.chat.id, {"uz":"Sozlamalar yangilandi.","en":"Settings updated.","ru":"Настройки обновлены."}[lang_of(uid)])
            bot.send_message(m.chat.id, TEXT["main_menu"][lang_of(uid)], reply_markup=main_menu_kb(lang_of(uid)))
            return

    # pending writing?
    if users[uid].get("pending_writing"):
        bot.send_message(m.chat.id, TEXT["writing_received"][lang_of(uid)])
        task_type = users[uid]["pending_writing"]
        result = grade_writing_with_openai(text, task_type=task_type)
        sub = {"task_type":task_type,"submitted_text":text,"result":result,"timestamp":datetime.utcnow().isoformat()}
        users[uid].setdefault("writing_submissions", []).append(sub)
        users[uid]["pending_writing"] = None
        save_json(DATA_FILE, users)
        overall = result.get("overall_band","N/A")
        tr = result.get("task_response_band","N/A")
        cc = result.get("coherence_band","N/A")
        lr = result.get("lexical_resource_band","N/A")
        gra = result.get("grammar_band","N/A")
        comments = result.get("comments",[]) or []
        corrected = result.get("corrected_text","")
        msg = f"📋 Writing Evaluation:\n\nOverall band: {overall}\nTask Response (TR): {tr}\nCoherence & Cohesion (CC): {cc}\nLexical Resource (LR): {lr}\nGrammar (GRA): {gra}\n\nSuggestions:\n"
        for c in comments[:8]:
            msg += f"• {c}\n"
        if corrected:
            msg += "\n📝 Improved version (short):\n" + (corrected[:1500])
        bot.send_message(m.chat.id, msg)
        return

    # default: show main menu
    bot.send_message(m.chat.id, TEXT["main_menu"][lang_of(uid)], reply_markup=main_menu_kb(lang_of(uid)))

# admin commands
@bot.message_handler(commands=["admin"])
def admin_help(m):
    if not is_admin(m.from_user.id):
        bot.reply_to(m, "Siz admin emassiz.")
        return
    text = ("/users - list users\n/broadcast <text> - send to all\n/settask wk day | title | text | video | homework | motivation | speaking_prompt\n/progress <user_id>\n/penalty_reset <user_id>\n/post_channel wk day")
    bot.reply_to(m, text)

@bot.message_handler(commands=["users"])
def admin_users(m):
    if not is_admin(m.from_user.id):
        bot.reply_to(m, "Siz admin emassiz."); return
    reply = []
    for uid,u in users.items():
        reply.append(f"{uid} — @{u.get('username','')} tasks_done:{u.get('tasks_done',0)} penalties:{u.get('penalties',0)}")
    bot.reply_to(m, "\n".join(reply[:2000]) or "No users")

@bot.message_handler(commands=["broadcast"])
def admin_broadcast(m):
    if not is_admin(m.from_user.id):
        bot.reply_to(m, "Siz admin emassiz."); return
    parts = m.text.split(" ",1)
    if len(parts)<2:
        bot.reply_to(m, "Usage: /broadcast <text>"); return
    text = parts[1]
    count=0
    for uid in list(users.keys()):
        try:
            bot.send_message(int(uid), text); count+=1
        except Exception:
            pass
    bot.reply_to(m, f"Broadcast sent to {count} users.")

@bot.message_handler(commands=["progress"])
def admin_progress(m):
    if not is_admin(m.from_user.id):
        bot.reply_to(m, "Siz admin emassiz."); return
    parts = m.text.split()
    if len(parts)<2:
        bot.reply_to(m, "Usage: /progress <user_id>"); return
    uid = parts[1]; u=users.get(uid)
    if not u: bot.reply_to(m, "User not found"); return
    bot.reply_to(m, json.dumps(u, indent=2, ensure_ascii=False)[:4000])

@bot.message_handler(commands=["penalty_reset"])
def admin_penalty_reset(m):
    if not is_admin(m.from_user.id):
        bot.reply_to(m, "Siz admin emassiz."); return
    parts = m.text.split()
    if len(parts)<2:
        bot.reply_to(m, "Usage: /penalty_reset <user_id>"); return
    uid = parts[1]
    if uid in users:
        users[uid]["penalties"]=0; save_json(DATA_FILE, users); bot.reply_to(m, "Penalties reset.")
    else:
        bot.reply_to(m, "User not found")

@bot.message_handler(commands=["settask"])
def admin_settask(m):
    if not is_admin(m.from_user.id):
        bot.reply_to(m, "Siz admin emassiz."); return
    try:
        raw = m.text.replace("/settask","",1).strip()
        parts = [p.strip() for p in raw.split("|")]
        wk_d = parts[0].split(); wk=int(wk_d[0]); dy=int(wk_d[1])
        payload = {"title": parts[1] if len(parts)>1 else "", "text": parts[2] if len(parts)>2 else "", "video": parts[3] if len(parts)>3 and parts[3] else None, "homework": parts[4] if len(parts)>4 else "", "motivation": parts[5] if len(parts)>5 else "", "speaking_prompt": parts[6] if len(parts)>6 else None}
        tasks.setdefault(f"week_{wk}", {})[f"day_{dy}"] = payload
        save_json(TASKS_FILE, tasks)
        bot.reply_to(m, f"Task saved week_{wk} day_{dy}")
    except Exception as e:
        logger.exception("settask error: %s", e); bot.reply_to(m, "Error. Use correct format.")

@bot.message_handler(commands=["post_channel"])
def admin_post_channel(m):
    if not is_admin(m.from_user.id):
        bot.reply_to(m, "Siz admin emassiz."); return
    parts=m.text.split()
    if len(parts)<3:
        bot.reply_to(m, "Usage: /post_channel <wk> <day>"); return
    wk=int(parts[1]); dy=int(parts[2]); task=tasks.get(f"week_{wk}",{}).get(f"day_{dy}")
    if not task: bot.reply_to(m, "Task not found"); return
    lines=[]
    if task.get("title"): lines.append(f"📌 {task['title']}")
    if task.get("text"): lines.append(task["text"])
    if task.get("homework"): lines.append("📝 Homework: " + task["homework"])
    if task.get("motivation"): lines.append("💡 " + task["motivation"])
    if task.get("speaking_prompt"): lines.append("🎤 Speaking prompt: " + task["speaking_prompt"])
    text="\n\n".join(lines)
    markup=None
    if task.get("video"): markup=types.InlineKeyboardMarkup(); markup.add(types.InlineKeyboardButton("📹 Video dars", url=task["video"]))
    try:
        bot.send_message(CHANNEL_ID, text, reply_markup=markup)
        bot.reply_to(m, "Posted to channel.")
    except Exception as e:
        logger.exception("post_channel error: %s", e); bot.reply_to(m, "Error posting to channel. Check channel ID and bot admin.")

# run
if __name__ == "__main__":
    if not tasks:
        tasks = {"week_1": {"day_1": {"title":"Listening Day 1 — Family","text":"Listening focus: family vocabulary and gist understanding.","video":"https://www.youtube.com/watch?v=OGZmbIbbdwA","homework":"Cambridge sample Listening part 1","motivation":"Start small, finish big.","speaking_prompt":"Talk about your family; describe one member."}}}
        save_json(TASKS_FILE, tasks)
        logger.info("Created minimal tasks.json")
    logger.info("✅ IELTS Tutor Bot started")
    bot.infinity_polling()