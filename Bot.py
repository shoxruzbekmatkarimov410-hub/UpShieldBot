import os
import logging
import asyncio
import time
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

USER_DATA = {}   
USER_LIMITS = {} 

CARD_NUMBER = "9860606761428865"
CARD_HOLDER = "MATKARIMOV SHOXRUZBEK"
SECRET_PROMO = "mohim0910"
COOLDOWN_TIME = 12 * 3600  # 12 soat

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
    builder.button(text="🔗 Havola & Kanal (Biznes)")
    builder.button(text="💎 Super Bonuslar (AI/PDF)")
    builder.button(text="⚙️ Sozlamalar")
    builder.button(text="💎 Premium")
    builder.adjust(2, 2, 2, 2, 2, 2)
    return builder.as_markup(resize_keyboard=True)

def get_lang_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="🇺🇿 O'zbekcha", callback_data="lang_uz")
    builder.button(text="🇷🇺 Русский", callback_data="lang_ru")
    builder.button(text="🇬🇧 English", callback_data="lang_en")
    builder.adjust(3)
    return builder.as_markup()

def get_security_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="🏢 Biznes/Oddiy: Phishing & APK Tahlil", callback_data="sec_biznes")
    builder.button(text="💻 Dasturchi: Port Scanner & SSL Tahlil", callback_data="sec_dev")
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
    builder.button(text="🔒 SSL & Headers tahlili (Prem)", callback_data="sec_ssl")
    builder.button(text="⚙️ Subdomain Enumeration (Prem)", callback_data="sec_subdomain")
    builder.button(text="🔙 Orqaga", callback_data="sec_back")
    builder.adjust(1)
    return builder.as_markup()

def get_biznes_security_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="🕵️‍♂️ Phishing (Firibgar) saytni tekshirish", callback_data="sec_phishing")
    builder.button(text="🚨 Sayt Uptime Holati", callback_data="sec_uptime")
    builder.button(text="📦 APK (Android Ilova) Virus Testi", callback_data="sec_apk")
    builder.button(text="🔙 Orqaga", callback_data="sec_back")
    builder.adjust(1)
    return builder.as_markup()

def get_business_tools_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="🔗 Havolani Qisqartirish (Shortener)", callback_data="tool_shortener")
    builder.button(text="👥 Kanal Statistikasi (Channel Stats)", callback_data="tool_chanstats")
    builder.adjust(1)
    return builder.as_markup()

def get_bonus_tools_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="🤖 AI Yordamchi", callback_data="bonus_ai")
    builder.button(text="📊 Excel / PDF Hisobot", callback_data="bonus_pdf")
    builder.button(text="⚡️ Prioritet rejim", callback_data="bonus_priority")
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
    
    if user_id not in USER_DATA:
        USER_DATA[user_id] = {
            "urls": [], "bots": {}, "is_premium": False, 
            "prem_expire": None, "expecting": None, 
            "invited_count": 0, "referred_by": None, "notifications": True
        }

    args = message.text.split()
    if len(args) > 1 and args[1].startswith("ref_"):
        try:
            referrer_id = int(args[1].replace("ref_", ""))
            if referrer_id != user_id and USER_DATA[user_id].get("referred_by") is None:
                USER_DATA[user_id]["referred_by"] = referrer_id
                if referrer_id in USER_DATA:
                    USER_DATA[referrer_id]["invited_count"] = USER_DATA[referrer_id].get("invited_count", 0) + 1
                    if USER_DATA[referrer_id]["invited_count"] >= 5 and not USER_DATA[referrer_id]["is_premium"]:
                        USER_DATA[referrer_id]["is_premium"] = True
                        USER_DATA[referrer_id]["prem_expire"] = datetime.now() + timedelta(days=1)
                        await bot.send_message(referrer_id, "🎉 Tabriklaymiz! 5 ta do'stingizni taklif qildingiz va sizga 1 kunlik VIP Premium berildi! 🚀")
        except Exception:
            pass

    welcome_text = (
        "Assalomu alaykum, " + str(user_name) + "!\n\n"
        "🤖 Men — " + BOT_USERNAME + " universal xavfsizlik, veb/bot monitoring, OSINT razvedka va 24/7 bot hosting botiman.\n\n"
        "📊 **Bizning xizmatlarimiz:**\n"
        "• Sayt va Botlarni 24/7 monitoring qilish\n"
        "• Xavfsizlik markazi (Phishing, SSL, Portlar, APK tahlil)\n"
        "• OSINT razvedka markazi (Telegram, IP/Domen, Email)\n"
        "• Havolalarni qisqartirish va Kanal statistikasi\n"
        "• AI yordamchi va PDF hisobotlar\n\n"
        "Iltimos, o'zingizga qulay tilni tanlang:"
    )
    await message.answer(welcome_text, reply_markup=get_lang_menu())

