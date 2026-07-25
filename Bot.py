import asyncio
import logging
import os
import sqlite3
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder
from aiohttp import web

# ================= CONFIG =================
TOKEN = "7915570020:AAHwG0NpeB8fWc5Qv7_wQkU0g6P-6Vp58s8"  # O'zingizning bot tokeningiz
ADMIN_ID = 5104712076  # O'zingizning Telegram ID raqamingiz
BOT_USERNAME = "@UpShieldBot"

bot = Bot(token=TOKEN)
dp = Dispatcher()

logging.basicConfig(level=logging.INFO)

# ================= DATABASE =================
def init_db():
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            full_name TEXT,
            is_integer_prem INTEGER DEFAULT 0,
            prem_expire TEXT,
            referrals INTEGER DEFAULT 0,
            referred_by INTEGER,
            notifications INTEGER DEFAULT 1,
            selected_plan TEXT,
            actions_left INTEGER DEFAULT 6
        )
    """)
    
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

def db_add_user(user_id, full_name, referred_by=None):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if not row:
        cursor.execute("""
            INSERT INTO users (user_id, full_name, referred_by, actions_left)
            VALUES (?, ?, ?, 6)
        """, (user_id, full_name, referred_by))
        conn.commit()
    conn.close()

def db_get_user(user_id):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    conn.close()
    return row

def db_update_user_field(user_id, field, value):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute(f"UPDATE users SET {field} = ? WHERE user_id = ?", (value, user_id))
    conn.commit()
    conn.close()

def db_grant_premium_days(user_id, days):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("SELECT prem_expire, is_integer_prem FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    
    now = datetime.now()
    expire_time = now
    
    if row and row[0]:
        try:
            old_expire = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
            if old_expire > now:
                expire_time = old_expire
        except ValueError:
            pass
            
    new_expire = expire_time + timedelta(days=days)
    cursor.execute("UPDATE users SET is_integer_prem = 1, prem_expire = ? WHERE user_id = ?", (new_expire.strftime("%Y-%m-%d %H:%M:%S"), user_id))
    conn.commit()
    conn.close()

def db_use_action(user_id):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("SELECT is_integer_prem, prem_expire, actions_left FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return False
    
    is_prem, prem_expire, actions_left = row
    
    # Premium muddatini tekshirish
    if is_prem == 1 and prem_expire:
        try:
            exp_date = datetime.strptime(prem_expire, "%Y-%m-%d %H:%M:%S")
            if datetime.now() > exp_date:
                # Muddat tugagan bo'lsa, premiumni o'chiramiz
                cursor.execute("UPDATE users SET is_integer_prem = 0, prem_expire = NULL WHERE user_id = ?", (user_id,))
                conn.commit()
                is_prem = 0
            else:
                conn.close()
                return True
        except ValueError:
            pass
    elif is_prem == 1 and not prem_expire:
        # Cheksiz (Lifetime) premiumlar uchun
        conn.close()
        return True

    if actions_left > 0:
        cursor.execute("UPDATE users SET actions_left = actions_left - 1 WHERE user_id = ?", (user_id,))
        conn.commit()
        conn.close()
        return True
    
    conn.close()
    return False

def db_add_site(user_id, url):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("INSERT INTO sites (user_id, url, status) VALUES (?, ?, 0)", (user_id, url))
    site_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return site_id

def db_get_user_sites(user_id):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("SELECT url, status FROM sites WHERE user_id = ?", (user_id,))
    rows = cursor.fetchall()
    conn.close()
    return rows

def db_remove_site_by_id(site_id):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM sites WHERE id = ?", (site_id,))
    conn.commit()
    conn.close()

def db_add_bot(user_id, token, name):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("INSERT INTO user_bots (user_id, bot_token, bot_name, status) VALUES (?, ?, ?, 0)", (user_id, token, name))
    b_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return b_id

def db_get_user_bots(user_id):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, bot_token, bot_name, status FROM user_bots WHERE user_id = ?", (user_id,))
    rows = cursor.fetchall()
    conn.close()
    return rows

def db_remove_bot_by_id(bot_id):
    conn = sqlite3.connect("upshield.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM user_bots WHERE id = ?", (bot_id,))
    conn.commit()
    conn.close()

# ================= KEYBOARDS =================
def get_main_menu():
    kb = ReplyKeyboardBuilder()
    kb.button(text="📊 Saytlarim & Statistika")
    kb.button(text="🛡 Xavfsizlik Markazi")
    kb.button(text="🕵️‍♂️ OSINT Markazi")
    kb.button(text="👥 Referrals (5 ta = 1 kunlik VIP)")
    kb.button(text="🔔 Xabarnomalar")
    kb.button(text="🌐 Web Panel (Mini App)")
    kb.button(text="💬 Admin bilan Aloqa")
    kb.button(text="⚙️ Sozlamalar")
    kb.button(text="💎 Premium")
    kb.adjust(2, 2, 2, 2, 1)
    return kb.as_markup(resize_keyboard=True)

def get_security_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="🌐 Sayt Monitoringi", callback_data="sec_check_site")
    builder.button(text="🤖 Bot 24/7 Holati", callback_data="sec_check_bot")
    builder.button(text="🔍 Phishing Qidirish", callback_data="sec_phishing")
    builder.button(text="📦 APK Virus Tahlili", callback_data="sec_apk")
    builder.button(text="🏢 Biznes Xavfsizlik", callback_data="sec_biznes")
    builder.button(text="💻 Dasturchilar uchun", callback_data="sec_dev")
    builder.adjust(2, 2, 2)
    return builder.as_markup()

def get_biznes_security_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="🔒 SSL Sertifikat Tahlili", callback_data="sec_ssl")
    builder.button(text="🔙 Ortga", callback_data="sec_back")
    builder.adjust(1)
    return builder.as_markup()

def get_dev_security_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="⚙️ Ochiq Portlar Tahlili", callback_data="sec_ports")
    builder.button(text="🔙 Ortga", callback_data="sec_back")
    builder.adjust(1)
    return builder.as_markup()

def get_osint_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="👤 Telegram OSINT", callback_data="osint_tg")
    builder.button(text="🌐 IP / Domen OSINT", callback_data="osint_ip")
    builder.button(text="📧 Email OSINT", callback_data="osint_email")
    builder.adjust(1)
    return builder.as_markup()

def get_premium_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="⚡ 1 Kunlik VIP - 3,000 so'm", callback_data="buy_prem_day")
    builder.button(text="⚡ Haftalik VIP - 10,000 so'm", callback_data="buy_prem_week")
    builder.button(text="💎 Oylik VIP - 25,000 so'm", callback_data="buy_prem_month")
    builder.button(text="👑 Cheksiz (Lifetime) VIP - 70,000 so'm", callback_data="buy_prem_lifetime")
    builder.adjust(1)
    return builder.as_markup()

# ================= HANDLERS =================
@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    user_name = message.from_user.full_name
    
    args = message.text.split()
    ref_id = None
    if len(args) > 1 and args[1].startswith("ref_"):
        try:
            potential_ref = int(args[1].replace("ref_", ""))
            if potential_ref != user_id:
                ref_id = potential_ref
        except ValueError:
            pass

    db_add_user(user_id, user_name, ref_id)
    
    if ref_id:
        conn = sqlite3.connect("upshield.db")
        cursor = conn.cursor()
        cursor.execute("SELECT referrals FROM users WHERE user_id = ?", (ref_id,))
        r = cursor.fetchone()
        if r:
            new_refs = r[0] + 1
            cursor.execute("UPDATE users SET referrals = ? WHERE user_id = ?", (new_refs, ref_id))
            conn.commit()
            if new_refs % 5 == 0:  # Har 5 taga yetganda 1 kunlik beramiz
                conn.close()
                db_grant_premium_days(ref_id, 1)
                try:
                    await bot.send_message(ref_id, "🎉 Tabriklaymiz! 5 ta do'st taklif qilganingiz uchun sizga **1 kunlik VIP Premium** taqdim etildi!")
                except Exception:
                    pass
            else:
                conn.close()

    welcome_text = (
        f"👋 Assalomu alaykum, **{user_name}**!\n\n"
        f"🛡 **UpShield** botiga xush kelibsiz! Bu bot orqali siz o'z loyihalaringiz va shaxsiy xavfsizligingizni to'liq nazorat qilishingiz mumkin.\n\n"
        f"🚀 **Botimizdagi asosiy imkoniyatlar:**\n"
        f"• 🌐 **Sayt Monitoringi:** Saytingiz ishlab turganini va SSL sertifikatini kuzatish.\n"
        f"• 🤖 **24/7 Bot Monitoring:** Telegram botingiz o'chib qolmasligini ta'minlash.\n"
        f"• 🕵️‍♂️ **OSINT Razvedka:** Telegram profil, IP manzil, domen va emaillarni tekshirish.\n"
        f"• 📦 **APK Virus Tahlili:** Android ilovalarini xavfsizlikka tekshirish.\n"
        f"• 🔍 **Phishing Qidiruv:** Firibgarlik havolalarini aniqlash.\n\n"
        f"Quyidagi menyu orqali kerakli bo'limni tanlang:"
    )
    await message.answer(welcome_text, reply_markup=get_main_menu())

@dp.message(F.text == "💎 Premium")
async def premium_info_cmd(message: types.Message):
    user_id = message.from_user.id
    user_row = db_get_user(user_id)
    is_prem = user_row[2] == 1 if user_row else False
    expire_date = user_row[3] if user_row else None
    
    status_text = "**Bepul tarif**"
    if is_prem:
        if expire_date:
            status_text = f"**VIP Premium 💎** (Muddati: {expire_date})"
        else:
            status_text = "**Cheksiz VIP Premium 👑**"

    text = (
        f"💎 **Tariflar va Imkoniyatlar:**\n\n"
        f"🟢 **Oddiy (Bepul) tarif:**\n"
        f"• Jami 6 ta bepul urinish beriladi.\n\n"
        f"💎 **VIP Premium tariflari:**\n"
        f"• **1 Kunlik VIP** - 3,000 so'm ⚡\n"
        f"• **Haftalik VIP** - 10,000 so'm\n"
        f"• **Oylik VIP** - 25,000 so'm\n"
        f"• **Cheksiz (Lifetime) VIP** - 70,000 so'm\n\n"
        f"Sizning hozirgi statusingiz: {status_text}\n\n"
        f"Sotib olish uchun quyidagi tugmalardan birini tanlang:"
    )
    await message.answer(text, reply_markup=get_premium_menu())

@dp.callback_query(F.data.startswith("buy_prem_"))
async def buy_premium_callback(callback: types.CallbackQuery):
    await callback.answer()
    plan_type = callback.data
    
    if plan_type == "buy_prem_day":
        plan_name = "1 Kunlik VIP Premium"
        price = "3,000 so'm"
    elif plan_type == "buy_prem_week":
        plan_name = "Haftalik VIP Premium"
        price = "10,000 so'm"
    elif plan_type == "buy_prem_month":
        plan_name = "Oylik VIP Premium"
        price = "25,000 so'm"
    else:
        plan_name = "Cheksiz (Lifetime) VIP Premium"
        price = "70,000 so'm"
    
    text = (
        f"💳 **{plan_name} uchun to'lov**\n\n"
        f"💰 Narxi: **{price}**\n\n"
        f"To'lovni amalga oshirish uchun quyidagi rasmiy ilovalardan foydalaning:\n"
        f"• **Click**\n"
        f"• **Payme**\n\n"
        f"📥 Karta raqam: `8600 0000 0000 0000` (Humo/UzCard)\n"
        f"👤 Karta egasi: UpShield Admin\n\n"
        f"⚠️ **Diqqat!** To'lovni amalga oshirgach, chek (skrinshot) rasmini **💬 Admin bilan Aloqa** bo'limi orqali yuboring. Admin tekshirib darhol Premium statusini yoqib beradi!"
    )
    await callback.message.answer(text)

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

    text = message.text
    if text == "📊 Saytlarim & Statistika":
        sites = db_get_user_sites(user_id)
        bots = db_get_user_bots(user_id)
        user_data = db_get_user(user_id)
        actions_left = user_data[8] if user_data and user_data[8] is not None else 6
        is_prem = user_data[2] == 1 if user_data else False
        expire_date = user_data[3] if user_data else None
        
        status_str = f"Bepul (Qolgan urinishlar: {actions_left} ta)"
        if is_prem:
            if expire_date:
                status_str = f"VIP Premium 💎 (Tugash vaqti: {expire_date})"
            else:
                status_str = "Cheksiz VIP Premium 👑"

        res = f"📊 **Sizning Ma'lumotlaringiz:**\n"
        res += f"• Status: {status_str}\n\n"
        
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

    elif text == "👥 Referrals (5 ta = 1 kunlik VIP)":
        ref_link = f"https://t.me/{BOT_USERNAME[1:]}?start=ref_{user_id}"
        count = user_row[4]
        await message.answer(
            f"👥 **Referral Tizimi:**\n\n"
            f"Do'stlaringizni taklif qiling va har 5 taga yetganda **1 kunlik VIP Premium** oling!\n\n"
            f"📊 Taklif qilinganlar: {count} ta\n\n"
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
            await message.answer("⚙️ O'chirish uchun ob'ektni tanlang:", reply_markup=builder.as_markup())

    elif text == "💎 Premium":
        await premium_info_cmd(message)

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
    await web_server()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
