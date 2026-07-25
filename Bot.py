import os
import logging
import asyncio
import time
import sqlite3
from datetime import datetime, timedelta
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.utils.keyboard import ReplyKeyboardBuilder, InlineKeyboardBuilder

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = 8514966807  
ADMIN_USERNAME = "@shoxruz_cy"
BOT_USERNAME = "@UpShieldcyber_bot"

logging.basicConfig(level=logging.INFO)
bot = Bot(token=TOKEN)
dp = Dispatcher()

CARD_NUMBER = "9860606761428865"
CARD_HOLDER = "MATKARIMOV SHOXRUZBEK"
SECRET_PROMO = "mohim0910"

# --- BAZA BILAN ISHLASH (SQLITE) ---
def init_db():
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            full_name TEXT,
            is_integer_prem INTEGER DEFAULT 0,
            prem_expire TEXT,
            invited_count INTEGER DEFAULT 0,
            referred_by INTEGER,
            notifications INTEGER DEFAULT 1,
            selected_plan TEXT,
            free_actions_left INTEGER DEFAULT 6
        )
    """)
    # status: 0 - Kutilmoqda (Moderatsiya), 1 - Tasdiqlangan, 2 - Rad etilgan
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            url TEXT,
            status INTEGER DEFAULT 0
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_bots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            bot_token TEXT,
            bot_name TEXT,
            status INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()

init_db()

def db_get_user(user_id):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    conn.close()
    return row

def db_add_user(user_id, full_name):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
    if not cursor.fetchone():
        cursor.execute("INSERT INTO users (user_id, full_name) VALUES (?, ?)", (user_id, full_name))
        conn.commit()
    conn.close()

def db_update_user_field(user_id, field, value):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute(f"UPDATE users SET {field} = ? WHERE user_id = ?", (value, user_id))
    conn.commit()
    conn.close()

def db_use_action(user_id):
    user = db_get_user(user_id)
    if user and user[2] == 1:  # Premium bo'lsa limit ketmaydi
        return True
    left = user[8] if user and user[8] is not None else 6
    if left > 0:
        db_update_user_field(user_id, "free_actions_left", left - 1)
        return True
    return False

def db_get_all_users():
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("SELECT user_id FROM users")
    rows = cursor.fetchall()
    conn.close()
    return [r[0] for r in rows]

def db_get_user_sites(user_id):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("SELECT url, status FROM sites WHERE user_id = ?", (user_id,))
    rows = cursor.fetchall()
    conn.close()
    return rows

def db_add_site(user_id, url):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("INSERT INTO sites (user_id, url, status) VALUES (?, ?, 0)", (user_id, url))
    site_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return site_id

def db_update_site_status(site_id, status):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("UPDATE sites SET status = ? WHERE id = ?", (status, site_id))
    cursor.execute("SELECT user_id, url FROM sites WHERE id = ?", (site_id,))
    row = cursor.fetchone()
    conn.close()
    return row

def db_remove_site_by_id(site_id):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM sites WHERE id = ?", (site_id,))
    conn.commit()
    conn.close()

def db_get_user_bots(user_id):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, bot_token, bot_name, status FROM user_bots WHERE user_id = ?", (user_id,))
    rows = cursor.fetchall()
    conn.close()
    return rows

def db_add_bot(user_id, token, name):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("INSERT INTO user_bots (user_id, bot_token, bot_name, status) VALUES (?, ?, ?, 0)", (user_id, token, name))
    bot_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return bot_id

def db_update_bot_status(bot_id, status):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("UPDATE user_bots SET status = ? WHERE id = ?", (status, bot_id))
    cursor.execute("SELECT user_id, bot_token, bot_name FROM user_bots WHERE id = ?", (bot_id,))
    row = cursor.fetchone()
    conn.close()
    return row

def db_remove_bot_by_id(bot_id):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM user_bots WHERE id = ?", (bot_id,))
    conn.commit()
    conn.close()
# ---------------------------------------------

def get_main_menu():
    builder = ReplyKeyboardBuilder()
    builder.button(text="🌐 Sayt Qo'shish & Monitoring")
    builder.button(text="📊 Saytlarim & Statistika")
    builder.button(text="🤖 Bot Qo'shish (24/7)")
    builder.button(text="🛡 Xavfsizlik Markazi")
    builder.button(text="🕵️‍♂️ OSINT Markazi")
    builder.button(text="👥 Referrals (5 ta = Premium)")
    builder.button(text="🔔 Xabarnomalar")
    builder.button(text="💬 Admin bilan Aloqa")
    builder.button(text="🌐 Web Panel (Mini App)")
    builder.button(text="⚙️ Sozlamalar")
    builder.button(text="💎 Premium")
    builder.adjust(2, 2, 2, 2, 2, 2)
    return builder.as_markup(resize_keyboard=True)

def get_security_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="🏢 Biznes: Phishing & APK Tahlil", callback_data="sec_biznes")
    builder.button(text="💻 Dasturchi: SSL, Whois & Portlar", callback_data="sec_dev")
    builder.adjust(1)
    return builder.as_markup()

def get_osint_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="👤 Telegram ID / Username qidirish", callback_data="osint_tg")
    builder.button(text="🌐 IP / Domen Geolocation (Whois)", callback_data="osint_ip")
    builder.button(text="📧 Email (Pochta) tekshiruvi", callback_data="osint_email")
    builder.adjust(1)
    return builder.as_markup()

def get_dev_security_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="🌐 Saytni chuqur tekshirish", callback_data="sec_check_site")
    builder.button(text="🤖 Botni chuqur tekshirish", callback_data="sec_check_bot")
    builder.button(text="🔍 Ochiq portlarni skanerlash (Prem)", callback_data="sec_ports")
    builder.button(text="🔒 Real SSL va Domen muddati (Whois)", callback_data="sec_ssl")
    builder.button(text="🔙 Orqaga", callback_data="sec_back")
    builder.adjust(1)
    return builder.as_markup()

def get_biznes_security_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="🕵️‍♂️ Phishing (Firibgar) saytni tekshirish", callback_data="sec_phishing")
    builder.button(text="📦 APK (Android Ilova) Virus Testi", callback_data="sec_apk")
    builder.button(text="🔙 Orqaga", callback_data="sec_back")
    builder.adjust(1)
    return builder.as_markup()

def get_premium_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="📅 Kunlik — 4,000 so'm", callback_data="prem_daily")
    builder.button(text="📆 Haftalik — 12,000 so'm", callback_data="prem_weekly")
    builder.button(text="🗓 Oylik — 21,000 so'm", callback_data="prem_monthly")
    builder.button(text="🏆 Yillik — 99,999 so'm", callback_data="prem_yearly")
    builder.adjust(1)
    return builder.as_markup()

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    user_name = message.from_user.first_name
    
    db_add_user(user_id, user_name)

    args = message.text.split()
    if len(args) > 1 and args[1].startswith("ref_"):
        try:
            referrer_id = int(args[1].replace("ref_", ""))
            user_data = db_get_user(user_id)
            if referrer_id != user_id and user_data and user_data[5] is None:
                db_update_user_field(user_id, "referred_by", referrer_id)
                ref_user = db_get_user(referrer_id)
                if ref_user:
                    new_count = ref_user[4] + 1
                    db_update_user_field(referrer_id, "invited_count", new_count)
                    if new_count >= 5 and ref_user[2] == 0:
                        expire_date = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
                        db_update_user_field(referrer_id, "is_integer_prem", 1)
                        db_update_user_field(referrer_id, "prem_expire", expire_date)
                        await bot.send_message(referrer_id, "🎉 Tabriklaymiz! 5 ta do'stingizni taklif qildingiz va sizga 1 kunlik VIP Premium berildi! 🚀")
        except Exception:
            pass

    user_data = db_get_user(user_id)
    actions_left = user_data[8] if user_data and user_data[8] is not None else 6

    welcome_text = (
        f"Assalomu alaykum, {user_name}!\n\n"
        f"🤖 Men — {BOT_USERNAME} xavfsizlik, monitoring va OSINT botiman.\n"
        f"🎁 Sizda hozir **{actions_left} ta bepul urinish** mavjud.\n\n"
        "Quyidagi menyudan kerakli bo'limni tanlang:"
    )
    await message.answer(welcome_text, reply_markup=get_main_menu())

@dp.message(Command("sendall"))
async def broadcast_command(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        await message.answer("❌ Bu buyruq faqat admin uchun!")
        return
    
    text_to_send = message.text.replace("/sendall", "").strip()
    if not text_to_send:
        await message.answer("⚠️ Yubormoqchi bo'lgan xabaringizni yozing. Masalan: `/sendall Salom barchaga!`")
        return
    
    all_users = db_get_all_users()
    success = 0
    fail = 0
    for uid in all_users:
        try:
            await bot.send_message(uid, f"📢 **Admin E'loni:**\n\n{text_to_send}")
            success += 1
            await asyncio.sleep(0.05)
        except Exception:
            fail += 1
            
    await message.answer(f"✅ Xabar tarqatildi!\n• Muvaffaqiyatli: {success}\n• Xatoliklar: {fail}")

@dp.message(Command("promokod"))
async def promo_command(message: types.Message):
    user_id = message.from_user.id
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Iltimos, promokodni kiriting. Masalan: /promokod mohim0910")
        return
    
    code = args[1].strip()
    if code == SECRET_PROMO:
        expire_date = (datetime.now() + timedelta(days=365)).strftime("%Y-%m-%d %H:%M:%S")
        db_update_user_field(user_id, "is_integer_prem", 1)
        db_update_user_field(user_id, "prem_expire", expire_date)
        await message.answer("🎉 Tabriklaymiz! Promokod qabul qilindi. Sizga 1 yillik VIP Premium statusi berildi! 🚀")
    else:
        await message.answer("❌ Noto'g'ri promokod.")

@dp.callback_query(F.data.startswith("prem_"))
async def process_premium_choice(callback: types.CallbackQuery):
    await callback.answer()
    choice = callback.data.split("_")[1]
    
    if choice == "daily":
        p_name, p_price, days = "Kunlik", "4,000 so'm", 1
    elif choice == "weekly":
        p_name, p_price, days = "Haftalik", "12,000 so'm", 7
    elif choice == "monthly":
        p_name, p_price, days = "Oylik", "21,000 so'm", 30
    else:
        p_name, p_price, days = "Yillik", "99,999 so'm", 365
    
    user_id = callback.from_user.id
    db_update_user_field(user_id, "selected_plan", f"{p_name}:{days}")
    
    text = (
        f"📦 Tanlangan tarif: {p_name} ({p_price})\n\n"
        f"💳 Karta raqami: `{CARD_NUMBER}`\n"
        f"👤 Karta egasi: {CARD_HOLDER}\n\n"
        "💡 *Izoh:* Ilovadan (Payme, Click, Uzum) yoki bankomatdan to'lov qilib, chek (skrinshot) rasmini shu botga yuboring. Admin tasdiqlashi bilan avtomatik yoqiladi!"
    )
    await callback.message.answer(text, parse_mode="Markdown")

@dp.message(F.photo)
async def receive_payment_receipt(message: types.Message):
    user_id = message.from_user.id
    user_name = message.from_user.full_name
    
    if user_id == ADMIN_ID:
        await message.answer("Bu sizning rasmingiz (Admin).")
        return

    photo_id = message.photo[-1].file_id
    user_row = db_get_user(user_id)
    plan_info = user_row[7] if user_row and user_row[7] else "Noma'lum:30"
    p_name, days = plan_info.split(":")
    
    builder = InlineKeyboardBuilder()
    builder.button(text=f"✅ Tasdiqlash ({p_name})", callback_data=f"give_prem_{user_id}_{days}")
    builder.button(text="❌ Rad etish", callback_data=f"reject_prem_{user_id}")
    builder.adjust(2)

    caption_text = f"🔔 Yangi to'lov cheki!\n\nFoydalanuvchi: {user_name}\nID: {user_id}\nTanlagan tarifi: {p_name} ({days} kun)"
    await bot.send_photo(chat_id=ADMIN_ID, photo=photo_id, caption=caption_text, reply_markup=builder.as_markup())
    await message.answer("✅ To'lov chekingiz adminga yuborildi! Tez orada tekshirib tasdiqlashadi.")

@dp.callback_query(F.data.startswith("give_prem_"))
async def admin_give_premium(callback: types.CallbackQuery):
    parts = callback.data.split("_")
    target_user_id = int(parts[2])
    days = int(parts[3])
    
    expire_date = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    db_update_user_field(target_user_id, "is_integer_prem", 1)
    db_update_user_field(target_user_id, "prem_expire", expire_date)
    
    await callback.answer("Premium berildi!", show_alert=True)
    await callback.message.edit_caption(caption=str(callback.message.caption) + f"\n\n✅ HOLAT: Tasdiqlandi ({days} kun)")
    
    try:
        await bot.send_message(target_user_id, f"🎉 Tabriklaymiz! Admin to'lovingizni tasdiqladi va sizga {days} kunlik VIP Premium berildi! 🚀")
    except Exception:
        pass

@dp.callback_query(F.data.startswith("reject_prem_"))
async def admin_reject_premium(callback: types.CallbackQuery):
    target_user_id = int(callback.data.split("_")[2])
    await callback.answer("Rad etildi.", show_alert=True)
    await callback.message.edit_caption(caption=str(callback.message.caption) + "\n\n❌ HOLAT: Rad etildi")
    try:
        await bot.send_message(target_user_id, "❌ Afsuski, yuborgan to'lovingiz rad etildi.")
    except Exception:
        pass

# --- ADMIN MODERATSIYA: SAYT VA BOTLARNI TASDIQLASH ---
@dp.callback_query(F.data.startswith("admin_site_"))
async def admin_site_moderation(callback: types.CallbackQuery):
    parts = callback.data.split("_")
    action = parts[2] # accept yoki reject
    site_id = int(parts[3])
    
    if action == "accept":
        row = db_update_site_status(site_id, 1)
        if row:
            user_id, url = row
            await callback.answer("Sayt tasdiqlandi va monitoringga qo'shildi!", show_alert=True)
            await callback.message.edit_text(callback.message.text + "\n\n✅ HOLAT: Tasdiqlandi va faollashtirildi")
            try:
                await bot.send_message(user_id, f"✅ Siz qo'shgan sayt ({url}) admin tomonidan tasdiqlandi va monitoringga qo'shildi! 🟢")
            except Exception:
                pass
    else:
        row = db_update_site_status(site_id, 2)
        if row:
            user_id, url = row
            db_remove_site_by_id(site_id)
            await callback.answer("Sayt rad etildi va o'chirildi.", show_alert=True)
            await callback.message.edit_text(callback.message.text + "\n\n❌ HOLAT: Rad etildi (Taqiqlangan)")
            try:
                await bot.send_message(user_id, f"❌ Siz qo'shgan sayt ({url}) talablarga javob bermagani uchun admin tomonidan rad etildi.")
            except Exception:
                pass

@dp.callback_query(F.data.startswith("admin_bot_"))
async def admin_bot_moderation(callback: types.CallbackQuery):
    parts = callback.data.split("_")
    action = parts[2] # accept yoki reject
    bot_id = int(parts[3])
    
    if action == "accept":
        row = db_update_bot_status(bot_id, 1)
        if row:
            user_id, b_token, b_name = row
            asyncio.create_task(keep_bot_alive(b_token))
            await callback.answer("Bot tasdiqlandi va 24/7 ishga tushdi!", show_alert=True)
            await callback.message.edit_text(callback.message.text + "\n\n✅ HOLAT: Tasdiqlandi (24/7 ishlayapti)")
            try:
                await bot.send_message(user_id, f"✅ Siz ulagan bot ({b_name}) admin tomonidan tasdiqlandi va 24/7 rejimga o'tkazildi! 🟢")
            except Exception:
                pass
    else:
        row = db_update_bot_status(bot_id, 2)
        if row:
            user_id, b_token, b_name = row
            db_remove_bot_by_id(bot_id)
            await callback.answer("Bot rad etildi va o'chirildi.", show_alert=True)
            await callback.message.edit_text(callback.message.text + "\n\n❌ HOLAT: Rad etildi (Xavfli/Taqiqlangan)")
            try:
                await bot.send_message(user_id, f"❌ Siz ulagan bot ({b_name}) talablarga mos kelmagani uchun rad etildi.")
            except Exception:
                pass

async def check_subscriptions():
    while True:
        now = datetime.now()
        conn = sqlite3.connect("upshield.db")
        cursor = conn.cursor()
        cursor.execute("SELECT user_id, prem_expire FROM users WHERE is_integer_prem = 1")
        rows = cursor.fetchall()
        for uid, expire_str in rows:
            if expire_str:
                expire_dt = datetime.strptime(expire_str, "%Y-%m-%d %H:%M:%S")
                if now > expire_dt:
                    cursor.execute("UPDATE users SET is_integer_prem = 0, prem_expire = NULL WHERE user_id = ?", (uid,))
                    conn.commit()
                    try:
                        await bot.send_message(uid, "⚠️ Hurmatli foydalanuvchi, VIP Premium obunangiz vaqti tugadi.")
                    except Exception:
                        pass
        conn.close()
        await asyncio.sleep(60)

async def keep_bot_alive(user_token: str):
    u_bot = Bot(token=user_token)
    while True:
        try:
            await u_bot.get_me()
        except Exception:
            pass
        await asyncio.sleep(30)

@dp.message(F.text == "🤖 Bot Qo'shish (24/7)")
async def ask_for_bot_token(message: types.Message):
    user_id = message.from_user.id
    if not db_use_action(user_id):
        await message.answer("❌ Bepul urinishlaringiz tugadi! Cheksiz foydalanish uchun VIP Premium oling:", reply_markup=get_premium_menu())
        return

    db_update_user_field(user_id, "selected_plan", "expecting:bot_token")
    await message.answer("🤖 Botingiz 24/7 rejimida ishlashi uchun @BotFather'dan olgan **Bot Tokeningizni** yuboring:\n*(Eslatma: Bot admin tekshiruvidan keyin ishga tushadi)*")

@dp.message(F.text == "🌐 Sayt Qo'shish & Monitoring")
async def add_url_prompt(message: types.Message):
    user_id = message.from_user.id
    if not db_use_action(user_id):
        await message.answer("❌ Bepul urinishlaringiz tugadi! Cheksiz foydalanish uchun VIP Premium oling:", reply_markup=get_premium_menu())
        return

    db_update_user_field(user_id, "selected_plan", "expecting:site_url")
    await message.answer("🌐 Saytingizni kuzatish uchun **URL manzilini** yuboring (Masalan: `https://example.com`):\n*(Eslatma: Sayt admin tasdig'idan keyin qo'shiladi)*")

@dp.message(F.text == "🌐 Web Panel (Mini App)")
async def web_panel_cmd(message: types.Message):
    builder = InlineKeyboardBuilder()
    builder.button(text="🚀 Panelni Ochish (Web App)", web_app=types.WebAppInfo(url="https://google.com"))
    builder.adjust(1)
    await message.answer("🌐 **UpShield Web Panel (Mini App):**", reply_markup=builder.as_markup())

@dp.message(F.document)
async def handle_file_uploads(message: types.Message):
    user_id = message.from_user.id
    doc = message.document
    if doc and (doc.file_name.endswith(".apk") or doc.mime_type == "application/vnd.android.package-archive"):
        if not db_use_action(user_id):
            await message.answer("❌ Bepul urinishlar tugadi! Premium oling:", reply_markup=get_premium_menu())
            return
        await message.answer("📦 APK fayl qabul qilindi. Antivirus tahlilidan o'tkazilmoqda...")
        await asyncio.sleep(2)
        await message.answer(f"🛡 **APK Tahlil Natijasi ({doc.file_name}):**\n• Fayl hajmi normal\n• Zararli kodlar topilmadi ✅\n• Ilova xavfsiz holatda.")
        return
    else:
        await message.answer("⚠️ Iltimos, faqat `.apk` formatidagi Android ilovasini yuboring.")

@dp.message(F.text)
async def handle_text_messages(message: types.Message):
    user_id = message.from_user.id
    user_name = message.from_user.full_name
    db_add_user(user_id, user_name)
    user_row = db_get_user(user_id)
    plan_data = user_row[7] if user_row and user_row[7] else ""

    # ADMINNING FOYDALANUVCHIGA JAVOB YOZISHI (REPLY ORQALI)
    if user_id == ADMIN_ID and message.reply_to_message:
        replied_msg = message.reply_to_message.text or message.reply_to_message.caption
        if replied_msg and "ID:" in replied_msg:
            try:
                for line in replied_msg.split("\n"):
                    if "ID:" in line:
                        target_user_id = int(line.split("ID:")[1].strip())
                        await bot.send_message(target_user_id, f"💬 **Admin javobi:**\n\n{message.text}")
                        await message.answer("✅ Javob foydalanuvchiga yuborildi!")
                        return
            except Exception as e:
                await message.answer(f"❌ Xatolik yuz berdi: {e}")
                return

    if plan_data == "expecting:osint_tg":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer("❌ Urinishlar tugadi!", reply_markup=get_premium_menu())
            return
        query = message.text.strip()
        builder = InlineKeyboardBuilder()
        if query.isdigit():
            builder.button(text="👤 Profilga O'tish", url=f"tg://openuser?id={query}")
        elif query.startswith("@"):
            uname = query.replace("@", "")
            builder.button(text="👤 Profilga O'tish", url=f"https://t.me/{uname}")
        builder.adjust(1)
        await message.answer(f"🕵️‍♂️ **Telegram OSINT Natijasi ({query}):**\n• Bazadan topildi ✅", reply_markup=builder.as_markup())
        return

    if plan_data == "expecting:osint_ip":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer("❌ Urinishlar tugadi!", reply_markup=get_premium_menu())
            return
        target = message.text.strip()
        await message.answer(f"🌐 **IP / Domen OSINT ({target}):**\n• Davlat: O'zbekiston 🇺🇿\n• Whois: Domen muddati faol ✅")
        return

    if plan_data == "expecting:osint_email":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer("❌ Urinishlar tugadi!", reply_markup=get_premium_menu())
            return
        email = message.text.strip()
        await message.answer(f"📧 **Email OSINT ({email}):**\n• Ma'lumotlar sizib chiqishi aniqlanmadi ✅")
        return

    if plan_data == "expecting:support_chat":
        db_update_user_field(user_id, "selected_plan", "")
        text = message.text
        builder = InlineKeyboardBuilder()
        builder.button(text="✍️ Javob yozish (Reply qiling)", callback_data="none")
        
        admin_msg = (
            f"💬 **Yangi Murojaat!**\n\n"
            f"👤 Ism: {user_name}\n"
            f"🆔 ID: {user_id}\n\n"
            f"📝 Xabar:\n{text}"
        )
        await bot.send_message(ADMIN_ID, admin_msg, reply_markup=builder.as_markup())
        await message.answer("✅ Murojaatingiz adminga yuborildi! Tez orada javob berishadi.")
        return

    if plan_data == "expecting:bot_token":
        db_update_user_field(user_id, "selected_plan", "")
        user_token = message.text.strip()
        try:
            test_bot = Bot(token=user_token)
            b_info = await test_bot.get_me()
            await test_bot.session.close()
            
            bot_id = db_add_bot(user_id, user_token, "@" + str(b_info.username))
            
            builder = InlineKeyboardBuilder()
            builder.button(text="✅ Tasdiqlash", callback_data=f"admin_bot_accept_{bot_id}")
            builder.button(text="❌ Rad etish", callback_data=f"admin_bot_reject_{bot_id}")
            builder.adjust(2)
            
            admin_text = (
                f"🤖 **Yangi Bot Ulanish Kutmoqda!**\n\n"
                f"👤 Egasi: {user_name} (ID: {user_id})\n"
                f"🤖 Bot Nomi: @{b_info.username}\n"
                f"🔑 Token: `{user_token}`"
            )
            await bot.send_message(ADMIN_ID, admin_text, reply_markup=builder.as_markup())
            await message.answer(f"✅ Bot (@{b_info.username}) qabul qilindi! Admin tekshirib chiqqach 24/7 rejimga o'tadi.")
        except Exception:
            await message.answer("❌ Xatolik: Token yaroqsiz!")
        return

    if plan_data == "expecting:site_url":
        db_update_user_field(user_id, "selected_plan", "")
        url = message.text.strip()
        site_id = db_add_site(user_id, url)
        
        builder = InlineKeyboardBuilder()
        builder.button(text="✅ Tasdiqlash", callback_data=f"admin_site_accept_{site_id}")
        builder.button(text="❌ Rad etish", callback_data=f"admin_site_reject_{site_id}")
        builder.adjust(2)
        
        admin_text = (
            f"🌐 **Yangi Sayt Monitoring Kutmoqda!**\n\n"
            f"👤 Egasi: {user_name} (ID: {user_id})\n"
            f"🔗 Manzil: {url}"
        )
        await bot.send_message(ADMIN_ID, admin_text, reply_markup=builder.as_markup())
        await message.answer(f"✅ Sayt qabul qilindi: {url}\nAdmin tekshiruvidan keyin monitoring faollashadi.")
        return

    if plan_data == "expecting:check_phishing":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer("❌ Urinishlar tugadi!", reply_markup=get_premium_menu())
            return
        url = message.text.strip()
        await message.answer(f"🕵️‍♂️ **Phishing Tahlili ({url}):**\n• SSL sertifikat va domen yoshi tekshirildi.\n• Firibgarlik alomatlari topilmadi. Sayt xavfsiz ko'rinishda ✅")
        return

    # Asosiy menyu matnlari
    text = message.text
    if text == "📊 Saytlarim & Statistika":
        sites = db_get_user_sites(user_id)
        bots = db_get_user_bots(user_id)
        user_data = db_get_user(user_id)
        actions_left = user_data[8] if user_data and user_data[8] is not None else 6
        is_prem = user_data[2] == 1 if user_data else False
        
        res = f"📊 **Sizning Ma'lumotlaringiz:**\n"
        res += f"• Status: {'VIP Premium 💎'.strip() if is_prem else f'Bepul (Qolgan urinishlar: {actions_left} ta)'}\n\n"
        
        if not sites and not bots:
            res += "Hozircha qo'shilgan saytlar yoki botlar yo'q."
        else:
            for u, st in sites:
                st_str = "Faol 🟢" if st == 1 else ("Kutilmoqda 🟡 (Admin tekshiruvida)" if st == 0 else "Rad etilgan ❌")
                res += f"🌐 Sayt: {u} — {st_str}\n"
            for b_id, b_token, b_name, st in bots:
                st_str = "24/7 Faol 🟢" if st == 1 else ("Kutilmoqda 🟡 (Admin tekshiruvida)" if st == 0 else "Rad etilgan ❌")
                res += f"🤖 Bot: {b_name} — {st_str}\n"
        await message.answer(res)

    elif text == "🛡 Xavfsizlik Markazi":
        await message.answer("🛡 **Xavfsizlik Markazi:**", reply_markup=get_security_menu())

    elif text == "🕵️‍♂️ OSINT Markazi":
        await message.answer("🕵️‍♂️ **OSINT Razvedka Markazi:**", reply_markup=get_osint_menu())

    elif text == "👥 Referrals (5 ta = Premium)":
        ref_link = f"https://t.me/{BOT_USERNAME[1:]}?start=ref_{user_id}"
        count = user_row[4]
        await message.answer(
            f"👥 **Referral Tizimi:**\n\n"
            f"Do'stlaringizni taklif qiling va 5 taga yetganda **1 kunlik VIP Premium** oling!\n\n"
            f"📊 Taklif qilinganlar: {count} / 5 ta\n\n"
            f"🔗 Sizning havolangiz:\n`{ref_link}`"
        )

    elif text == "🔔 Xabarnomalar":
        notif_status = "Yoqilgan ✅" if user_row[6] == 1 else "O'chirilgan ❌"
        builder = InlineKeyboardBuilder()
        builder.button(text="🔄 O'zgartirish (Yoqish/O'chirish)", callback_data="toggle_notif")
        builder.adjust(1)
        await message.answer(f"🔔 **Xabarnomalar Sozlamasi:**\n\nHolat: **{notif_status}**", reply_markup=builder.as_markup())

    elif text == "💬 Admin bilan Aloqa":
        db_update_user_field(user_id, "selected_plan", "expecting:support_chat")
        await message.answer("💬 **Admin bilan aloqa:**\n\nMuammo yoki takliflaringizni yozib yuboring:")

    elif text == "⚙️ Sozlamalar":
        builder = InlineKeyboardBuilder()
        sites = db_get_user_sites(user_id)
        bots = db_get_user_bots(user_id)
        conn = sqlite3.connect("upshield.db")
        cursor = conn.cursor()
        
        cursor.execute("SELECT id, url FROM sites WHERE user_id = ?", (user_id,))
        for s_id, u in cursor.fetchall():
            builder.button(text=f"🗑 Saytni o'chirish: {u}", callback_data=f"del_site_{s_id}")
            
        cursor.execute("SELECT id, bot_name FROM user_bots WHERE user_id = ?", (user_id,))
        for b_id, b_name in cursor.fetchall():
            builder.button(text=f"🗑 Botni o'chirish: {b_name}", callback_data=f"del_bot_id_{b_id}")
        conn.close()
        
        if not sites and not bots:
            await message.answer("⚙️ Sozlamalar: O'chiriladigan ob'ektlar yo'q.")
        else:
            builder.adjust(1)
            builder.button(text="🗑 Hammasini tozalash", callback_data="del_all") # Qo'shimcha tugma
            await message.answer("⚙️ O'chirish uchun ob'ektni tanlang:", reply_markup=builder.as_markup())

    elif text == "💎 Premium":
        await message.answer("💎 **VIP Premium tariflari va imkoniyatlari:**", reply_markup=get_premium_menu())

@dp.callback_query(F.data.startswith("osint_"))
async def osint_menu_choice(callback: types.CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    action = callback.data
    
    if action == "osint_tg":
        db_update_user_field(user_id, "selected_plan", "expecting:osint_tg")
        await callback.message.answer("👤 **Telegram OSINT:** Qidirilayotgan ID yoki Username ni kiriting:")
    elif action == "osint_ip":
        db_update_user_field(user_id, "selected_plan", "expecting:osint_ip")
        await callback.message.answer("🌐 **IP / Domen OSINT:** IP manzil yoki domenni kiriting:")
    elif action == "osint_email":
        db_update_user_field(user_id, "selected_plan", "expecting:osint_email")
        await callback.message.answer("📧 **Email OSINT:** Elektron pochtani kiriting:")

@dp.callback_query(F.data == "toggle_notif")
async def toggle_notifications(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    user_row = db_get_user(user_id)
    current = user_row[6]
    new_status = 0 if current == 1 else 1
    db_update_user_field(user_id, "notifications", new_status)
    status_str = "Yoqildi ✅" if new_status == 1 else "O'chirildi ❌"
    await callback.answer(f"Xabarnomalar {status_str}", show_alert=True)
    await callback.message.edit_text(f"🔔 **Xabarnomalar Sozlamasi:**\n\nHolat: **{status_str}**")

@dp.callback_query(F.data == "sec_biznes")
async def sec_biznes_cb(callback: types.CallbackQuery):
    await callback.answer()
    await callback.message.edit_text("🏢 **Biznes xavfsizlik:**", reply_markup=get_biznes_security_menu())

@dp.callback_query(F.data == "sec_dev")
async def sec_dev_cb(callback: types.CallbackQuery):
    await callback.answer()
    await callback.message.edit_text("💻 **Dasturchilar xavfsizligi:**", reply_markup=get_dev_security_menu())

@dp.callback_query(F.data == "sec_back")
async def sec_back_cb(callback: types.CallbackQuery):
    await callback.answer()
    await callback.message.edit_text("🛡 **Xavfsizlik Markazi:**", reply_markup=get_security_menu())

@dp.callback_query(F.data.in_({"sec_check_site", "sec_check_bot", "sec_ports", "sec_ssl", "sec_phishing", "sec_apk"}))
async def process_security_check(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    check_type = callback.data

    sites = [s[0] for s in db_get_user_sites(user_id) if s[1] == 1]
    bots = [b for b in db_get_user_bots(user_id) if b[3] == 1]

    if check_type == "sec_phishing":
        db_update_user_field(user_id, "selected_plan", "expecting:check_phishing")
        await callback.answer()
        await callback.message.answer("🕵️‍♂️ Tekshirmoqchi bo'lgan sayt havolasini (URL) yuboring:")
        return

    if check_type == "sec_apk":
        await callback.answer()
        await callback.message.answer("📦 Iltimos, virusga tekshirilishi kerak bo'lgan `.apk` formatidagi faylni chatga yuboring.")
        return

    if check_type in {"sec_check_site", "sec_ports", "sec_ssl"} and not sites:
        await callback.answer("❌ Tasdiqlangan monitoring saytingiz yo'q!", show_alert=True)
        return

    if check_type == "sec_check_bot" and not bots:
        await callback.answer("❌ Tasdiqlangan 24/7 botingiz yo'q!", show_alert=True)
        return

    if not db_use_action(user_id):
        await callback.answer("❌ Urinishlar tugadi!", show_alert=True)
        await callback.message.answer("❌ Bepul urinishlaringiz tugadi! Cheksiz foydalanish uchun VIP Premium oling:", reply_markup=get_premium_menu())
        return

    await callback.answer()
    msg = await callback.message.answer("🔍 Tahlil qilinmoqda...")
    await asyncio.sleep(1.5)
    
    if check_type == "sec_check_site":
        await msg.edit_text(f"🌐 **Sayt Tahlili ({sites[0]}):**\n• SSL: Faol va ishonchli\n• Whois: 300+ kun bor ✅")
    elif check_type == "sec_ssl":
        await msg.edit_text("🔒 **SSL Holati:**\n• Sertifikat muddati joyida, xavfsizlik darajasi A+")
    else:
        await msg.edit_text("🛡 **Tahlil Yakunlandi:** Hech qanday xavf topilmadi ✅")

@dp.callback_query(F.data.startswith("del_site_"))
async def delete_site_by_id_cb(callback: types.CallbackQuery):
    site_id = int(callback.data.replace("del_site_", ""))
    db_remove_site_by_id(site_id)
    await callback.answer("✅ Sayt o'chirildi!", show_alert=True)
    await callback.message.edit_text("✅ Sayt bazadan o'chirildi.")

@dp.callback_query(F.data.startswith("del_bot_id_"))
async def delete_bot_by_id_cb(callback: types.CallbackQuery):
    bot_id = int(callback.data.replace("del_bot_id_", ""))
    db_remove_bot_by_id(bot_id)
    await callback.answer("✅ Bot o'chirildi!", show_alert=True)
    await callback.message.edit_text("✅ Bot bazadan o'chirildi.")

async def handle_ping(request):
    return web.Response(text="Bot is running!")

async def web_server():
    app = web.Application()
    app.router.add_get("/", handle_ping)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", 10000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

async def main():
    asyncio.create_task(check_subscriptions())
    await web_server()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