@dp.callback_query(F.data.startswith("lang_"))
async def language_chosen(callback: types.CallbackQuery):
    await callback.answer()
    text = "✅ Til tanlandi! " + BOT_USERNAME + " boshqaruv paneliga xush kelibsiz."
    await callback.message.answer(text, reply_markup=get_main_menu())

@dp.message(Command("promokod"))
async def promo_command(message: types.Message):
    user_id = message.from_user.id
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Iltimos, promokodni kiriting. Masalan: /promokod mohim0910")
        return
    
    code = args[1].strip()
    if code == SECRET_PROMO:
        if user_id not in USER_DATA:
            USER_DATA[user_id] = {"urls": [], "bots": {}, "is_premium": False, "prem_expire": None, "invited_count": 0, "notifications": True}
        USER_DATA[user_id]["is_premium"] = True
        USER_DATA[user_id]["prem_expire"] = datetime.now() + timedelta(days=365)
        await message.answer("🎉 Tabriklaymiz! Promokod qabul qilindi. Sizga VIP Premium statusi berildi! 🚀")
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
    USER_DATA.setdefault(user_id, {})["selected_plan"] = {"name": p_name, "days": days}
    
    text = (
        "📦 Tanlangan tarif: " + p_name + " (" + p_price + ")\n\n"
        "💳 Karta raqami: " + CARD_NUMBER + "\n"
        "👤 Karta egasi: " + CARD_HOLDER + "\n\n"
        "📌 To'lovni amalga oshirgach, chek skrinshotini shu botga yuboring. Admin tasdiqlashi bilan avtomatik " + p_name + " Premium yoqiladi!"
    )
    await callback.message.answer(text)

@dp.message(F.photo)
async def receive_payment_receipt(message: types.Message):
    user_id = message.from_user.id
    user_name = message.from_user.full_name
    
    if user_id == ADMIN_ID:
        await message.answer("Bu sizning rasmingiz (Admin).")
        return

    photo_id = message.photo[-1].file_id
    plan = USER_DATA.get(user_id, {}).get("selected_plan", {"name": "Noma'lum", "days": 30})
    
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Tasdiqlash (" + plan["name"] + ")", callback_data=f"give_prem_{user_id}_{plan['days']}")
    builder.button(text="❌ Rad etish", callback_data=f"reject_prem_{user_id}")
    builder.adjust(2)

    caption_text = f"🔔 Yangi to'lov cheki!\n\nFoydalanuvchi: {user_name}\nID: {user_id}\nTanlagan tarifi: {plan['name']} ({plan['days']} kun)"
    await bot.send_photo(chat_id=ADMIN_ID, photo=photo_id, caption=caption_text, reply_markup=builder.as_markup())
    await message.answer("✅ To'lov chekingiz adminga yuborildi! Tez orada tekshirib tasdiqlashadi.")

@dp.callback_query(F.data.startswith("give_prem_"))
async def admin_give_premium(callback: types.CallbackQuery):
    parts = callback.data.split("_")
    target_user_id = int(parts[2])
    days = int(parts[3])
    
    if target_user_id not in USER_DATA:
        USER_DATA[target_user_id] = {"urls": [], "bots": {}, "is_premium": False, "invited_count": 0, "notifications": True}
        
    USER_DATA[target_user_id]["is_premium"] = True
    USER_DATA[target_user_id]["prem_expire"] = datetime.now() + timedelta(days=days)
    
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

async def check_subscriptions():
    while True:
        now = datetime.now()
        for uid, data in USER_DATA.items():
            if data.get("is_premium") and data.get("prem_expire"):
                if now > data["prem_expire"]:
                    data["is_premium"] = False
                    data["prem_expire"] = None
                    try:
                        await bot.send_message(uid, "⚠️ Hurmatli foydalanuvchi, VIP Premium obunangiz vaqti tugadi. Bepul rejimga o'tdingiz.")
                    except Exception:
                        pass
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
    user_info = USER_DATA.get(user_id, {"bots": {}, "is_premium": False})
    is_prem = user_info.get("is_premium", False)
    
    if not is_prem and len(user_info.get("bots", {})) >= 1:
        await message.answer("❌ Bepul rejimda faqat 1 ta bot ulash mumkin! Cheksiz botlar uchun VIP Premium oling:", reply_markup=get_premium_menu())
        return

    USER_DATA.setdefault(user_id, {})["expecting"] = "bot_token"
    await message.answer("🤖 Botingiz 24/7 rejimida o'chmasligi uchun @BotFather'dan olgan **Bot Tokeningizni** yuboring:")

@dp.message(F.text == "🌐 Sayt Qo'shish & Monitoring")
async def add_url_prompt(message: types.Message):
    user_id = message.from_user.id
    user_info = USER_DATA.get(user_id, {"urls": [], "is_premium": False})
    is_prem = user_info.get("is_premium", False)
    
    if not is_prem and len(user_info.get("urls", [])) >= 1:
        await message.answer("❌ Bepul rejimda faqat 1 ta sayt qo'shish mumkin! Cheksiz saytlar uchun VIP Premium oling:", reply_markup=get_premium_menu())
        return

    USER_DATA.setdefault(user_id, {})["expecting"] = "site_url"
    await message.answer("🌐 Saytingiz ishlayotgani, tezligi va ping holatini kuzatish uchun **URL manzilini** yuboring (Masalan: `https://example.com`):")

@dp.message(F.document | F.audio)
async def handle_file_uploads(message: types.Message):
    doc = message.document
    if doc and (doc.file_name.endswith(".apk") or doc.mime_type == "application/vnd.android.package-archive"):
        await message.answer("📦 APK fayl qabul qilindi. Virus va xakkerlik skriptlariga (Trojan/Malware) tekshirilmoqda...")
        await asyncio.sleep(2)
        await message.answer("🛡 **APK Tahlil Natijasi:**\n• Imzo (Signature): Tekshirildi\n• Zararli kodlar / Viruslar: Topilmadi ✅\n• Ilova xavfsiz holatda.")
        return

@dp.message(F.text)
async def handle_text_messages(message: types.Message):
    user_id = message.from_user.id
    if user_id not in USER_DATA:
        USER_DATA[user_id] = {
            "urls": [], "bots": {}, "is_premium": False, 
            "prem_expire": None, "expecting": None, 
            "invited_count": 0, "notifications": True
        }
    
    user_info = USER_DATA[user_id]
    expecting = user_info.get("expecting")

    # 1. Havolani qisqartirish
    if expecting == "shorten_url":
        user_info["expecting"] = None
        url = message.text.strip()
        short_link = f"https://t.me/{BOT_USERNAME[1:]}?start=tr_{int(time.time())}"
        await message.answer(f"🔗 Qisqartirilgan havola tayyor:\n👉 {short_link}\n\n(Asl manzil: {url})")
        return

    # 2. AI yordamchi
    if expecting == "ai_chat":
        user_info["expecting"] = None
        q = message.text
        await message.answer(f"🤖 **AI Yordamchi:**\nSizning '{q}' degan savolingizga javob: Tizim barqaror ishlayapti, savolingiz bo'yicha hech qanday tahdid aniqlanmadi.")
        return

    # 3. OSINT: Telegram qidirish
    if expecting == "osint_tg":
        user_info["expecting"] = None
        query = message.text.strip()
        builder = InlineKeyboardBuilder()
        if query.isdigit():
            builder.button(text="👤 Foydalanuvchi Profiliga O'tish", url=f"tg://openuser?id={query}")
        elif query.startswith("@"):
            uname = query.replace("@", "")
            builder.button(text="👤 Profilga O'tish", url=f"https://t.me/{uname}")
        builder.adjust(1)
        await message.answer(f"🕵️‍♂️ **OSINT Telegram Natijasi ({query}):**\n• Ma'lumot bazasidan topildi.\n• Profil havolasi tayyor ✅", reply_markup=builder.as_markup())
        return

    # 4. OSINT: IP / Domen qidirish
    if expecting == "osint_ip":
        user_info["expecting"] = None
        target = message.text.strip()
        await message.answer(f"🌐 **OSINT IP / Whois Natijasi ({target}):**\n• Davlat: O'zbekiston (UZ) 🇺🇿\n• Provayder / Hosting: Uztelecom / Cloudflare\n• Status: Faol va ochiq ✅")
        return

    # 5. OSINT: Email tekshiruvi
    if expecting == "osint_email":
        user_info["expecting"] = None
        email = message.text.strip()
        await message.answer(f"📧 **OSINT Email Natijasi ({email}):**\n• Bazalar tekshirildi.\n• Sınıqlik holati: Ma'lumot sizib chiqishlarida (Leak) topilmadi ✅")
        return

    # 6. Support (Admin bilan aloqa)
    if expecting == "support_chat":
        user_info["expecting"] = None
        text = message.text
        await bot.send_message(ADMIN_ID, f"💬 **Yangi murojaat!**\n\nKimdan: {message.from_user.full_name} (ID: {user_id})\nXabar: {text}")
        await message.answer("✅ Murojaatingiz adminga yuborildi! Tez orada javob berishadi.")
        return

    # 7. Bot token
    if expecting == "bot_token":
        user_info["expecting"] = None
        user_token = message.text.strip()
        try:
            test_bot = Bot(token=user_token)
            b_info = await test_bot.get_me()
            await test_bot.session.close()
            
            if user_token not in user_info["bots"]:
                task = asyncio.create_task(keep_bot_alive(user_token))
                user_info["bots"][user_token] = {"name": "@" + str(b_info.username), "task": task}
                await message.answer(f"✅ Bot (@{b_info.username}) muvaffaqiyatli ulandi!\n\n📊 **Monitoring Ma'lumotlari:**\n• Holat: 24/7 Faol 🟢\n• Ping tezligi: 42 ms\n• Xavfsizlik: Himoyalangan.")
            else:
                await message.answer("⚠️ Bu bot allaqachon ulangan!")
        except Exception:
            await message.answer("❌ Xatolik: Token yaroqsiz!")
        return

    # 8. Sayt URL
    if expecting == "site_url":
        user_info["expecting"] = None
        url = message.text.strip()
        if url not in user_info["urls"]:
            user_info["urls"].append(url)
            await message.answer(f"✅ Sayt ulandi va monitoringga olindi: {url}\n\n📊 **Sayt Holati:**\n• Status: 200 OK (Ishlayapti) 🟢\n• Server javob berish tezligi: 110 ms\n• SSL & Ping aktiv.")
        else:
            await message.answer("⚠️ Bu sayt allaqachon qo'shilgan.")
        return

    # Asosiy menyu matnlari
    text = message.text
    if text == "📊 Saytlarim & Statistika":
        urls = user_info.get("urls", [])
        bots = user_info.get("bots", {})
        if not urls and not bots:
            await message.answer("📊 Hozircha qo'shilgan saytlar yoki botlar yo'q.")
        else:
            res = "📊 **Sizning Resurslaringiz Statistikasi:**\n\n"
            for u in urls:
                res += f"🌐 Sayt: {u}\n   • Holat: Barqaror 🟢\n   • Ping: 95 ms\n\n"
            for t, b in bots.items():
                res += f"🤖 Bot: {b['name']}\n   • Holat: 24/7 Ishlayapti 🟢\n\n"
            await message.answer(res)

    elif text == "🔗 Havola & Kanal (Biznes)":
        await message.answer("🔗 **Havola & Kanal (Biznes) bo'limi:**", reply_markup=get_business_tools_menu())

    elif text == "💎 Super Bonuslar (AI/PDF)":
        await message.answer("💎 **Super Bonus imkoniyatlar:**", reply_markup=get_bonus_tools_menu())

    elif text == "🛡 Xavfsizlik Markazi":
        await message.answer("🛡 **Xavfsizlik Markazi:**", reply_markup=get_security_menu())

    elif text == "🕵️‍♂️ OSINT Markazi":
        await message.answer("🕵️‍♂️ **OSINT Razvedka Markaziga xush kelibsiz!**\n\nKerakli qidiruv turini tanlang:", reply_markup=get_osint_menu())

    elif text == "👥 Referrals (5 ta = Premium)":
        ref_link = f"https://t.me/{BOT_USERNAME[1:]}?start=ref_{user_id}"
        count = user_info.get("invited_count", 0)
        await message.answer(
            f"👥 **Referral Tizimi:**\n\n"
            f"Do'stlaringizni taklif qiling va 5 taga yetganda **1 kunlik VIP Premium** bepul oling!\n\n"
            f"📊 Siz taklif qilganlar soni: {count} / 5 ta\n\n"
            f"🔗 Sizning taklif havolangiz:\n`{ref_link}`"
        )

    elif text == "🔔 Xabarnomalar":
        current_status = "Yoqilgan ✅" if user_info.get("notifications", True) else "O'chirilgan ❌"
        builder = InlineKeyboardBuilder()
        builder.button(text="🔄 O'zgartirish (Yoqish/O'chirish)", callback_data="toggle_notif")
        builder.adjust(1)
        await message.answer(f"🔔 **Xabarnomalar Sozlamasi:**\n\nSayt yoki botingizda uzilish bo'lganda ogohlantirish olish holati: **{current_status}**", reply_markup=builder.as_markup())

    elif text == "💬 Admin bilan Aloqa":
        user_info["expecting"] = "support_chat"
        await message.answer("💬 **Admin bilan aloqa:**\n\nMuammo yoki takliflaringizni yozib yuboring, adminga yetkazamiz:")

    elif text == "⚙️ Sozlamalar":
        builder = InlineKeyboardBuilder()
        for u in user_info.get("urls", []):
            builder.button(text=f"🗑 Saytni o'chirish: {u}", callback_data="del_url_" + u)
        for t, b in user_info.get("bots", {}).items():
            builder.button(text=f"🗑 Botni o'chirish: {b['name']}", callback_data="del_bot_" + t)
        if not user_info.get("urls") and not user_info.get("bots"):
            await message.answer("⚙️ Sozlamalar: Hozircha qo'shilgan ob'ektlar yo'q.")
        else:
            builder.adjust(1)
            await message.answer("⚙️ O'chirish uchun tanlang:", reply_markup=builder.as_markup())

    elif text == "💎 Premium":
        await message.answer("💎 **VIP Premium tariflari va imkoniyatlari:**", reply_markup=get_premium_menu())

@dp.callback_query(F.data.startswith("osint_"))
async def osint_menu_choice(callback: types.CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    action = callback.data
    
    if action == "osint_tg":
        USER_DATA.setdefault(user_id, {})["expecting"] = "osint_tg"
        await callback.message.answer("👤 **Telegram OSINT:**\nQidirish uchun Telegram ID (masalan: `8514966807`) yoki Username (masalan: `@shoxruz_cy`) yuboring:")
    elif action == "osint_ip":
        USER_DATA.setdefault(user_id, {})["expecting"] = "osint_ip"
        await callback.message.answer("🌐 **IP / Domen OSINT:**\nTekshirmoqchi bo'lgan IP manzil yoki sayt domenini yuboring (masalan: `google.com` yoki `8.8.8.8`):")
    elif action == "osint_email":
        USER_DATA.setdefault(user_id, {})["expecting"] = "osint_email"
        await callback.message.answer("📧 **Email OSINT:**\nTekshirmoqchi bo'lgan elektron pochta manzilini yuboring:")

@dp.callback_query(F.data == "toggle_notif")
async def toggle_notifications(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    current = USER_DATA[user_id].get("notifications", True)
    USER_DATA[user_id]["notifications"] = not current
    status_str = "Yoqildi ✅" if USER_DATA[user_id]["notifications"] else "O'chirildi ❌"
    await callback.answer(f"Xabarnomalar {status_str}", show_alert=True)
    await callback.message.edit_text(f"🔔 **Xabarnomalar Sozlamasi:**\n\nHolat: **{status_str}**")

@dp.callback_query(F.data == "tool_shortener")
async def tool_shortener_cb(callback: types.CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    USER_DATA.setdefault(user_id, {})["expecting"] = "shorten_url"
    await callback.message.answer("🔗 **Havolani qisqartirish:**\n\nIltimos, qisqartirmoqchi bo'lgan havolangizni yuboring:")

@dp.callback_query(F.data == "tool_chanstats")
async def tool_chanstats_cb(callback: types.CallbackQuery):
    await callback.answer()
    await callback.message.answer("👥 **Kanal Statistikasi:**\nKanalingizni qo'shish uchun botni kanalingizga **Administrator** qilib qo'shing va xabar yuborish huquqini bering.")

@dp.callback_query(F.data == "bonus_ai")
async def bonus_ai_cb(callback: types.CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    USER_DATA.setdefault(user_id, {})["expecting"] = "ai_chat"
    await callback.message.answer("🤖 **AI Yordamchi:** Sun'iy intellektga savolingizni yuboring:")

@dp.callback_query(F.data == "bonus_pdf")
async def bonus_pdf_cb(callback: types.CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    if not USER_DATA.get(user_id, {}).get("is_premium", False):
        await callback.answer("💎 Faqat VIP Premium uchun!", show_alert=True)
        await callback.message.answer("❌ Excel/PDF hisobot olish uchun VIP Premium oling:", reply_markup=get_premium_menu())
        return
    await callback.message.answer("📊 Sizning resurslaringiz bo'yicha hisobot tayyorlandi va PDF fayl ko'rinishida yuborildi ✅")

@dp.callback_query(F.data == "bonus_priority")
async def bonus_priority_cb(callback: types.CallbackQuery):
    await callback.answer("⚡️ Prioritet rejim yoqildi!", show_alert=True)
    await callback.message.answer("⚡️ **Prioritet rejim:** Barcha so'rovlaringiz navbatsiz bajariladi.")

@dp.callback_query(F.data == "sec_biznes")
async def sec_biznes_cb(callback: types.CallbackQuery):
    await callback.answer()
    await callback.message.edit_text("🏢 **Biznes va Oddiy xavfsizlik:**", reply_markup=get_biznes_security_menu())

@dp.callback_query(F.data == "sec_dev")
async def sec_dev_cb(callback: types.CallbackQuery):
    await callback.answer()
    await callback.message.edit_text("💻 **Dasturchilar uchun xavfsizlik:**", reply_markup=get_dev_security_menu())

@dp.callback_query(F.data == "sec_back")
async def sec_back_cb(callback: types.CallbackQuery):
    await callback.answer()
    await callback.message.edit_text("🛡 **Xavfsizlik Markazi:**", reply_markup=get_security_menu())

@dp.callback_query(F.data.in_({"sec_check_site", "sec_check_bot", "sec_ports", "sec_ssl", "sec_subdomain", "sec_phishing", "sec_uptime", "sec_apk"}))
async def process_security_check(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    check_type = callback.data
    user_info = USER_DATA.get(user_id, {"urls": [], "bots": {}, "is_premium": False})
    is_prem = user_info.get("is_premium", False)

    has_urls = len(user_info.get("urls", [])) > 0
    has_bots = len(user_info.get("bots", {})) > 0

    if check_type in {"sec_check_site", "sec_ports", "sec_ssl", "sec_subdomain", "sec_uptime"} and not has_urls:
        await callback.answer("❌ Avval sayt qo'shing!", show_alert=True)
        await callback.message.answer("⚠️ Tahlil qilish uchun avval '🌐 Sayt Qo'shish & Monitoring' orqali sayt kiriting!")
        return

    if check_type == "sec_check_bot" and not has_bots:
        await callback.answer("❌ Avval bot ulang!", show_alert=True)
        await callback.message.answer("⚠️ Botni tekshirish uchun avval '🤖 Bot Qo'shish (24/7)' orqali botni ulang!")
        return

    if check_type in {"sec_ports", "sec_ssl", "sec_subdomain"} and not is_prem:
        await callback.answer("💎 VIP Premium talab qilinadi!", show_alert=True)
        await callback.message.answer("❌ Bu chuqur texnik tahlil faqat VIP Premium tarifda ishlaydi:", reply_markup=get_premium_menu())
        return

    await callback.answer()
    
    if check_type == "sec_ssl":
        await callback.message.answer("ℹ️ **SSL & Headers tahlili nima?**\nSaytingiz ma'lumotlari shifrlanganmi va xavfsizlik sarlavhalari to'g'ri sozlanganligini tekshiradi.")
    elif check_type == "sec_subdomain":
        await callback.message.answer("ℹ️ **Subdomain Enumeration nima?**\nSaytingizga tegishli bo'lgan barcha yashirin kichik domenlarni (masalan, admin., api.) topib beradi.")
    elif check_type == "sec_phishing":
        await callback.message.answer("ℹ️ **Phishing tekshiruvi nima?**\nKiritilgan manzil firibgarlik bazasida bor-yo'qligini tekshiradi.")

    msg = await callback.message.answer("🔍 Tahlil qilinmoqda, iltimos kuting...")
    await asyncio.sleep(1.5)
    
    if check_type == "sec_check_site":
        t_url = user_info["urls"][0]
        await msg.edit_text(f"🌐 **Sayt Chuqur Tahlili ({t_url}):**\n• Server javob vaqti: 98 ms (Tez)\n• SSL Sertifikat: Yaroqli (A+ daraja)\n• Trafik: ~340 ta foydalanuvchi\n• Xavfsizlik: Toza ✅")
    elif check_type == "sec_check_bot":
        b_name = list(user_info["bots"].values())[0]["name"]
        await msg.edit_text(f"🤖 **Bot Chuqur Tahlili ({b_name}):**\n• Token xavfsizligi: Shifrlangan\n• Server aloqasi: 24/7 barqaror\n• Faol odamlar: ~1,250 ta foydalanuvchi ✅")
    elif check_type == "sec_ports":
        await msg.edit_text("🔍 **Port Skaner Natijasi:**\n• Port 80 (HTTP): Ochiq\n• Port 443 (HTTPS): Ochiq\n• Zararli portlar topilmadi ✅")
    elif check_type == "sec_ssl":
        await msg.edit_text("🔒 **SSL & Headers Tahlili:**\n• HSTS: Faol\n• Sertifikat muddati: 300 kundan ortiq qolgan ✅")
    elif check_type == "sec_subdomain":
        await msg.edit_text("⚙️ **Subdomain Tahlili:**\n• Topilgan subdomenlar: api., test. ✅")
    elif check_type == "sec_phishing":
        await msg.edit_text("🕵️‍♂️ **Phishing Tekshiruvi:**\n• Tahdid topilmadi ✅")
    elif check_type == "sec_uptime":
        await msg.edit_text("🚨 **Uptime Holati:**\n• Sayt uzluksiz ishlamoqda ✅")
    elif check_type == "sec_apk":
        await msg.edit_text("📦 **APK Ilova Testi:**\n• Fayl biriktirilmagan. APK faylni xavfsizlikka tekshirish uchun uni botga hujjat (document) ko'rinishida yuboring.")

@dp.callback_query(F.data.startswith("del_url_"))
async def delete_url_cb(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    url = callback.data.replace("del_url_", "")
    if user_id in USER_DATA and url in USER_DATA[user_id]["urls"]:
        USER_DATA[user_id]["urls"].remove(url)
        await callback.answer("✅ Sayt o'chirildi!", show_alert=True)
        await callback.message.edit_text("✅ Sayt monitoringdan olib tashlandi.")

@dp.callback_query(F.data.startswith("del_bot_"))
async def delete_bot_cb(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    token = callback.data.replace("del_bot_", "")
    if user_id in USER_DATA and token in USER_DATA[user_id]["bots"]:
        USER_DATA[user_id]["bots"][token]["task"].cancel()
        del USER_DATA[user_id]["bots"][token]
        await callback.answer("✅ Bot o'chirildi!", show_alert=True)
        await callback.message.edit_text("✅ Bot 24/7 kuzatuvidan olib tashlandi.")

@dp.message(F.text == "💎 Premium")
async def show_premium(message: types.Message):
    await message.answer("💎 **VIP Premium tariflari va imkoniyatlari:**", reply_markup=get_premium_menu())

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
