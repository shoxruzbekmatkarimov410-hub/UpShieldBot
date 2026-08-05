# -*- coding: utf-8 -*-
import asyncio
import logging
import os
import psycopg2
import socket
import ssl as ssl_lib
import re
import qrcode
from datetime import datetime, timedelta

import aiohttp
from aiohttp import web
import phonenumbers
from phonenumbers import geocoder as ph_geocoder, carrier as ph_carrier
from fpdf import FPDF
from dotenv import load_dotenv
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from cryptography.fernet import Fernet
import hashlib

from aiogram import Bot, Dispatcher, types, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode, ChatType, ChatMemberStatus
from aiogram.filters import CommandStart, Command, ChatMemberUpdatedFilter, IS_NOT_MEMBER, IS_MEMBER
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder

# ================= CONFIG =================
load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
BOT_USERNAME = os.getenv("BOT_USERNAME", "@UpShieldBot")
VT_API_KEY = os.getenv("VT_API_KEY", "")
GSB_API_KEY = os.getenv("GSB_API_KEY", "")
HIBP_API_KEY = os.getenv("HIBP_API_KEY", "")  # ixtiyoriy, pullik xizmat
OCR_API_KEY = os.getenv("OCR_API_KEY", "")  # ixtiyoriy, bepul (ocr.space)
SIGHTENGINE_API_USER = os.getenv("SIGHTENGINE_API_USER", "")
SIGHTENGINE_API_SECRET = os.getenv("SIGHTENGINE_API_SECRET", "")
ENCRYPTION_KEY = os.getenv("ENCRYPTION_KEY", "")

# Monetizatsiya (ixtiyoriy) — sozlanmasa, tegishli takliflar shunchaki ko'rsatilmaydi
AFFILIATE_VPN_LINK = os.getenv("AFFILIATE_VPN_LINK", "")
AFFILIATE_PASSWORD_MANAGER_LINK = os.getenv("AFFILIATE_PASSWORD_MANAGER_LINK", "")
CONSULTING_CONTACT = os.getenv("CONSULTING_CONTACT") or "@shoxruz_cy"

if not TOKEN:
    raise ValueError("BOT_TOKEN topilmadi! .env faylini tekshiring.")

if not ENCRYPTION_KEY:
    raise ValueError(
        "ENCRYPTION_KEY topilmadi! Foydalanuvchilarning bot tokenlarini shifrlash uchun kerak.\n"
        "Terminalda shu buyruqni bajarib kalit hosil qiling:\n"
        "python3 -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\"\n"
        "Chiqqan qatorni ENCRYPTION_KEY sifatida Environment'ga qo'shing."
    )

_fernet = Fernet(ENCRYPTION_KEY.encode())

def encrypt_token(plain_token: str) -> str:
    return _fernet.encrypt(plain_token.encode()).decode()

def decrypt_token(encrypted_token: str) -> str:
    return _fernet.decrypt(encrypted_token.encode()).decode()

# parse_mode="Markdown" endi to'g'ridan-to'g'ri bot obyektiga o'rnatildi
# (avvalgi kodda bu yo'q edi, shuning uchun **qalin matn** xom holda chiqardi)
bot = Bot(token=TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN))
dp = Dispatcher()

def md_escape(text: str) -> str:
    """
    Telegram'ning eski Markdown rejimida _ * ` [ belgilari maxsus ma'noga ega.
    Foydalanuvchi nomi, username kabi o'zgaruvchan matnlarni xabarga qo'shishdan oldin
    shu funksiya orqali "himoyalab" o'tkazish kerak, aks holda Telegram butun xabarni
    yubormay, "can't parse entities" xatosini beradi.
    """
    if not text:
        return text
    for ch in ("_", "*", "`", "["):
        text = text.replace(ch, "\\" + ch)
    return text

logging.basicConfig(level=logging.INFO)

# ================= DATABASE (PostgreSQL) =================
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise ValueError("DATABASE_URL topilmadi! Render'da PostgreSQL yaratib, uni Environment'ga qo'shing.")

def get_conn():
    # Render PostgreSQL uchun sslmode=require kerak
    return psycopg2.connect(DATABASE_URL, sslmode="require")

def init_db():
    conn = get_conn()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id BIGINT PRIMARY KEY,
            full_name TEXT,
            is_integer_prem INTEGER DEFAULT 0,
            prem_expire TEXT,
            referrals INTEGER DEFAULT 0,
            referred_by BIGINT,
            notifications INTEGER DEFAULT 1,
            selected_plan TEXT,
            actions_left INTEGER DEFAULT 5,
            language TEXT DEFAULT 'uz',
            checks_count INTEGER DEFAULT 0,
            actions_reset_at TEXT,
            limit_hits INTEGER DEFAULT 0,
            reset_interval_hours INTEGER DEFAULT 5,
            referrals_at_last_contest INTEGER DEFAULT 0
        )
    """)
    cursor.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS actions_reset_at TEXT")
    cursor.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS limit_hits INTEGER DEFAULT 0")
    cursor.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS reset_interval_hours INTEGER DEFAULT 5")
    cursor.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS referrals_at_last_contest INTEGER DEFAULT 0")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sites (
            id SERIAL PRIMARY KEY,
            user_id BIGINT,
            url TEXT,
            status INTEGER DEFAULT 0,
            last_state INTEGER DEFAULT 1,
            last_response_ms INTEGER
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_bots (
            id SERIAL PRIMARY KEY,
            user_id BIGINT,
            bot_token TEXT,
            bot_name TEXT,
            keepalive_url TEXT,
            status INTEGER DEFAULT 0,
            last_state INTEGER DEFAULT 1,
            last_response_ms INTEGER
        )
    """)

    # Eski (allaqachon yaratilgan) bazalar uchun ustunlarni xavfsiz qo'shish
    cursor.execute("ALTER TABLE user_bots ADD COLUMN IF NOT EXISTS keepalive_url TEXT")
    cursor.execute("ALTER TABLE sites ADD COLUMN IF NOT EXISTS last_response_ms INTEGER")
    cursor.execute("ALTER TABLE user_bots ADD COLUMN IF NOT EXISTS last_response_ms INTEGER")
    cursor.execute("ALTER TABLE sites ADD COLUMN IF NOT EXISTS last_checked_at TEXT")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            id SERIAL PRIMARY KEY,
            user_id BIGINT,
            plan TEXT,
            transaction_id TEXT UNIQUE,
            status TEXT DEFAULT 'pending',
            created_at TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS promo_codes (
            code TEXT PRIMARY KEY,
            reward_type TEXT NOT NULL,   -- 'lifetime' yoki 'days'
            reward_days INTEGER,          -- reward_type='days' bo'lsa ishlatiladi
            max_uses INTEGER,             -- NULL = cheksiz marta ishlatilishi mumkin
            used_count INTEGER DEFAULT 0
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS promo_redemptions (
            user_id BIGINT,
            code TEXT,
            redeemed_at TEXT,
            PRIMARY KEY (user_id, code)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS groups (
            chat_id BIGINT PRIMARY KEY,
            title TEXT,
            member_count INTEGER DEFAULT 0,
            added_by BIGINT,
            added_at TEXT,
            links_scanned INTEGER DEFAULT 0,
            threats_blocked INTEGER DEFAULT 0,
            joins_since_report INTEGER DEFAULT 0,
            leaves_since_report INTEGER DEFAULT 0,
            require_start BOOLEAN DEFAULT FALSE
        )
    """)
    cursor.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS joins_since_report INTEGER DEFAULT 0")
    cursor.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS leaves_since_report INTEGER DEFAULT 0")
    cursor.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS require_start BOOLEAN DEFAULT FALSE")

    # Boshlang'ich promokodni bir marotaba qo'shib qo'yamiz (agar hali yo'q bo'lsa)
    cursor.execute("""
        INSERT INTO promo_codes (code, reward_type, reward_days, max_uses, used_count)
        VALUES ('shm0923cy', 'lifetime', NULL, NULL, 0)
        ON CONFLICT (code) DO NOTHING
    """)

    conn.commit()
    cursor.close()
    conn.close()

init_db()

# ---------- Users ----------
def db_add_user(user_id, full_name, referred_by=None):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT user_id FROM users WHERE user_id = %s", (user_id,))
    row = cursor.fetchone()
    if not row:
        cursor.execute("""
            INSERT INTO users (user_id, full_name, referred_by, actions_left, actions_reset_at)
            VALUES (%s, %s, %s, 5, %s)
        """, (user_id, full_name, referred_by, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit()
    cursor.close()
    conn.close()

def db_get_user(user_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE user_id = %s", (user_id,))
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    return row

def db_update_user_field(user_id, field, value):
    allowed_fields = {
        "full_name", "is_integer_prem", "prem_expire", "referrals", "referred_by",
        "notifications", "selected_plan", "actions_left", "language", "checks_count",
        "limit_hits", "reset_interval_hours"
    }
    if field not in allowed_fields:
        raise ValueError(f"Ruxsat etilmagan maydon: {field}")
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute(f"UPDATE users SET {field} = %s WHERE user_id = %s", (value, user_id))
    conn.commit()
    cursor.close()
    conn.close()

def db_increment_checks(user_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET checks_count = checks_count + 1 WHERE user_id = %s", (user_id,))
    conn.commit()
    cursor.close()
    conn.close()

def db_top_referrals(limit=10):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT full_name, referrals FROM users WHERE referrals > 0 ORDER BY referrals DESC LIMIT %s", (limit,))
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows

def db_grant_premium_days(user_id, days):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT prem_expire, is_integer_prem FROM users WHERE user_id = %s", (user_id,))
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
    cursor.execute("UPDATE users SET is_integer_prem = 1, prem_expire = %s WHERE user_id = %s",
                   (new_expire.strftime("%Y-%m-%d %H:%M:%S"), user_id))
    conn.commit()
    cursor.close()
    conn.close()

def is_user_premium(user_id) -> bool:
    """Foydalanuvchi hozir faol Premium'ga egami (kunlik/haftalik/oylik yoki lifetime)."""
    row = db_get_user(user_id)
    if not row:
        return False
    is_prem, prem_expire = row[2], row[3]
    if is_prem != 1:
        return False
    if not prem_expire:
        return True  # Lifetime
    try:
        exp_date = datetime.strptime(prem_expire, "%Y-%m-%d %H:%M:%S")
        return datetime.now() <= exp_date
    except ValueError:
        return False

FREE_ACTIONS_PER_RESET = 5
INITIAL_RESET_HOURS = 5
HARDENED_RESET_HOURS = 24
LIMIT_HITS_BEFORE_HARDENING = 3

def db_use_action(user_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT is_integer_prem, prem_expire, actions_left, actions_reset_at, limit_hits, reset_interval_hours "
        "FROM users WHERE user_id = %s", (user_id,)
    )
    row = cursor.fetchone()
    if not row:
        cursor.close()
        conn.close()
        return False

    is_prem, prem_expire, actions_left, actions_reset_at, limit_hits, reset_interval_hours = row
    limit_hits = limit_hits or 0
    reset_interval_hours = reset_interval_hours or INITIAL_RESET_HOURS

    if is_prem == 1 and prem_expire:
        try:
            exp_date = datetime.strptime(prem_expire, "%Y-%m-%d %H:%M:%S")
            if datetime.now() > exp_date:
                cursor.execute("UPDATE users SET is_integer_prem = 0, prem_expire = NULL WHERE user_id = %s", (user_id,))
                conn.commit()
                is_prem = 0
            else:
                cursor.close()
                conn.close()
                return True
        except ValueError:
            pass
    elif is_prem == 1 and not prem_expire:
        cursor.close()
        conn.close()
        return True

    # Reset: agar joriy reset intervali (5 yoki 24 soat) o'tgan bo'lsa, urinishlarni to'ldiramiz
    now = datetime.now()
    if actions_reset_at:
        try:
            reset_dt = datetime.strptime(actions_reset_at, "%Y-%m-%d %H:%M:%S")
            if (now - reset_dt).total_seconds() >= reset_interval_hours * 3600:
                actions_left = FREE_ACTIONS_PER_RESET
                cursor.execute(
                    "UPDATE users SET actions_left = %s, actions_reset_at = %s WHERE user_id = %s",
                    (FREE_ACTIONS_PER_RESET, now.strftime("%Y-%m-%d %H:%M:%S"), user_id)
                )
                conn.commit()
        except ValueError:
            pass
    else:
        cursor.execute("UPDATE users SET actions_reset_at = %s WHERE user_id = %s", (now.strftime("%Y-%m-%d %H:%M:%S"), user_id))
        conn.commit()

    if actions_left > 0:
        new_actions_left = actions_left - 1
        cursor.execute("UPDATE users SET actions_left = %s WHERE user_id = %s", (new_actions_left, user_id))

        # Foydalanuvchi hozirgina o'z havzasini tugatdi — bu "limitga tushish" hodisasi
        if new_actions_left == 0:
            new_limit_hits = limit_hits + 1
            if new_limit_hits >= LIMIT_HITS_BEFORE_HARDENING and reset_interval_hours != HARDENED_RESET_HOURS:
                cursor.execute(
                    "UPDATE users SET limit_hits = %s, reset_interval_hours = %s WHERE user_id = %s",
                    (new_limit_hits, HARDENED_RESET_HOURS, user_id)
                )
            else:
                cursor.execute("UPDATE users SET limit_hits = %s WHERE user_id = %s", (new_limit_hits, user_id))

        conn.commit()
        cursor.close()
        conn.close()
        return True

    cursor.close()
    conn.close()
    return False

# ---------- Sites ----------
def db_add_site(user_id, url):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("INSERT INTO sites (user_id, url, status) VALUES (%s, %s, 0) RETURNING id", (user_id, url))
    site_id = cursor.fetchone()[0]
    conn.commit()
    cursor.close()
    conn.close()
    return site_id

def db_get_user_sites(user_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT id, url, status FROM sites WHERE user_id = %s", (user_id,))
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows

def db_set_site_status(site_id, status):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE sites SET status = %s WHERE id = %s", (status, site_id))
    conn.commit()
    cursor.close()
    conn.close()

def db_get_all_active_sites():
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT id, user_id, url, last_state, last_checked_at FROM sites WHERE status = 1")
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows

def db_update_site_state(site_id, state, response_ms=None):
    conn = get_conn()
    cursor = conn.cursor()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if response_ms is not None:
        cursor.execute(
            "UPDATE sites SET last_state = %s, last_response_ms = %s, last_checked_at = %s WHERE id = %s",
            (state, response_ms, now_str, site_id)
        )
    else:
        cursor.execute("UPDATE sites SET last_state = %s, last_checked_at = %s WHERE id = %s", (state, now_str, site_id))
    conn.commit()
    cursor.close()
    conn.close()

def db_get_sites_with_response(user_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT url, status, last_state, last_response_ms FROM sites WHERE user_id = %s AND status = 1", (user_id,))
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows

def db_remove_site_by_id(site_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM sites WHERE id = %s", (site_id,))
    conn.commit()
    cursor.close()
    conn.close()

def db_get_site_owner(site_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT user_id FROM sites WHERE id = %s", (site_id,))
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    return row[0] if row else None

# ---------- Bots ----------
def db_add_bot(user_id, token, name, keepalive_url=None):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO user_bots (user_id, bot_token, bot_name, keepalive_url, status) VALUES (%s, %s, %s, %s, 0) RETURNING id",
        (user_id, token, name, keepalive_url)
    )
    b_id = cursor.fetchone()[0]
    conn.commit()
    cursor.close()
    conn.close()
    return b_id

def db_get_user_bots(user_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT id, bot_token, bot_name, status FROM user_bots WHERE user_id = %s", (user_id,))
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows

def db_set_bot_status(bot_id, status):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE user_bots SET status = %s WHERE id = %s", (status, bot_id))
    conn.commit()
    cursor.close()
    conn.close()

def db_get_all_active_bots():
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT id, user_id, bot_token, bot_name, keepalive_url, last_state FROM user_bots WHERE status = 1")
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows

def db_update_bot_state(bot_id, state, response_ms=None):
    conn = get_conn()
    cursor = conn.cursor()
    if response_ms is not None:
        cursor.execute("UPDATE user_bots SET last_state = %s, last_response_ms = %s WHERE id = %s", (state, response_ms, bot_id))
    else:
        cursor.execute("UPDATE user_bots SET last_state = %s WHERE id = %s", (state, bot_id))
    conn.commit()
    cursor.close()
    conn.close()

def db_get_bots_with_response(user_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT bot_name, status, last_state, last_response_ms FROM user_bots WHERE user_id = %s AND status = 1", (user_id,))
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows

def db_remove_bot_by_id(bot_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM user_bots WHERE id = %s", (bot_id,))
    conn.commit()
    cursor.close()
    conn.close()

def db_get_bot_owner(bot_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT user_id FROM user_bots WHERE id = %s", (bot_id,))
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    return row[0] if row else None

# ---------- Payments (anti-fraud) ----------
def db_transaction_exists(transaction_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM payments WHERE transaction_id = %s", (transaction_id,))
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    return row is not None

def db_add_payment(user_id, plan, transaction_id):
    conn = get_conn()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO payments (user_id, plan, transaction_id, status, created_at) VALUES (%s, %s, %s, 'pending', %s) RETURNING id",
            (user_id, plan, transaction_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        )
        pid = cursor.fetchone()[0]
        conn.commit()
    except psycopg2.IntegrityError:
        conn.rollback()
        pid = None
    cursor.close()
    conn.close()
    return pid

def db_set_payment_status(payment_id, status):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE payments SET status = %s WHERE id = %s", (status, payment_id))
    conn.commit()
    cursor.close()
    conn.close()

def db_get_payment(payment_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT id, user_id, plan, transaction_id, status FROM payments WHERE id = %s", (payment_id,))
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    return row

# ---------- Promokodlar ----------
def db_get_promo(code):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT code, reward_type, reward_days, max_uses, used_count FROM promo_codes WHERE code = %s", (code,))
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    return row

def db_already_redeemed(user_id, code):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM promo_redemptions WHERE user_id = %s AND code = %s", (user_id, code))
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    return row is not None

def db_redeem_promo(user_id, code):
    """
    Promokodni ishlatishga urinadi. Qaytaradi: (muvaffaqiyat: bool, xabar: str)
    """
    promo = db_get_promo(code)
    if not promo:
        return False, "❌ Bunday promokod topilmadi."

    _code, reward_type, reward_days, max_uses, used_count = promo

    if db_already_redeemed(user_id, code):
        return False, "❌ Siz bu promokodni allaqachon ishlatgansiz."

    if max_uses is not None and used_count >= max_uses:
        return False, "❌ Bu promokodning ishlatilish limiti tugagan."

    conn = get_conn()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO promo_redemptions (user_id, code, redeemed_at) VALUES (%s, %s, %s)",
            (user_id, code, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        )
        cursor.execute("UPDATE promo_codes SET used_count = used_count + 1 WHERE code = %s", (code,))
        conn.commit()
    except psycopg2.IntegrityError:
        conn.rollback()
        cursor.close()
        conn.close()
        return False, "❌ Siz bu promokodni allaqachon ishlatgansiz."
    cursor.close()
    conn.close()

    if reward_type == "lifetime":
        db_update_user_field(user_id, "is_integer_prem", 1)
        db_update_user_field(user_id, "prem_expire", None)
        return True, "🎉 Tabriklaymiz! Sizga **Cheksiz (Lifetime) VIP Premium** faollashtirildi!"
    else:
        db_grant_premium_days(user_id, reward_days or 0)
        return True, f"🎉 Tabriklaymiz! Sizga **{reward_days} kunlik VIP Premium** faollashtirildi!"

# ---------- Guruhlar ----------
def db_upsert_group(chat_id, title, member_count, added_by=None):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO groups (chat_id, title, member_count, added_by, added_at)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (chat_id) DO UPDATE SET title = %s, member_count = %s
    """, (chat_id, title, member_count, added_by, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), title, member_count))
    conn.commit()
    cursor.close()
    conn.close()

def db_get_group(chat_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT chat_id, title, member_count, links_scanned, threats_blocked, require_start FROM groups WHERE chat_id = %s", (chat_id,))
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    return row

def db_set_group_require_start(chat_id, value: bool):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE groups SET require_start = %s WHERE chat_id = %s", (value, chat_id))
    conn.commit()
    cursor.close()
    conn.close()

def db_update_group_member_count(chat_id, count):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE groups SET member_count = %s WHERE chat_id = %s", (count, chat_id))
    conn.commit()
    cursor.close()
    conn.close()

def db_increment_group_scan(chat_id, threat_found=False):
    conn = get_conn()
    cursor = conn.cursor()
    if threat_found:
        cursor.execute("UPDATE groups SET links_scanned = links_scanned + 1, threats_blocked = threats_blocked + 1 WHERE chat_id = %s", (chat_id,))
    else:
        cursor.execute("UPDATE groups SET links_scanned = links_scanned + 1 WHERE chat_id = %s", (chat_id,))
    conn.commit()
    cursor.close()
    conn.close()

def db_increment_group_join(chat_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE groups SET joins_since_report = joins_since_report + 1 WHERE chat_id = %s", (chat_id,))
    conn.commit()
    cursor.close()
    conn.close()

def db_increment_group_leave(chat_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE groups SET leaves_since_report = leaves_since_report + 1 WHERE chat_id = %s", (chat_id,))
    conn.commit()
    cursor.close()
    conn.close()

def db_get_all_groups():
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT chat_id, title, member_count, links_scanned, threats_blocked, joins_since_report, leaves_since_report FROM groups")
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows

def db_reset_group_report_counters(chat_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("UPDATE groups SET joins_since_report = 0, leaves_since_report = 0 WHERE chat_id = %s", (chat_id,))
    conn.commit()
    cursor.close()
    conn.close()

def db_remove_group(chat_id):
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM groups WHERE chat_id = %s", (chat_id,))
    conn.commit()
    cursor.close()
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
    kb.button(text="➕ Guruhga Qo'shish")
    kb.button(text="📱 QR-kod Yaratish")
    kb.button(text="🎯 Xavfsizlik Testi")
    kb.button(text="💬 Admin bilan Aloqa")
    kb.button(text="⚙️ Sozlamalar")
    kb.button(text="💎 Premium")
    kb.adjust(2, 2, 2, 2, 2, 2)
    return kb.as_markup(resize_keyboard=True)

def get_security_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="🌐 Sayt Monitoringi", callback_data="sec_check_site")
    builder.button(text="🤖 Bot 24/7 Holati", callback_data="sec_check_bot")
    builder.button(text="🔍 Link/Phishing Tekshirish", callback_data="sec_phishing")
    builder.button(text="📦 APK Virus Tahlili", callback_data="sec_apk")
    builder.button(text="🔐 Parol Tekshirish", callback_data="sec_password")
    if HIBP_API_KEY:
        builder.button(text="📛 Email Breach Tekshirish", callback_data="sec_breach")
    builder.button(text="📸 QR-kod Skaneri", callback_data="sec_qr")
    if OCR_API_KEY:
        builder.button(text="🖼 Skrinshot Tahlili (OCR)", callback_data="sec_ocr")
    builder.button(text="🏢 Biznes Xavfsizlik", callback_data="sec_biznes")
    builder.button(text="💻 Dasturchilar uchun", callback_data="sec_dev")
    builder.adjust(2)
    return builder.as_markup()

def get_biznes_security_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="🔒 SSL Sertifikat Tahlili", callback_data="sec_ssl")
    builder.button(text="🌿 Subdomen Skaneri", callback_data="sec_subdomain")
    builder.button(text="🔙 Ortga", callback_data="sec_back")
    builder.adjust(1)
    return builder.as_markup()

def get_dev_security_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="⚙️ Ochiq Portlar Tahlili", callback_data="sec_ports")
    builder.button(text="📋 HTTP Header Tahlili", callback_data="sec_headers")
    builder.button(text="🔙 Ortga", callback_data="sec_back")
    builder.adjust(1)
    return builder.as_markup()

def get_osint_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="👤 Telegram OSINT", callback_data="osint_tg")
    builder.button(text="🌐 IP / Domen OSINT", callback_data="osint_ip")
    builder.button(text="📧 Email OSINT", callback_data="osint_email")
    builder.button(text="☎️ Telefon OSINT", callback_data="osint_phone")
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

def get_settings_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="🌍 Til (O'zbek/Rus/Ingliz)", callback_data="settings_lang")
    builder.button(text="🔔 Bildirishnomalar yoqish/o'chirish", callback_data="settings_notif")
    builder.button(text="🗑 Saytni o'chirish", callback_data="settings_delete_site")
    builder.button(text="🗑 Botni o'chirish", callback_data="settings_delete_bot")
    builder.adjust(1)
    return builder.as_markup()

def get_language_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="🇺🇿 O'zbek", callback_data="lang_uz")
    builder.button(text="🇷🇺 Русский", callback_data="lang_ru")
    builder.button(text="🇬🇧 English", callback_data="lang_en")
    builder.adjust(1)
    return builder.as_markup()

def get_pdf_button(report_id):
    builder = InlineKeyboardBuilder()
    builder.button(text="📄 PDF hisobot yuklab olish", callback_data=f"pdf_{report_id}")
    builder.adjust(1)
    return builder.as_markup()

# ================= SECURITY ENGINE (real tekshiruvlar) =================

async def expand_short_url(url: str) -> str:
    """Qisqartirilgan havolani (bit.ly, tinyurl va h.k.) asl manziliga ochadi."""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=10), allow_redirects=True) as resp:
                return str(resp.url)
    except Exception:
        return url


async def check_url_safety(url: str) -> str:
    """VirusTotal + Google Safe Browsing orqali havolani tekshiradi. Natijani matn qilib qaytaradi."""
    if not url.startswith(("http://", "https://")):
        url = "http://" + url

    original_url = url
    expanded_url = await expand_short_url(url)
    was_shortened = expanded_url != original_url
    url = expanded_url

    results = []
    if was_shortened:
        results.append(f"🔗 Qisqartirilgan havola aniqlandi, asl manzil: {expanded_url}\n")

    # ---- Google Safe Browsing ----
    if GSB_API_KEY:
        try:
            gsb_url = f"https://safebrowsing.googleapis.com/v4/threatMatches:find?key={GSB_API_KEY}"
            payload = {
                "client": {"clientId": "upshieldbot", "clientVersion": "1.0"},
                "threatInfo": {
                    "threatTypes": ["MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE", "POTENTIALLY_HARMFUL_APPLICATION"],
                    "platformTypes": ["ANY_PLATFORM"],
                    "threatEntryTypes": ["URL"],
                    "threatEntries": [{"url": url}]
                }
            }
            async with aiohttp.ClientSession() as session:
                async with session.post(gsb_url, json=payload, timeout=10) as resp:
                    data = await resp.json()
                    if data.get("matches"):
                        results.append("🔴 Google Safe Browsing: XAVFLI deb topildi!")
                    else:
                        results.append("🟢 Google Safe Browsing: xavf topilmadi")
        except Exception as e:
            results.append(f"⚪ Google Safe Browsing: tekshirib bo'lmadi ({type(e).__name__})")
    else:
        results.append("⚪ Google Safe Browsing: API kalit sozlanmagan")

    # ---- VirusTotal ----
    if VT_API_KEY:
        try:
            import base64
            url_id = base64.urlsafe_b64encode(url.encode()).decode().strip("=")
            headers = {"x-apikey": VT_API_KEY}
            async with aiohttp.ClientSession() as session:
                # avval mavjud tahlilni so'raymiz
                async with session.get(f"https://www.virustotal.com/api/v3/urls/{url_id}", headers=headers, timeout=15) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        stats = data["data"]["attributes"]["last_analysis_stats"]
                        malicious = stats.get("malicious", 0)
                        suspicious = stats.get("suspicious", 0)
                        if malicious > 0 or suspicious > 0:
                            results.append(f"🔴 VirusTotal: {malicious} ta antivirus xavfli, {suspicious} ta shubhali deb topdi")
                        else:
                            results.append(f"🟢 VirusTotal: {stats.get('harmless', 0)} ta antivirus xavfsiz deb topdi")
                    elif resp.status == 404:
                        # bazada yo'q, yangi tahlilga yuboramiz
                        async with session.post("https://www.virustotal.com/api/v3/urls", headers=headers,
                                                 data={"url": url}, timeout=15) as post_resp:
                            if post_resp.status == 200:
                                results.append("🟡 VirusTotal: bu havola birinchi marta tekshirilmoqda, bir necha daqiqadan so'ng qayta tekshiring")
                            else:
                                results.append("⚪ VirusTotal: tahlilga yuborib bo'lmadi")
                    else:
                        results.append(f"⚪ VirusTotal: xatolik (status {resp.status})")
        except Exception as e:
            results.append(f"⚪ VirusTotal: tekshirib bo'lmadi ({type(e).__name__})")
    else:
        results.append("⚪ VirusTotal: API kalit sozlanmagan")

    return "\n".join(results)


async def check_apk_file_virustotal(file_bytes: bytes, file_name: str) -> str:
    """APK faylni VirusTotal'ga yuklab, natijasini qaytaradi."""
    if not VT_API_KEY:
        return "⚪ VirusTotal API kaliti sozlanmagan. .env fayliga VT_API_KEY qo'shing."

    headers = {"x-apikey": VT_API_KEY}
    try:
        async with aiohttp.ClientSession() as session:
            form = aiohttp.FormData()
            form.add_field("file", file_bytes, filename=file_name, content_type="application/vnd.android.package-archive")
            async with session.post("https://www.virustotal.com/api/v3/files", headers=headers, data=form, timeout=60) as resp:
                if resp.status != 200:
                    return f"❌ VirusTotal faylni qabul qilmadi (status {resp.status}). Fayl formati yoki hajmi bilan bog'liq muammo bo'lishi mumkin."
                data = await resp.json()
                analysis_id = data["data"]["id"]

            # natijani kutamiz (bir necha marta so'raymiz)
            for _ in range(6):
                await asyncio.sleep(15)
                async with session.get(f"https://www.virustotal.com/api/v3/analyses/{analysis_id}", headers=headers, timeout=15) as resp2:
                    result = await resp2.json()
                    status = result["data"]["attributes"]["status"]
                    if status == "completed":
                        stats = result["data"]["attributes"]["stats"]
                        malicious = stats.get("malicious", 0)
                        suspicious = stats.get("suspicious", 0)
                        harmless = stats.get("harmless", 0)
                        undetected = stats.get("undetected", 0)
                        total = malicious + suspicious + harmless + undetected
                        if malicious > 0 or suspicious > 0:
                            return (
                                f"🔴 **XAVFLI!**\n"
                                f"• {malicious}/{total} antivirus zararli dastur deb topdi\n"
                                f"• {suspicious}/{total} ta shubhali deb topdi\n\n"
                                f"⚠️ Bu ilovani o'rnatmang!"
                            )
                        else:
                            return (
                                f"🟢 **Xavfsiz**\n"
                                f"• {total} ta antivirus dvijogi tekshirdi\n"
                                f"• Hech biri zararli yoki shubhali deb topmadi"
                            )
            return "🟡 Tahlil hali tugamadi (fayl birinchi marta tekshirilmoqda, katta fayllar ko'proq vaqt oladi). 2-3 daqiqadan so'ng qayta yuboring."
    except Exception as e:
        return f"❌ Xatolik: {type(e).__name__}"


async def check_password_pwned(password: str) -> str:
    """
    HIBP 'Pwned Passwords' API (k-anonymity usuli) - BEPUL, key kerak emas.
    Parolning o'zi hech qachon internetga yuborilmaydi, faqat uning SHA1 hashining
    birinchi 5 belgisi yuboriladi - bu xavfsiz va maxfiy usul.
    """
    try:
        sha1_hash = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
        prefix, suffix = sha1_hash[:5], sha1_hash[5:]
        async with aiohttp.ClientSession() as session:
            async with session.get(f"https://api.pwnedpasswords.com/range/{prefix}", timeout=10) as resp:
                if resp.status != 200:
                    return "⚪ Sizib chiqqan parollar bazasi hozir javob bermayapti."
                text = await resp.text()
                for line in text.splitlines():
                    line_suffix, count = line.split(":")
                    if line_suffix == suffix:
                        count = int(count)
                        return f"🔴 **Diqqat!** Bu parol internetda **{count:,} marta** sizib chiqqan bazalarda uchragan — uni ishlatmang!"
                return "🟢 Bu parol ma'lum sizib chiqqan bazalarda topilmadi."
    except Exception as e:
        return f"⚪ Bazadan tekshirib bo'lmadi: {type(e).__name__}"


def check_password_strength(password: str) -> str:
    """Parolni tashqi xizmatga yubormasdan, faqat lokal tahlil qiladi."""
    score = 0
    tips = []

    length = len(password)
    if length >= 12:
        score += 2
    elif length >= 8:
        score += 1
    else:
        tips.append("Parol juda qisqa — kamida 12 ta belgidan foydalaning")

    if re.search(r"[a-z]", password):
        score += 1
    else:
        tips.append("Kichik harflar qo'shing")

    if re.search(r"[A-Z]", password):
        score += 1
    else:
        tips.append("Katta harflar qo'shing")

    if re.search(r"[0-9]", password):
        score += 1
    else:
        tips.append("Raqamlar qo'shing")

    if re.search(r"[^a-zA-Z0-9]", password):
        score += 1
    else:
        tips.append("Maxsus belgilar qo'shing (!@#$% kabi)")

    common_passwords = ["12345678", "qwerty123", "password", "admin123", "uzbekistan", "12345678910"]
    if password.lower() in common_passwords:
        score = 0
        tips = ["Bu eng ko'p ishlatiladigan (va tez taxmin qilinadigan) parollardan biri!"]

    if score >= 6:
        level = "🟢 Kuchli"
    elif score >= 4:
        level = "🟡 O'rtacha"
    else:
        level = "🔴 Zaif"

    text = f"🔐 **Parol tahlili:** {level} ({score}/6)\n"
    if tips:
        text += "\n💡 Tavsiyalar:\n" + "\n".join(f"• {t}" for t in tips)
    else:
        text += "\n✅ Parolingiz yaxshi ko'rsatkichlarga ega!"
    text += "\n\n🗑 Xavfsizlik uchun bu xabar va parolingiz saqlanmaydi."
    return text


async def check_email_breach(email: str) -> str:
    """HaveIBeenPwned orqali email tekshiradi. Diqqat: HIBP endi pullik API talab qiladi (~$3.5/oy)."""
    if not HIBP_API_KEY:
        # Foydalanuvchiga texnik/dasturchi tafsilotlari ko'rsatilmaydi, faqat tushunarli xabar
        return "🛠 Bu funksiya hozircha texnik ishlar sababli vaqtincha mavjud emas. Tez orada qaytadan ishga tushadi. Kechirim so'raymiz!"
    try:
        headers = {"hibp-api-key": HIBP_API_KEY, "user-agent": "UpShieldBot"}
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"https://haveibeenpwned.com/api/v3/breachedaccount/{email}",
                headers=headers, timeout=15
            ) as resp:
                if resp.status == 404:
                    return "🟢 Yaxshi xabar! Bu email hech qanday ma'lum breach (sizib chiqish) bazasida topilmadi."
                elif resp.status == 200:
                    data = await resp.json()
                    names = ", ".join(b["Name"] for b in data[:10])
                    return f"🔴 **Diqqat!** Bu email {len(data)} ta breach'da topildi:\n{names}\n\nShu saytlardagi parolingizni albatta almashtiring!"
                else:
                    return f"⚪ Tekshirib bo'lmadi (status {resp.status})"
    except Exception as e:
        return f"❌ Xatolik: {type(e).__name__}"


async def ip_geolocation(ip: str) -> str:
    """ip-api.com orqali IP manzil bo'yicha geolokatsiya (bepul, key kerak emas)."""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(f"http://ip-api.com/json/{ip}?fields=status,message,country,regionName,city,isp,org,as,query", timeout=10) as resp:
                data = await resp.json()
                if data.get("status") != "success":
                    error_msg = data.get("message", "noma'lum xato")
                    return f"❌ IP manzil bo'yicha ma'lumot topilmadi: {error_msg}"
                return (
                    f"🌍 **IP Geolokatsiya ({data.get('query')}):**\n\n"
                    f"• Davlat: {data.get('country', 'N/A')}\n"
                    f"• Viloyat/shahar: {data.get('regionName', 'N/A')}, {data.get('city', 'N/A')}\n"
                    f"• Provayder (ISP): {data.get('isp', 'N/A')}\n"
                    f"• Tashkilot: {data.get('org', 'N/A')}\n"
                    f"• AS raqami: {data.get('as', 'N/A')}"
                )
    except Exception as e:
        return f"❌ Geolokatsiya xatosi: {type(e).__name__}"


async def domain_whois(domain: str) -> str:
    """RDAP protokoli orqali domen WHOIS ma'lumoti (bepul, key kerak emas)."""
    domain = domain.replace("https://", "").replace("http://", "").split("/")[0]
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(f"https://rdap.org/domain/{domain}", timeout=25, allow_redirects=True) as resp:
                if resp.status != 200:
                    return f"⚪ WHOIS ma'lumoti topilmadi (bu domen turi RDAP'ni qo'llab-quvvatlamasligi mumkin)."
                data = await resp.json()

                registrar = "N/A"
                for entity in data.get("entities", []):
                    if "registrar" in entity.get("roles", []):
                        vcard = entity.get("vcardArray", [])
                        if len(vcard) > 1:
                            for item in vcard[1]:
                                if item[0] == "fn":
                                    registrar = item[3]

                created, expires = "N/A", "N/A"
                for event in data.get("events", []):
                    if event.get("eventAction") == "registration":
                        created = event.get("eventDate", "N/A")[:10]
                    elif event.get("eventAction") == "expiration":
                        expires = event.get("eventDate", "N/A")[:10]

                nameservers = [ns.get("ldhName", "") for ns in data.get("nameservers", [])]
                ns_text = ", ".join(nameservers[:4]) if nameservers else "N/A"

                return (
                    f"📋 **WHOIS ({domain}):**\n\n"
                    f"• Registrator: {registrar}\n"
                    f"• Ro'yxatdan o'tgan sana: {created}\n"
                    f"• Muddati tugash sanasi: {expires}\n"
                    f"• Nameserverlar: {ns_text}"
                )
    except Exception as e:
        return f"⚪ Bu domen (`{domain}`) uchun WHOIS ma'lumotini olib bo'lmadi (registrator ma'lumotni RDAP orqali bermasligi mumkin, bu ba'zi domen turlarida uchraydi)."


async def scan_subdomains(domain: str) -> str:
    """crt.sh orqali domenning ma'lum subdomenlarini topadi (API key kerak emas)."""
    domain = domain.replace("https://", "").replace("http://", "").split("/")[0]
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(f"https://crt.sh/?q=%25.{domain}&output=json", timeout=20) as resp:
                if resp.status != 200:
                    return f"❌ crt.sh xizmatidan javob kelmadi (status {resp.status})"
                data = await resp.json()
                subdomains = set()
                for entry in data:
                    for name in entry.get("name_value", "").split("\n"):
                        name = name.strip().lower()
                        if name.endswith(domain) and "*" not in name:
                            subdomains.add(name)
                if not subdomains:
                    return f"🟡 `{domain}` uchun hech qanday subdomen topilmadi."
                sorted_subs = sorted(subdomains)[:40]
                text = f"🌿 **{domain}** uchun topilgan subdomenlar ({len(subdomains)} ta, birinchi 40 tasi):\n\n"
                text += "\n".join(f"• {s}" for s in sorted_subs)
                return text
    except Exception as e:
        return f"❌ Xatolik: {type(e).__name__}"


def ssl_certificate_info(domain: str) -> str:
    domain = domain.replace("https://", "").replace("http://", "").split("/")[0]
    try:
        context = ssl_lib.create_default_context()
        with socket.create_connection((domain, 443), timeout=10) as sock:
            with context.wrap_socket(sock, server_hostname=domain) as ssock:
                cert = ssock.getpeercert()
        issuer = dict(x[0] for x in cert.get("issuer", []))
        subject = dict(x[0] for x in cert.get("subject", []))
        not_after = cert.get("notAfter")
        expire_date = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z")
        days_left = (expire_date - datetime.now()).days

        status = "🟢 Amal qilmoqda"
        if days_left < 0:
            status = "🔴 MUDDATI TUGAGAN!"
        elif days_left < 15:
            status = f"🟡 Tez orada tugaydi ({days_left} kun qoldi)"

        return (
            f"🔒 **SSL Sertifikat ({domain}):**\n\n"
            f"• Kimga berilgan: {subject.get('commonName', 'N/A')}\n"
            f"• Kim bergan: {issuer.get('organizationName', issuer.get('commonName', 'N/A'))}\n"
            f"• Amal qilish muddati: {not_after}\n"
            f"• Holati: {status}"
        )
    except Exception as e:
        return f"❌ SSL ma'lumotini olib bo'lmadi: {type(e).__name__} — sayt HTTPS'ni qo'llab-quvvatlamasligi mumkin."


def port_scan(domain: str) -> str:
    """Faqat eng ko'p ishlatiladigan portlarni tekshiradi. FAQAT o'z saytingizga ruxsat bilan ishlating."""
    domain = domain.replace("https://", "").replace("http://", "").split("/")[0]
    common_ports = {21: "FTP", 22: "SSH", 25: "SMTP", 80: "HTTP", 110: "POP3",
                     143: "IMAP", 443: "HTTPS", 3306: "MySQL", 3389: "RDP", 6379: "Redis"}
    open_ports = []
    try:
        ip = socket.gethostbyname(domain)
    except Exception:
        return f"❌ Domen manzili topilmadi: {domain}"

    for port, name in common_ports.items():
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(2)
                result = s.connect_ex((ip, port))
                if result == 0:
                    open_ports.append(f"• {port} ({name}) — OCHIQ")
        except Exception:
            continue

    text = f"⚙️ **Portlar tahlili ({domain} — {ip}):**\n\n"
    if open_ports:
        text += "\n".join(open_ports)
        risky = [p for p in open_ports if any(r in p for r in ["FTP", "RDP", "Redis", "MySQL"])]
        if risky:
            text += "\n\n⚠️ Diqqat: bazaviy/masofaviy boshqaruv portlari tashqi dunyoga ochiq — bu xavfli bo'lishi mumkin, firewall bilan yoping."
    else:
        text += "Umumiy tekshirilgan portlarning hech biri ochiq emas ✅"
    return text


async def http_header_analysis(domain: str) -> str:
    if not domain.startswith(("http://", "https://")):
        domain = "https://" + domain
    security_headers = {
        "Strict-Transport-Security": "HSTS (HTTPSga majburlash)",
        "Content-Security-Policy": "CSP (kontent xavfsizligi)",
        "X-Frame-Options": "Clickjacking himoyasi",
        "X-Content-Type-Options": "MIME sniffing himoyasi",
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(domain, timeout=10, allow_redirects=True) as resp:
                headers = resp.headers
                text = f"📋 **HTTP Header Tahlili ({domain}):**\n\n"
                for h, desc in security_headers.items():
                    if h in headers:
                        text += f"🟢 {desc}: bor\n"
                    else:
                        text += f"🔴 {desc}: yo'q\n"
                return text
    except Exception as e:
        return f"❌ Xatolik: {type(e).__name__}"


def phone_osint(number: str) -> str:
    """Faqat ochiq/ommaviy ma'lumot: operator va hudud. Shaxsiy ma'lumot qidirilmaydi."""
    try:
        parsed = phonenumbers.parse(number, "UZ")
        if not phonenumbers.is_valid_number(parsed):
            return "❌ Raqam noto'g'ri formatda. Masalan: +998901234567"
        region = ph_geocoder.description_for_number(parsed, "uz") or "Noma'lum"
        op = ph_carrier.name_for_number(parsed, "uz") or "Noma'lum"
        formatted = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.INTERNATIONAL)
        return (
            f"☎️ **Telefon OSINT ({formatted}):**\n\n"
            f"• Hudud: {region}\n"
            f"• Operator: {op}\n\n"
            f"ℹ️ Faqat ommaviy raqam formati ma'lumoti ko'rsatildi, shaxsiy ma'lumotlar aniqlanmaydi."
        )
    except Exception:
        return "❌ Raqamni tahlil qilib bo'lmadi. Xalqaro formatda kiriting: +998901234567"


async def check_image_nsfw(image_bytes: bytes):
    """
    Sightengine API orqali rasmda 18+ (yalang'och/erotik) kontent bor-yo'qligini tekshiradi.
    Qaytaradi: (is_flagged: bool, score: float, xabar: str)
    """
    if not (SIGHTENGINE_API_USER and SIGHTENGINE_API_SECRET):
        return False, 0.0, "⚪ Sightengine kaliti sozlanmagan."
    try:
        form = aiohttp.FormData()
        form.add_field("media", image_bytes, filename="image.jpg", content_type="image/jpeg")
        form.add_field("models", "nudity-2.0")
        form.add_field("api_user", SIGHTENGINE_API_USER)
        form.add_field("api_secret", SIGHTENGINE_API_SECRET)
        async with aiohttp.ClientSession() as session:
            async with session.post("https://api.sightengine.com/1.0/check.json", data=form, timeout=20) as resp:
                data = await resp.json()
                if data.get("status") != "success":
                    return False, 0.0, f"❌ Sightengine xatosi: {data.get('error', {}).get('message', 'nomaʼlum')}"
                nudity = data.get("nudity", {})
                # 'none' - odob doirasida ehtimoli; demak xavf = 1 - none
                none_score = nudity.get("none", 1.0)
                risk_score = round((1 - none_score) * 100, 1)
                is_flagged = risk_score >= 60  # 60%+ ehtimol bo'lsa, shubhali deb belgilaymiz
                return is_flagged, risk_score, f"Xavf darajasi: {risk_score}%"
    except Exception as e:
        return False, 0.0, f"❌ Xatolik: {type(e).__name__}"


async def extract_text_from_image(image_bytes: bytes) -> str:
    """OCR.space bepul API orqali rasmdan matn o'qiydi (shubhali skrinshotlarni tahlil qilish uchun)."""
    if not OCR_API_KEY:
        return "⚪ OCR xizmati sozlanmagan (.env fayliga OCR_API_KEY qo'shing — ocr.space'dan bepul olinadi)."
    try:
        form = aiohttp.FormData()
        form.add_field("apikey", OCR_API_KEY)
        form.add_field("language", "eng")
        form.add_field("OCREngine", "2")
        form.add_field("file", image_bytes, filename="image.jpg", content_type="image/jpeg")
        async with aiohttp.ClientSession() as session:
            async with session.post("https://api.ocr.space/parse/image", data=form, timeout=30) as resp:
                data = await resp.json()
                if data.get("IsErroredOnProcessing"):
                    return f"❌ OCR xatosi: {data.get('ErrorMessage', ['Nomaʼlum xato'])[0]}"
                parsed = data.get("ParsedResults", [])
                if not parsed:
                    return "⚪ Rasmda matn topilmadi."
                text = parsed[0].get("ParsedText", "").strip()
                return text if text else "⚪ Rasmda matn topilmadi."
    except Exception as e:
        return f"❌ OCR xatosi: {type(e).__name__}"


def analyze_text_for_phishing(text: str) -> str:
    """OCR orqali o'qilgan matnda firibgarlik belgilarini qidiradi."""
    suspicious_keywords = [
        "hisobingiz bloklandi", "hisobingiz to'xtatildi", "parolingizni yangilang",
        "shoshiling", "tez orada tugaydi", "kartangiz bloklandi", "sms kodni yuboring",
        "click", "payme", "bank", "otp", "tasdiqlash kodi", "sovg'a", "yutdingiz",
        "urgent", "verify your account", "suspended", "click here", "winner"
    ]
    found = [kw for kw in suspicious_keywords if kw.lower() in text.lower()]
    urls = URL_REGEX.findall(text)

    result = f"📄 **O'qilgan matn:**\n{text[:500]}\n\n"
    if found:
        result += f"🔴 **Diqqat!** Shubhali so'z/iboralar topildi: {', '.join(found[:5])}\n"
    else:
        result += "🟢 Shubhali kalit so'zlar topilmadi.\n"
    if urls:
        result += f"🔗 Rasmda havola topildi: {urls[0]} — buni alohida \"Link Tekshirish\" orqali tekshiring."
    return result


def generate_qr_code(text: str) -> str:
    """Matn/havoladan QR-kod rasm faylini yaratadi, fayl yo'lini qaytaradi."""
    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(text)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    path = f"/tmp/qr_{int(datetime.now().timestamp())}.png"
    img.save(path)
    return path


def decode_qr_from_bytes(image_bytes: bytes):
    try:
        import numpy as np
        import cv2
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            return None
        detector = cv2.QRCodeDetector()
        data, points, _ = detector.detectAndDecode(img)
        return data if data else None
    except Exception:
        return None


def generate_pdf_report(title: str, content: str) -> str:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.multi_cell(0, 10, title.encode("latin-1", "replace").decode("latin-1"))
    pdf.set_font("Helvetica", "", 11)
    pdf.ln(5)
    safe_content = content.encode("latin-1", "replace").decode("latin-1")
    pdf.multi_cell(0, 8, safe_content)
    pdf.set_font("Helvetica", "I", 9)
    pdf.ln(10)
    pdf.multi_cell(0, 6, f"UpShield Bot tomonidan yaratildi — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    path = f"/tmp/report_{int(datetime.now().timestamp())}.pdf"
    pdf.output(path)
    return path

# Vaqtinchalik PDF hisobotlar keshi (report_id -> (title, content))
OUT_OF_ATTEMPTS_TEXT = (
    "❌ Bepul urinishlaringiz tugadi!\n\n"
    "⏰ Bir necha soatdan so'ng avtomatik yangilanadi, YOKI\n"
    "💎 Premium oling — cheksiz va kutmasdan foydalaning, YOKI\n"
    "👥 5 ta do'stingizni botga taklif qiling — **1 kunlik VIP Premium** avtomatik sizniki bo'ladi! "
    "(\"👥 Referrals\" tugmasidan havolangizni oling)"
)

REPORT_CACHE = {}

# Bot 24/7 sozlash oqimida token+URL vaqtincha saqlanadi (user_id -> {"token":..., "name":...})
PENDING_BOT_SETUP = {}

# Token bekor qilingani haqida xabarni faqat bir marta yuborish uchun (bot_id to'plami)
TOKEN_INVALID_NOTIFIED = set()

# ================= XAVFSIZLIK TESTI (QUIZ) =================
QUIZ_QUESTIONS = [
    {
        "q": "Sizga bank nomidan SMS kelib, \"kartangiz bloklandi, kodni ayting\" deyilsa, nima qilasiz?",
        "options": ["Kodni aytaman", "Hech kimga kod aytmayman, bankka o'zim qo'ng'iroq qilaman", "Havolani bosaman"],
        "correct": 1,
    },
    {
        "q": "\"https://kaspi.kz\" va \"https://kaspii.kz\" — bu qanday holat?",
        "options": ["Ikkalasi bir xil, xavfsiz", "Ikkinchisi taqlid qiluvchi (phishing) sayt bo'lishi mumkin", "Farqi yo'q"],
        "correct": 1,
    },
    {
        "q": "Eng kuchli parol qaysi?",
        "options": ["12345678", "Tug'ilgan_sana1995", "K9$mQ2!vLp7&"],
        "correct": 2,
    },
    {
        "q": "Telegram'da noma'lum odam \"APK fayl yubordim, o'rnating\" desa?",
        "options": ["Darhol o'rnataman", "Avval UpShield orqali tekshiraman", "Do'stimga forward qilaman"],
        "correct": 1,
    },
    {
        "q": "Ikki bosqichli tasdiqlash (2FA) nima uchun kerak?",
        "options": ["Kerak emas, ortiqcha", "Parol o'g'irlansa ham, hisobni himoya qiladi", "Faqat kompaniyalar uchun"],
        "correct": 1,
    },
    {
        "q": "Bir xil parolni barcha saytlarda ishlatish xavfli, chunki?",
        "options": ["Xavfli emas", "Bitta sayt buzilsa, hammasi xavf ostida qoladi", "Faqat sekinlashtiradi"],
        "correct": 1,
    },
    {
        "q": "Ochiq (parolsiz) Wi-Fi orqali bank ilovasiga kirish xavfsizmi?",
        "options": ["Ha, xavfsiz", "Yo'q, ma'lumotlar ushlanib qolishi mumkin", "Faqat tungi vaqtda xavfli"],
        "correct": 1,
    },
    {
        "q": "\"Sizga sovg'a keldi, olish uchun havolani bosing\" — bu odatda?",
        "options": ["Haqiqiy sovg'a", "Firibgarlik (phishing)", "Reklama, zararsiz"],
        "correct": 1,
    },
]

QUIZ_SESSIONS = {}  # user_id -> {"index": int, "score": int}

def cache_report(title: str, content: str) -> int:
    report_id = int(datetime.now().timestamp() * 1000)
    REPORT_CACHE[report_id] = (title, content)
    return report_id

# 18+ aniqlangan foydalanuvchini "chiqarish" tugmasi uchun vaqtinchalik kesh
KICK_CACHE = {}

def cache_kick_target(chat_id: int, user_id: int) -> int:
    kick_id = int(datetime.now().timestamp() * 1000)
    KICK_CACHE[kick_id] = (chat_id, user_id)
    return kick_id

# ================= HANDLERS =================

# ---------- GURUH FUNKSIYALARI (eng birinchi tekshiriladi, shaxsiy oqimga aralashmasin) ----------

@dp.my_chat_member()
async def on_bot_added_or_removed(event: types.ChatMemberUpdated):
    if event.chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return

    new_status = event.new_chat_member.status
    if new_status in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR):
        try:
            count = await bot.get_chat_member_count(event.chat.id)
        except Exception:
            count = 0
        db_upsert_group(event.chat.id, event.chat.title or "Noma'lum guruh", count, event.from_user.id)
        try:
            await bot.send_message(
                event.chat.id,
                "🛡 **UpShield Bot** shu guruhga qo'shildi!\n\n"
                "✅ Endi men guruhdagi havolalar va APK fayllarni avtomatik xavfsizlik bo'yicha tekshiraman "
                "(agar admin meni to'liq huquq bilan qo'shgan bo'lsa).\n"
                "👥 A'zolar soni sokin kuzatiladi — har kuni yoki `/guruh_statistika` orqali so'ralganda hisobot beraman (katta guruhlarda spam bo'lmasligi uchun har bir kirish/chiqishda alohida yozmayman).\n\n"
                "🔐 `/talab_yoqish` — yangi a'zolar yozishdan oldin botni ishga tushirishi shart bo'ladi (obunachi oshirish uchun foydali)\n"
                "🔓 `/talab_ochirish` — bu talabni o'chiradi\n\n"
                "⚠️ To'liq ishlashi uchun @BotFather orqali \"/setprivacy\" → \"Disable\" va guruhda botni **admin** (\"Restrict members\" huquqi bilan) qilib qo'yishni unutmang!"
            )
        except Exception:
            pass
    elif new_status in (ChatMemberStatus.LEFT, ChatMemberStatus.KICKED):
        db_remove_group(event.chat.id)


@dp.chat_member(ChatMemberUpdatedFilter(member_status_changed=IS_NOT_MEMBER >> IS_MEMBER))
async def on_user_joined_group(event: types.ChatMemberUpdated):
    # Katta guruhlarda spam bo'lmasligi uchun HAR SAFAR xabar YOZILMAYDI,
    # faqat sokin hisoblanadi. Hisobot /guruh_statistika orqali yoki kunlik avtomatik yuboriladi.
    try:
        count = await bot.get_chat_member_count(event.chat.id)
    except Exception:
        count = None
    if count is not None:
        db_update_group_member_count(event.chat.id, count)
    db_increment_group_join(event.chat.id)

    # "Avval botni ishga tushiring" talabi yoqilgan bo'lsa — yangi a'zoni cheklaymiz
    group_row = db_get_group(event.chat.id)
    if group_row and group_row[5]:  # require_start = True
        new_user = event.new_chat_member.user
        try:
            await bot.restrict_chat_member(
                event.chat.id, new_user.id,
                permissions=types.ChatPermissions(can_send_messages=False)
            )
            bot_username = BOT_USERNAME.lstrip("@")
            builder = InlineKeyboardBuilder()
            builder.button(text="🚀 Botni ishga tushirish", url=f"https://t.me/{bot_username}?start=guruh_{event.chat.id}")
            builder.adjust(1)
            await bot.send_message(
                event.chat.id,
                f"👋 Salom, {md_escape(new_user.full_name)}! Guruhga xush kelibsiz!\n\n"
                f"🔐 Guruhda yozish uchun avval botni ishga tushiring:",
                reply_markup=builder.as_markup()
            )
        except Exception:
            logging.exception("Yangi a'zoni cheklashda xatolik (botda 'Restrict members' huquqi yo'q bo'lishi mumkin)")

    # 18+ profil rasmi tekshiruvi (agar Sightengine kaliti sozlangan bo'lsa)
    if SIGHTENGINE_API_USER and SIGHTENGINE_API_SECRET:
        try:
            new_user = event.new_chat_member.user
            photos = await bot.get_user_profile_photos(new_user.id, limit=1)
            if photos.total_count > 0:
                file_id = photos.photos[0][-1].file_id
                file = await bot.get_file(file_id)
                file_bytes_io = await bot.download_file(file.file_path)
                photo_bytes = file_bytes_io.read()
                is_flagged, score, _msg = await check_image_nsfw(photo_bytes)
                if is_flagged:
                    kick_id = cache_kick_target(event.chat.id, new_user.id)
                    builder = InlineKeyboardBuilder()
                    builder.button(text="🚫 Foydalanuvchini chiqarish", callback_data=f"kick_{kick_id}")
                    builder.button(text="✅ E'tiborsiz qoldirish", callback_data=f"ignore_kick_{kick_id}")
                    builder.adjust(1)
                    await bot.send_message(
                        event.chat.id,
                        f"⚠️ **Diqqat!** Yangi qo'shilgan foydalanuvchi ({md_escape(new_user.full_name)}) profil rasmi "
                        f"18+ kontent bo'lishi mumkin deb belgilandi (ehtimollik: {score}%).\n\n"
                        f"Admin tekshirib, kerak bo'lsa chiqarib yuborishi mumkin:",
                        reply_markup=builder.as_markup()
                    )
        except Exception:
            pass


@dp.chat_member(ChatMemberUpdatedFilter(member_status_changed=IS_MEMBER >> IS_NOT_MEMBER))
async def on_user_left_group(event: types.ChatMemberUpdated):
    try:
        count = await bot.get_chat_member_count(event.chat.id)
    except Exception:
        count = None
    if count is not None:
        db_update_group_member_count(event.chat.id, count)
    db_increment_group_leave(event.chat.id)


@dp.message(Command("guruh_statistika"))
async def group_stats_cmd(message: types.Message):
    if message.chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        await message.answer("Bu buyruq faqat guruhlarda ishlaydi.")
        return
    group = db_get_group(message.chat.id)
    if not group:
        await message.answer("Bu guruh hali ro'yxatdan o'tmagan.")
        return
    _chat_id, title, member_count, links_scanned, threats_blocked, require_start = group
    start_status = "✅ Yoqilgan" if require_start else "❌ O'chirilgan"
    await message.answer(
        f"📊 **{md_escape(title)} — Guruh Statistikasi**\n\n"
        f"👥 A'zolar soni: {member_count}\n"
        f"🔍 Tekshirilgan havolalar/fayllar: {links_scanned}\n"
        f"🛑 Bloklangan tahdidlar: {threats_blocked}\n"
        f"🔐 \"Avval botni ishga tushirish\" talabi: {start_status}"
    )


async def _is_group_admin(chat_id: int, user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id, user_id)
        return member.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception:
        return False


@dp.message(Command("talab_yoqish"))
async def enable_require_start_cmd(message: types.Message):
    if message.chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        await message.answer("Bu buyruq faqat guruhlarda ishlaydi.")
        return
    if not await _is_group_admin(message.chat.id, message.from_user.id):
        await message.answer("❌ Faqat guruh admin'lari bu buyruqni ishlata oladi.")
        return
    db_set_group_require_start(message.chat.id, True)
    bot_username = BOT_USERNAME.lstrip("@")
    await message.answer(
        "✅ Yoqildi! Endi guruhga yangi qo'shilgan a'zolar, yozishdan oldin botni "
        f"ishga tushirishlari kerak bo'ladi ([{md_escape(bot_username)}](https://t.me/{bot_username}))."
    )


@dp.message(Command("talab_ochirish"))
async def disable_require_start_cmd(message: types.Message):
    if message.chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        await message.answer("Bu buyruq faqat guruhlarda ishlaydi.")
        return
    if not await _is_group_admin(message.chat.id, message.from_user.id):
        await message.answer("❌ Faqat guruh admin'lari bu buyruqni ishlata oladi.")
        return
    db_set_group_require_start(message.chat.id, False)
    await message.answer("✅ O'chirildi. Yangi a'zolar endi cheklovsiz yoza oladi.")


URL_REGEX = re.compile(r"https?://[^\s]+")


async def _check_group_gate(message: types.Message) -> bool:
    """
    Agar guruhda "/talab_yoqish" faollashtirilgan bo'lsa va foydalanuvchi hali botga
    /start bosmagan bo'lsa — xabarni o'chirib, ogohlantirish yuboradi.
    Qaytaradi: True = xabar davom etishi mumkin, False = bloklandi (allaqachon javob berildi).
    """
    if not message.from_user:
        return True
    group_row = db_get_group(message.chat.id)
    if not group_row or not group_row[5]:  # require_start yoqilmagan
        return True

    user_row = db_get_user(message.from_user.id)
    if user_row:  # botni allaqachon ishga tushirgan
        return True

    bot_username = BOT_USERNAME.lstrip("@")
    try:
        await message.delete()
    except Exception:
        pass  # bot "Delete messages" huquqiga ega bo'lmasligi mumkin, baribir ogohlantiramiz

    builder = InlineKeyboardBuilder()
    builder.button(text="🚀 Botni ishga tushirish", url=f"https://t.me/{bot_username}?start=guruh_{message.chat.id}")
    builder.adjust(1)
    try:
        await bot.send_message(
            message.chat.id,
            f"⚠️ {md_escape(message.from_user.full_name)}, guruhda yozish uchun avval botga start bosishingiz kerak!",
            reply_markup=builder.as_markup()
        )
    except Exception:
        pass
    return False


@dp.message(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}), F.text)
async def group_message_scanner(message: types.Message):
    if not await _check_group_gate(message):
        return

    urls = URL_REGEX.findall(message.text)
    if not urls:
        return
    target_url = urls[0]
    result = await check_url_safety(target_url)
    is_threat = "🔴" in result
    db_increment_group_scan(message.chat.id, threat_found=is_threat)
    if is_threat:
        try:
            await message.reply(
                f"🚨 **DIQQAT! Xavfli havola aniqlandi!**\n\n"
                f"🔗 {target_url}\n\n{result}\n\n"
                f"⚠️ Bu havolani ochmang!"
            )
        except Exception:
            pass


@dp.message(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}), F.photo)
async def group_photo_nsfw_scanner(message: types.Message):
    if not await _check_group_gate(message):
        return
    if not (SIGHTENGINE_API_USER and SIGHTENGINE_API_SECRET):
        return
    try:
        photo = message.photo[-1]
        file = await bot.get_file(photo.file_id)
        file_bytes_io = await bot.download_file(file.file_path)
        photo_bytes = file_bytes_io.read()
        is_flagged, score, _msg = await check_image_nsfw(photo_bytes)
        db_increment_group_scan(message.chat.id, threat_found=is_flagged)
        if is_flagged:
            kick_id = cache_kick_target(message.chat.id, message.from_user.id)
            builder = InlineKeyboardBuilder()
            builder.button(text="🚫 Foydalanuvchini chiqarish", callback_data=f"kick_{kick_id}")
            builder.button(text="✅ E'tiborsiz qoldirish", callback_data=f"ignore_kick_{kick_id}")
            builder.adjust(1)
            await message.reply(
                f"⚠️ **Diqqat!** Bu rasm 18+ kontent bo'lishi mumkin deb belgilandi (ehtimollik: {score}%).\n\n"
                f"Admin tekshirib, kerak bo'lsa xabarni o'chirib, foydalanuvchini chiqarib yuborishi mumkin:",
                reply_markup=builder.as_markup()
            )
    except Exception:
        pass


@dp.message(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}), F.document)
async def group_apk_scanner(message: types.Message):
    if not await _check_group_gate(message):
        return
    doc = message.document
    if not (doc and (doc.file_name.endswith(".apk") or doc.mime_type == "application/vnd.android.package-archive")):
        return

    if doc.file_size and doc.file_size > 20 * 1024 * 1024:
        size_mb = round(doc.file_size / (1024 * 1024), 1)
        try:
            await message.reply(
                f"❌ Bu fayl hajmi ({size_mb} MB) juda katta — Telegram bot API cheklovi tufayli "
                f"faqat 20 MB gacha bo'lgan fayllarni tekshira olaman."
            )
        except Exception:
            pass
        return

    try:
        await message.reply("📦 APK fayl aniqlandi, xavfsizlik tekshiruvi boshlandi...")
        file = await bot.get_file(doc.file_id)
        file_bytes_io = await bot.download_file(file.file_path)
        file_bytes = file_bytes_io.read()
        result = await check_apk_file_virustotal(file_bytes, doc.file_name)
        is_threat = "🔴" in result
        db_increment_group_scan(message.chat.id, threat_found=is_threat)
        await message.reply(f"🛡 **APK Tahlil ({doc.file_name}):**\n\n{result}")
    except Exception as e:
        logging.exception("Guruhda APK tekshirishda xatolik")
        try:
            await message.reply(f"❌ APK faylni tekshirishda xatolik yuz berdi: {type(e).__name__}")
        except Exception:
            pass


# ---------- SHAXSIY CHAT FUNKSIYALARI ----------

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

    # Agar foydalanuvchi guruhdagi "avval botni ishga tushiring" havolasi orqali kelgan bo'lsa,
    # o'sha guruhda yozish huquqini qaytaramiz
    if len(args) > 1 and args[1].startswith("guruh_"):
        try:
            target_chat_id = int(args[1].replace("guruh_", ""))
            await bot.restrict_chat_member(
                target_chat_id, user_id,
                permissions=types.ChatPermissions(
                    can_send_messages=True,
                    can_send_photos=True,
                    can_send_videos=True,
                    can_send_other_messages=True,
                )
            )
            await message.answer("✅ Tabriklaymiz! Endi guruhda erkin yozishingiz mumkin.")
        except Exception:
            pass

    if ref_id:
        conn = get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT referrals FROM users WHERE user_id = %s", (ref_id,))
        r = cursor.fetchone()
        if r:
            new_refs = r[0] + 1
            cursor.execute("UPDATE users SET referrals = %s WHERE user_id = %s", (new_refs, ref_id))
            conn.commit()
            cursor.close()
            conn.close()
            if new_refs % 5 == 0:
                db_grant_premium_days(ref_id, 1)
                try:
                    await bot.send_message(ref_id, "🎉 Tabriklaymiz! 5 ta do'st taklif qilganingiz uchun sizga **1 kunlik VIP Premium** taqdim etildi!")
                except Exception:
                    pass
        else:
            cursor.close()
            conn.close()

    welcome_text = (
        f"👋 Assalomu alaykum, **{md_escape(user_name)}**!\n\n"
        f"🛡 **UpShield** botiga xush kelibsiz! Bu bot orqali siz o'z loyihalaringiz va shaxsiy xavfsizligingizni to'liq nazorat qilishingiz mumkin.\n\n"
        f"🚀 **Botimizdagi asosiy imkoniyatlar:**\n"
        f"• 🌐 **Sayt Monitoringi:** Saytingiz ishlab turganini kuzatish\n"
        f"• 🤖 **24/7 Bot Monitoring:** Telegram botingiz uxlab qolmasligini ta'minlash\n"
        f"• 🔍 **Link/Phishing Tekshiruv:** VirusTotal + Google Safe Browsing orqali\n"
        f"• 📦 **APK Virus Tahlili:** Android ilovalarini 70+ antivirus bilan tekshirish\n"
        f"• 🔐 **Parol Kuchi, 📛 Email Breach, 📸 QR-kod Skaneri**\n"
        f"• 🏢 **Biznes Xavfsizlik:** SSL, Subdomen skaneri\n"
        f"• 💻 **Dasturchilar uchun:** Portlar va HTTP header tahlili\n"
        f"• 🕵️ **OSINT Markazi:** Telegram, IP/Domen, Email, Telefon\n\n"
        f"Quyidagi menyu orqali kerakli bo'limni tanlang:"
    )
    await message.answer(welcome_text, reply_markup=get_main_menu())


@dp.message(Command("yordam"))
async def help_cmd(message: types.Message):
    await message.answer(
        "🛡 **UpShield Bot — Yordam**\n\n"
        "Asosiy menyudagi tugmalar orqali barcha funksiyalarga kirishingiz mumkin:\n\n"
        "🛡 **Xavfsizlik Markazi** — link, APK, parol, email, QR, SSL, port tekshiruvlari\n"
        "🕵️ **OSINT Markazi** — Telegram, IP/Domen, Email, Telefon bo'yicha ma'lumot\n"
        "📊 **Saytlarim & Statistika** — qo'shgan sayt/botlaringiz va shaxsiy hisobot\n"
        "👥 **Referrals** — do'stlaringizni taklif qilib bepul Premium oling\n"
        "💎 **Premium** — cheksiz foydalanish uchun tariflar\n\n"
        "**Foydali buyruqlar:**\n"
        "/holat — shaxsiy statistikangiz\n"
        "/bekor — joriy amalni bekor qilish\n"
        "/promokod KOD — promokodni faollashtirish\n\n"
        "Savol bo'lsa: 💬 Admin bilan Aloqa"
    )


@dp.message(Command("holat"))
async def status_cmd(message: types.Message):
    await sites_stats_cmd(message)


@dp.message(Command("bekor"))
async def cancel_cmd(message: types.Message):
    db_update_user_field(message.from_user.id, "selected_plan", "")
    await message.answer("✅ Joriy amal bekor qilindi. Asosiy menyudan davom etishingiz mumkin.")


@dp.message(Command("bonus"))
async def bonus_cmd(message: types.Message):
    """Faqat admin uchun: biror foydalanuvchiga qo'lda bonus Premium kunlarini beradi."""
    if message.from_user.id != ADMIN_ID:
        return  # oddiy foydalanuvchiga hech narsa ko'rsatmaymiz

    args = message.text.split()
    if len(args) != 3:
        await message.answer(
            "🎁 Foydalanish: `/bonus USER_ID KUNLAR_SONI`\n\n"
            "Masalan: `/bonus 123456789 3` — shu foydalanuvchiga 3 kunlik Premium beradi."
        )
        return

    try:
        target_user_id = int(args[1])
        days = int(args[2])
    except ValueError:
        await message.answer("❌ USER_ID va KUNLAR_SONI raqam bo'lishi kerak.")
        return

    target_row = db_get_user(target_user_id)
    if not target_row:
        await message.answer("❌ Bunday foydalanuvchi bazada topilmadi.")
        return

    db_grant_premium_days(target_user_id, days)
    await message.answer(f"✅ {target_user_id} ID'li foydalanuvchiga {days} kunlik bonus Premium berildi.")
    try:
        await bot.send_message(
            target_user_id,
            f"🎁 Sizga admin tomonidan **{days} kunlik bonus VIP Premium** taqdim etildi! Rahmat, UpShield'dan foydalanganingiz uchun!"
        )
    except Exception:
        pass


@dp.message(Command("promokod"))
async def promokod_cmd(message: types.Message):
    user_id = message.from_user.id
    args = message.text.split(maxsplit=1)

    if len(args) < 2:
        await message.answer(
            "🎟 Promokodni shunday yuboring:\n`/promokod KOD123`"
        )
        return

    code = args[1].strip()
    success, msg = db_redeem_promo(user_id, code)
    await message.answer(msg)


@dp.message(F.text == "🛡 Xavfsizlik Markazi")
async def security_menu_cmd(message: types.Message):
    await message.answer("🛡 **Xavfsizlik Markazi** — kerakli bo'limni tanlang:", reply_markup=get_security_menu())


@dp.message(F.text == "🕵️‍♂️ OSINT Markazi")
async def osint_menu_cmd(message: types.Message):
    await message.answer("🕵️ **OSINT Markazi** — nimani qidirmoqchisiz?", reply_markup=get_osint_menu())


@dp.message(F.text == "⚙️ Sozlamalar")
async def settings_menu_cmd(message: types.Message):
    await message.answer("⚙️ **Sozlamalar:**", reply_markup=get_settings_menu())


@dp.message(F.text == "🔔 Xabarnomalar")
async def notifications_cmd(message: types.Message):
    user_id = message.from_user.id
    row = db_get_user(user_id)
    current = row[6] if row else 1
    new_val = 0 if current == 1 else 1
    db_update_user_field(user_id, "notifications", new_val)
    status = "yoqildi ✅" if new_val == 1 else "o'chirildi 🔕"
    await message.answer(f"🔔 Bildirishnomalar (sayt/bot o'chib qolganda ogohlantirish) endi **{status}**")


@dp.message(F.text == "👥 Referrals (5 ta = 1 kunlik VIP)")
async def referrals_cmd(message: types.Message):
    user_id = message.from_user.id
    row = db_get_user(user_id)
    refs = row[4] if row else 0
    link = f"https://t.me/{BOT_USERNAME.lstrip('@')}?start=ref_{user_id}"

    top = db_top_referrals(10)
    leaderboard = "\n".join(f"{i+1}. {name} — {cnt} ta" for i, (name, cnt) in enumerate(top)) or "Hali hech kim yo'q"

    text = (
        f"👥 **Referral tizimi**\n\n"
        f"Sizning havolangiz:\n`{link}`\n\n"
        f"Sizning taklif qilganlaringiz: **{refs} ta**\n"
        f"Har 5 ta do'st = 1 kunlik VIP Premium 🎁\n\n"
        f"🏆 **TOP-10 reyting:**\n{leaderboard}"
    )
    await message.answer(text)


@dp.message(F.text == "📊 Saytlarim & Statistika")
async def sites_stats_cmd(message: types.Message):
    user_id = message.from_user.id
    row = db_get_user(user_id)
    if not row:
        await message.answer("Iltimos, /start bosing.")
        return

    is_prem = row[2] == 1
    expire = row[3]
    actions_left = row[8]
    checks_count = row[10] if len(row) > 10 else 0
    referrals = row[4]

    prem_text = "Bepul tarif"
    if is_prem:
        prem_text = f"VIP Premium (Muddati: {expire})" if expire else "Cheksiz VIP Premium 👑"

    sites = db_get_user_sites(user_id)
    bots_list = db_get_user_bots(user_id)

    sites_text = "\n".join(
        f"• {url} — {'✅ Faol' if status == 1 else '⏳ Kutilmoqda'}" for _, url, status in sites
    ) or "Hali sayt qo'shmagansiz"

    bots_text = "\n".join(
        f"• {name} — {'✅ Faol' if status == 1 else '⏳ Kutilmoqda'}" for _, _, name, status in bots_list
    ) or "Hali bot qo'shmagansiz"

    text = (
        f"📈 **Shaxsiy Dashboard**\n\n"
        f"💎 Tarif: {prem_text}\n"
        f"🔢 Qolgan bepul urinishlar: {actions_left}\n"
        f"✅ Jami tekshiruvlar: {checks_count}\n"
        f"👥 Referrallar: {referrals}\n\n"
        f"🌐 **Saytlaringiz:**\n{sites_text}\n\n"
        f"🤖 **Botlaringiz:**\n{bots_text}"
    )
    await message.answer(text)


@dp.message(F.text == "💎 Premium")
async def premium_info_cmd(message: types.Message):
    user_id = message.from_user.id
    user_row = db_get_user(user_id)
    is_prem = user_row[2] == 1 if user_row else False
    expire_date = user_row[3] if user_row else None

    status_text = "**Bepul tarif**"
    if is_prem:
        status_text = f"**VIP Premium 💎** (Muddati: {expire_date})" if expire_date else "**Cheksiz VIP Premium 👑**"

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


PLAN_INFO = {
    "buy_prem_day": ("1 Kunlik VIP Premium", "3,000 so'm", 1),
    "buy_prem_week": ("Haftalik VIP Premium", "10,000 so'm", 7),
    "buy_prem_month": ("Oylik VIP Premium", "25,000 so'm", 30),
    "buy_prem_lifetime": ("Cheksiz (Lifetime) VIP Premium", "70,000 so'm", None),
}

@dp.callback_query(F.data.startswith("buy_prem_"))
async def buy_premium_callback(callback: types.CallbackQuery):
    await callback.answer()
    plan_type = callback.data
    plan_name, price, _days = PLAN_INFO.get(plan_type, ("Noma'lum", "?", None))

    db_update_user_field(callback.from_user.id, "selected_plan", f"expecting:payment_screenshot:{plan_type}")

    text = (
        f"💎 **Tanlangan tarif:** {plan_name}\n"
        f"💰 **To'lov summasi:** {price}\n\n"
        f"📥 **Karta raqam:** `8600 0000 0000 0000`\n"
        f"🏦 Humo/UzCard\n"
        f"👤 **Karta egasi:** Matkarimov Shoxruzbek\n\n"
        f"1️⃣ Yuqoridagi kartaga **{price}** miqdorida to'lov qiling\n"
        f"2️⃣ To'lov chekini (rasm) shu yerga yuboring\n"
        f"3️⃣ Admin tasdiqlagach, **{plan_name}** avtomatik faollashadi\n\n"
        f"❓ To'lovda muammo bo'lsa — admin: {md_escape(CONSULTING_CONTACT)}"
    )

    try:
        contact_username = CONSULTING_CONTACT.lstrip("@")
        if not contact_username:
            raise ValueError("CONSULTING_CONTACT bo'sh")
        builder = InlineKeyboardBuilder()
        builder.button(text="💬 Admin bilan bog'lanish", url=f"https://t.me/{contact_username}")
        builder.adjust(1)
        await callback.message.answer(text, reply_markup=builder.as_markup())
    except Exception as e:
        logging.exception("To'lov xabarini tugma bilan yuborishda xatolik, tugmasiz yuborilmoqda")
        # Tugma bilan yuborish muvaffaqiyatsiz bo'lsa ham, MATN albatta yetib borishi kerak
        await callback.message.answer(text)


@dp.message(F.text == "➕ Guruhga Qo'shish")
async def add_to_group_cmd(message: types.Message):
    builder = InlineKeyboardBuilder()
    bot_username = BOT_USERNAME.lstrip("@")
    builder.button(text="➕ Guruh tanlash va qo'shish", url=f"https://t.me/{bot_username}?startgroup=true")
    builder.adjust(1)
    await message.answer(
        "🛡 **UpShield'ni guruhingizga qo'shish**\n\n"
        "Tugmani bosing, keyin guruhingizni tanlang. Qo'shilgach:\n\n"
        "1️⃣ @BotFather orqali \"Group Privacy\"ni **o'chirganingizga** ishonch hosil qiling (bu allaqachon qilingan bo'lsa kerak)\n"
        "2️⃣ Botni guruhda **admin** qilib qo'ying — shunda u xabarlarni to'liq ko'ra oladi\n\n"
        "Shundan keyin bot avtomatik ravishda:\n"
        "• Guruhga tashlangan har qanday havola/APK faylni skanerlaydi\n"
        "• A'zolar sonini sokin kuzatib boradi (spam bo'lmasligi uchun har kirish/chiqishda emas)\n"
        "• Kuniga bir marta yoki `/guruh_statistika` orqali so'ralganda hisobot beradi",
        reply_markup=builder.as_markup()
    )


@dp.message(F.text == "📱 QR-kod Yaratish")
async def qr_generate_cmd(message: types.Message):
    db_update_user_field(message.from_user.id, "selected_plan", "expecting:qr_generate")
    await message.answer("📱 QR-kodga aylantirmoqchi bo'lgan matn yoki havolani yuboring:")


async def send_quiz_question(chat_id: int, user_id: int):
    session = QUIZ_SESSIONS.get(user_id)
    if not session:
        return
    index = session["index"]
    if index >= len(QUIZ_QUESTIONS):
        score = session["score"]
        total = len(QUIZ_QUESTIONS)
        del QUIZ_SESSIONS[user_id]

        if score == total:
            verdict = "🏆 Ajoyib! Siz haqiqiy xavfsizlik ustasisiz!"
        elif score >= total * 0.7:
            verdict = "🥈 Yaxshi natija! Bilimingiz yetarlicha kuchli."
        elif score >= total * 0.4:
            verdict = "🥉 Yomon emas, lekin yana o'rganish kerak."
        else:
            verdict = "⚠️ Xavfsizlik asoslarini ko'proq o'rganishingiz tavsiya etiladi."

        share_text = f"Men UpShield xavfsizlik testida {score}/{total} ball to'pladim! Sen ham sinab ko'r: https://t.me/{BOT_USERNAME.lstrip('@')}"

        await bot.send_message(
            chat_id,
            f"🎯 **Test yakunlandi!**\n\n"
            f"✅ Natijangiz: **{score}/{total}**\n\n"
            f"{verdict}\n\n"
            f"📤 Natijangizni do'stlaringiz bilan ulashing:\n`{share_text}`"
        )
        return

    q = QUIZ_QUESTIONS[index]
    builder = InlineKeyboardBuilder()
    for i, option in enumerate(q["options"]):
        builder.button(text=option, callback_data=f"quiz_ans_{i}")
    builder.adjust(1)
    await bot.send_message(
        chat_id,
        f"❓ **Savol {index + 1}/{len(QUIZ_QUESTIONS)}:**\n\n{q['q']}",
        reply_markup=builder.as_markup()
    )


@dp.message(F.text == "🎯 Xavfsizlik Testi")
async def start_quiz_cmd(message: types.Message):
    user_id = message.from_user.id
    QUIZ_SESSIONS[user_id] = {"index": 0, "score": 0}
    await message.answer(
        f"🎯 **Xavfsizlik Testi**\n\n"
        f"{len(QUIZ_QUESTIONS)} ta savoldan iborat qisqa test. Har bir savolga eng to'g'ri javobni tanlang!"
    )
    await send_quiz_question(message.chat.id, user_id)


@dp.callback_query(F.data.startswith("quiz_ans_"))
async def quiz_answer_cb(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    session = QUIZ_SESSIONS.get(user_id)
    if not session:
        await callback.answer("Bu test sessiyasi tugagan. Qaytadan boshlang.", show_alert=True)
        return

    chosen = int(callback.data.replace("quiz_ans_", ""))
    index = session["index"]
    correct = QUIZ_QUESTIONS[index]["correct"]

    if chosen == correct:
        session["score"] += 1
        await callback.answer("✅ To'g'ri!")
    else:
        correct_text = QUIZ_QUESTIONS[index]["options"][correct]
        await callback.answer(f"❌ Noto'g'ri. To'g'ri javob: {correct_text}", show_alert=True)

    session["index"] += 1
    try:
        await callback.message.delete()
    except Exception:
        pass
    await send_quiz_question(callback.message.chat.id, user_id)


@dp.message(F.text == "🌐 Web Panel (Mini App)")
async def web_panel_cmd(message: types.Message):
    builder = InlineKeyboardBuilder()
    builder.button(text="🚀 Panelni Ochish (Web App)", web_app=types.WebAppInfo(url="https://google.com"))
    builder.adjust(1)
    await message.answer(
        "🌐 **UpShield Web Panel (Mini App):**\n\n"
        "⚠️ Eslatma: hozircha bu vaqtinchalik havola. Haqiqiy panel tayyor bo'lgach shu tugma yangilanadi.",
        reply_markup=builder.as_markup()
    )


@dp.message(F.text == "💬 Admin bilan Aloqa")
async def support_menu_cmd(message: types.Message):
    db_update_user_field(message.from_user.id, "selected_plan", "expecting:support_chat")
    await message.answer("💬 Xabaringizni yozing, u adminga yuboriladi:")


# ---------- Security menu callbacks ----------
@dp.callback_query(F.data == "sec_check_site")
async def sec_check_site_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:site_url")
    await callback.message.answer("🌐 Monitoring qilinishi kerak bo'lgan sayt havolasini (URL) yuboring:")

@dp.callback_query(F.data == "sec_check_bot")
async def sec_check_bot_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:bot_token")
    await callback.message.answer(
        "🤖 **Bot 24/7 rejimi**\n\n"
        "Bu funksiya 2 narsani qiladi:\n"
        "1️⃣ Botingiz tokeni hali ham amal qilishini tekshiradi\n"
        "2️⃣ Botingiz ishlab turgan hosting manzilingizga (URL) muntazam so'rov yuborib, uni \"uxlab qolishdan\" saqlaydi\n\n"
        "🔒 **Xavfsizlik haqida:** tokeningiz bazamizda **shifrlangan holda** saqlanadi (hech kim, hatto biz ham, uni ochiq matn holida ko'ra olmaymiz). "
        "U faqat avtomatik tekshiruv uchun ishlatiladi, boshqa hech kimga berilmaydi yoki ko'rsatilmaydi.\n\n"
        "Avval @BotFather'dan olgan bot tokeningizni yuboring:"
    )

@dp.callback_query(F.data == "sec_phishing")
async def sec_phishing_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:check_phishing")
    await callback.message.answer("🔍 Tekshirmoqchi bo'lgan havolani (URL) yuboring:")

@dp.callback_query(F.data == "sec_apk")
async def sec_apk_cb(callback: types.CallbackQuery):
    await callback.answer()
    await callback.message.answer("📦 Iltimos, virusga tekshirilishi kerak bo'lgan `.apk` faylni yuboring (30-60 soniya vaqt oladi).")

@dp.callback_query(F.data == "sec_password")
async def sec_password_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:password_check")
    await callback.message.answer(
        "🔐 Tekshirmoqchi bo'lgan parolni yuboring.\n\n"
        "⚠️ Xavfsizlik uchun: real ishlatadigan parolingizni emas, shunga o'xshash namunani yuborish tavsiya etiladi."
    )

@dp.callback_query(F.data == "sec_breach")
async def sec_breach_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:breach_email")
    await callback.message.answer("📛 Tekshirmoqchi bo'lgan email manzilini yuboring:")

@dp.callback_query(F.data == "sec_qr")
async def sec_qr_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:qr_photo")
    await callback.message.answer("📸 QR-kod rasmini yuboring, men ichidagi havolani tekshirib beraman.")

@dp.callback_query(F.data == "sec_ocr")
async def sec_ocr_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:ocr_photo")
    await callback.message.answer(
        "🖼 Shubhali xabar/SMS skrinshotini yuboring — men ichidagi matnni o'qib, "
        "firibgarlik belgilarini tekshirib beraman."
    )

@dp.callback_query(F.data == "sec_biznes")
async def sec_biznes_cb(callback: types.CallbackQuery):
    await callback.answer()
    await callback.message.answer("🏢 **Biznes Xavfsizlik:**", reply_markup=get_biznes_security_menu())

@dp.callback_query(F.data == "sec_dev")
async def sec_dev_cb(callback: types.CallbackQuery):
    await callback.answer()
    await callback.message.answer("💻 **Dasturchilar uchun:**", reply_markup=get_dev_security_menu())

@dp.callback_query(F.data == "sec_back")
async def sec_back_cb(callback: types.CallbackQuery):
    await callback.answer()
    await callback.message.answer("🛡 **Xavfsizlik Markazi:**", reply_markup=get_security_menu())

@dp.callback_query(F.data == "sec_ssl")
async def sec_ssl_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:ssl_domain")
    await callback.message.answer("🔒 SSL sertifikatini tekshirish uchun domen nomini yuboring (masalan: example.com):")

@dp.callback_query(F.data == "sec_subdomain")
async def sec_subdomain_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:subdomain_scan")
    await callback.message.answer("🌿 Subdomenlarini skanerlash uchun domen nomini yuboring (masalan: example.com):")

@dp.callback_query(F.data == "sec_ports")
async def sec_ports_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:port_scan")
    await callback.message.answer(
        "⚙️ Portlarni tekshirish uchun domen nomini yuboring.\n\n"
        "⚠️ FAQAT o'zingizga tegishli domenlarni tekshiring — boshqa birovning saytini ruxsatsiz skanerlash noqonuniy bo'lishi mumkin."
    )

@dp.callback_query(F.data == "sec_headers")
async def sec_headers_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:header_scan")
    await callback.message.answer("📋 HTTP headerlarini tekshirish uchun domen nomini yuboring:")


# ---------- OSINT menu callbacks ----------
@dp.callback_query(F.data == "osint_tg")
async def osint_tg_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:osint_tg")
    await callback.message.answer("👤 Telegram ID yoki @username yuboring:")

@dp.callback_query(F.data == "osint_ip")
async def osint_ip_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:osint_ip")
    await callback.message.answer("🌐 IP manzil yoki domen nomini yuboring:")

@dp.callback_query(F.data == "osint_email")
async def osint_email_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:osint_email")
    await callback.message.answer("📧 Email manzilini yuboring:")

@dp.callback_query(F.data == "osint_phone")
async def osint_phone_cb(callback: types.CallbackQuery):
    await callback.answer()
    db_update_user_field(callback.from_user.id, "selected_plan", "expecting:osint_phone")
    await callback.message.answer("☎️ Telefon raqamini xalqaro formatda yuboring (masalan: +998901234567):")


# ---------- Settings callbacks ----------
@dp.callback_query(F.data == "settings_lang")
async def settings_lang_cb(callback: types.CallbackQuery):
    await callback.answer()
    await callback.message.answer("🌍 Tilni tanlang:", reply_markup=get_language_menu())

@dp.callback_query(F.data.startswith("lang_"))
async def lang_set_cb(callback: types.CallbackQuery):
    lang = callback.data.replace("lang_", "")
    db_update_user_field(callback.from_user.id, "language", lang)
    await callback.answer("Til saqlandi ✅")
    names = {"uz": "O'zbek", "ru": "Русский", "en": "English"}
    await callback.message.answer(
        f"✅ Tanlovingiz ({names.get(lang, lang)}) saqlandi.\n\n"
        f"⚠️ Halol aytamiz: hozircha bot xabarlarini boshqa tilga **tarjima qilish hali ishlamaydi** — "
        f"bu funksiya kelajakda qo'shiladi. Hozircha bot faqat o'zbek tilida javob beradi."
    )

@dp.callback_query(F.data == "settings_notif")
async def settings_notif_cb(callback: types.CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    row = db_get_user(user_id)
    current = row[6] if row else 1
    new_val = 0 if current == 1 else 1
    db_update_user_field(user_id, "notifications", new_val)
    status = "yoqildi ✅" if new_val == 1 else "o'chirildi 🔕"
    await callback.message.answer(f"🔔 Bildirishnomalar endi **{status}**")

@dp.callback_query(F.data == "settings_delete_site")
async def settings_delete_site_cb(callback: types.CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    sites = db_get_user_sites(user_id)
    if not sites:
        await callback.message.answer("Sizda o'chiriladigan sayt yo'q.")
        return
    builder = InlineKeyboardBuilder()
    for site_id, url, status in sites:
        builder.button(text=f"🗑 {url}", callback_data=f"confirm_del_site_{site_id}")
    builder.adjust(1)
    await callback.message.answer("Qaysi saytni o'chirmoqchisiz?", reply_markup=builder.as_markup())

@dp.callback_query(F.data.startswith("confirm_del_site_"))
async def confirm_delete_site_cb(callback: types.CallbackQuery):
    site_id = int(callback.data.replace("confirm_del_site_", ""))
    owner_id = db_get_site_owner(site_id)
    if owner_id != callback.from_user.id:
        await callback.answer("Bu sizning saytingiz emas!", show_alert=True)
        return
    db_remove_site_by_id(site_id)
    await callback.answer("O'chirildi ✅")
    await callback.message.answer("🗑 Sayt o'chirildi va monitoring to'xtatildi.")

@dp.callback_query(F.data == "settings_delete_bot")
async def settings_delete_bot_cb(callback: types.CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    bots_list = db_get_user_bots(user_id)
    if not bots_list:
        await callback.message.answer("Sizda o'chiriladigan bot yo'q.")
        return
    builder = InlineKeyboardBuilder()
    for b_id, token, name, status in bots_list:
        builder.button(text=f"🗑 {name}", callback_data=f"confirm_del_bot_{b_id}")
    builder.adjust(1)
    await callback.message.answer("Qaysi botni o'chirmoqchisiz?", reply_markup=builder.as_markup())

@dp.callback_query(F.data.startswith("confirm_del_bot_"))
async def confirm_delete_bot_cb(callback: types.CallbackQuery):
    bot_id = int(callback.data.replace("confirm_del_bot_", ""))
    owner_id = db_get_bot_owner(bot_id)
    if owner_id != callback.from_user.id:
        await callback.answer("Bu sizning botingiz emas!", show_alert=True)
        return
    db_remove_bot_by_id(bot_id)
    TOKEN_INVALID_NOTIFIED.discard(bot_id)
    await callback.answer("O'chirildi ✅")
    await callback.message.answer("🗑 Bot o'chirildi va 24/7 monitoring to'xtatildi.")


# ---------- PDF callback ----------
@dp.callback_query(F.data.startswith("kick_"))
async def kick_user_cb(callback: types.CallbackQuery):
    kick_id = int(callback.data.replace("kick_", ""))
    target = KICK_CACHE.get(kick_id)
    if not target:
        await callback.answer("Bu so'rov muddati tugagan.", show_alert=True)
        return
    chat_id, user_id = target

    # Faqat guruh admin'lari tasdiqlay olishi kerak
    try:
        member = await bot.get_chat_member(chat_id, callback.from_user.id)
        if member.status not in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR):
            await callback.answer("Faqat guruh admin'lari bu amalni bajara oladi!", show_alert=True)
            return
    except Exception:
        pass

    try:
        await bot.ban_chat_member(chat_id, user_id)
        await bot.unban_chat_member(chat_id, user_id, only_if_banned=True)
        await callback.answer("Foydalanuvchi chiqarildi ✅")
        await callback.message.edit_text(callback.message.text + "\n\n✅ FOYDALANUVCHI CHIQARILDI")
    except Exception as e:
        await callback.answer(f"Xatolik: bot admin emas yoki huquqi yetarli emas ({type(e).__name__})", show_alert=True)
    KICK_CACHE.pop(kick_id, None)


@dp.callback_query(F.data.startswith("ignore_kick_"))
async def ignore_kick_cb(callback: types.CallbackQuery):
    kick_id = int(callback.data.replace("ignore_kick_", ""))
    KICK_CACHE.pop(kick_id, None)
    await callback.answer("E'tiborsiz qoldirildi")
    await callback.message.edit_text(callback.message.text + "\n\n✅ E'tiborsiz qoldirildi (admin tomonidan)")


@dp.callback_query(F.data.startswith("pdf_"))
async def pdf_download_cb(callback: types.CallbackQuery):
    await callback.answer()
    try:
        report_id = int(callback.data.replace("pdf_", ""))
        report = REPORT_CACHE.get(report_id)
        if not report:
            await callback.message.answer("❌ Bu hisobot muddati tugagan (bot qayta ishga tushgan bo'lishi mumkin). Tekshiruvni qayta bajaring.")
            return
        title, content = report
        path = generate_pdf_report(title, content)
        await callback.message.answer_document(types.FSInputFile(path), caption="📄 Hisobotingiz tayyor")
    except Exception as e:
        logging.exception("PDF yaratishda xatolik")
        await callback.message.answer(f"❌ PDF yaratishda xatolik chiqdi: {type(e).__name__}. Admin bilan bog'laning: {md_escape(CONSULTING_CONTACT)}")


# ---------- Admin: site/bot approval ----------
@dp.callback_query(F.data.startswith("admin_site_accept_"))
async def admin_site_accept_cb(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q", show_alert=True)
        return
    site_id = int(callback.data.replace("admin_site_accept_", ""))
    db_set_site_status(site_id, 1)
    await callback.answer("Tasdiqlandi ✅")
    await callback.message.edit_text(callback.message.text + "\n\n✅ TASDIQLANDI — monitoring boshlandi")

@dp.callback_query(F.data.startswith("admin_site_reject_"))
async def admin_site_reject_cb(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q", show_alert=True)
        return
    site_id = int(callback.data.replace("admin_site_reject_", ""))
    db_remove_site_by_id(site_id)
    await callback.answer("Rad etildi ❌")
    await callback.message.edit_text(callback.message.text + "\n\n❌ RAD ETILDI")

@dp.callback_query(F.data.startswith("admin_bot_accept_"))
async def admin_bot_accept_cb(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q", show_alert=True)
        return
    bot_id = int(callback.data.replace("admin_bot_accept_", ""))
    db_set_bot_status(bot_id, 1)
    await callback.answer("Tasdiqlandi ✅")
    await callback.message.edit_text(callback.message.text + "\n\n✅ TASDIQLANDI — 24/7 monitoring boshlandi")

@dp.callback_query(F.data.startswith("admin_bot_reject_"))
async def admin_bot_reject_cb(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q", show_alert=True)
        return
    bot_id = int(callback.data.replace("admin_bot_reject_", ""))
    db_remove_bot_by_id(bot_id)
    await callback.answer("Rad etildi ❌")
    await callback.message.edit_text(callback.message.text + "\n\n❌ RAD ETILDI")


# ---------- Admin: payment approval ----------
@dp.callback_query(F.data.startswith("admin_pay_accept_"))
async def admin_pay_accept_cb(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q", show_alert=True)
        return
    payment_id = int(callback.data.replace("admin_pay_accept_", ""))
    payment = db_get_payment(payment_id)
    if not payment:
        await callback.answer("Topilmadi", show_alert=True)
        return
    _, user_id, plan, _tx, status = payment
    if status == "accepted":
        await callback.answer("Bu to'lov allaqachon tasdiqlangan", show_alert=True)
        return
    _plan_name, _price, days = PLAN_INFO.get(plan, (None, None, None))
    if days is None and plan == "buy_prem_lifetime":
        db_update_user_field(user_id, "is_integer_prem", 1)
        db_update_user_field(user_id, "prem_expire", None)
    else:
        db_grant_premium_days(user_id, days or 0)
    db_set_payment_status(payment_id, "accepted")
    await callback.answer("Tasdiqlandi ✅")
    await callback.message.edit_caption(caption=(callback.message.caption or "") + "\n\n✅ TASDIQLANDI")
    try:
        await bot.send_message(user_id, "🎉 To'lovingiz tasdiqlandi! Premium statusingiz faollashtirildi.")
    except Exception:
        pass

@dp.callback_query(F.data.startswith("admin_pay_reject_"))
async def admin_pay_reject_cb(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Ruxsat yo'q", show_alert=True)
        return
    payment_id = int(callback.data.replace("admin_pay_reject_", ""))
    payment = db_get_payment(payment_id)
    if payment:
        db_set_payment_status(payment_id, "rejected")
        user_id = payment[1]
        try:
            await bot.send_message(user_id, "❌ To'lovingiz tasdiqlanmadi. Chekni tekshirib, admin bilan bog'laning.")
        except Exception:
            pass
    await callback.answer("Rad etildi")
    await callback.message.edit_caption(caption=(callback.message.caption or "") + "\n\n❌ RAD ETILDI")


# ---------- Document handler (APK) ----------
@dp.message(F.document)
async def handle_file_uploads(message: types.Message):
    user_id = message.from_user.id
    doc = message.document
    if doc and (doc.file_name.endswith(".apk") or doc.mime_type == "application/vnd.android.package-archive"):
        if doc.file_size and doc.file_size > 20 * 1024 * 1024:
            size_mb = round(doc.file_size / (1024 * 1024), 1)
            await message.answer(
                f"❌ Bu fayl hajmi ({size_mb} MB) juda katta.\n\n"
                f"⚠️ Telegram bot API cheklovi tufayli, botlar faqat **20 MB gacha** bo'lgan fayllarni yuklab olishi mumkin — "
                f"bu Telegram'ning o'zi qo'ygan cheklov, biz o'zgartira olmaymiz.\n\n"
                f"Katta APK fayllarni boshqa (masalan kompyuterdagi) antivirus yoki virustotal.com saytiga to'g'ridan-to'g'ri "
                f"yuklab tekshirishni tavsiya qilamiz."
            )
            return
        if not db_use_action(user_id):
            await message.answer(OUT_OF_ATTEMPTS_TEXT, reply_markup=get_premium_menu())
            return
        await message.answer("📦 APK fayl qabul qilindi. VirusTotal orqali tahlil qilinmoqda (1 daqiqagacha vaqt olishi mumkin)...")
        try:
            file = await bot.get_file(doc.file_id)
            file_bytes_io = await bot.download_file(file.file_path)
            file_bytes = file_bytes_io.read()
        except Exception as e:
            await message.answer(f"❌ Faylni yuklab bo'lmadi: {type(e).__name__}. Fayl hajmi yoki formati muammoli bo'lishi mumkin.")
            return
        result = await check_apk_file_virustotal(file_bytes, doc.file_name)
        db_increment_checks(user_id)
        report_id = cache_report(f"APK Tahlil: {doc.file_name}", result)
        await message.answer(f"🛡 **APK Tahlil Natijasi ({doc.file_name}):**\n\n{result}", reply_markup=get_pdf_button(report_id))
    else:
        await message.answer("⚠️ Iltimos, faqat `.apk` formatidagi Android ilovasini yuboring.")


# ---------- Photo handler (QR + payment screenshots) ----------
@dp.message(F.photo)
async def handle_photo_uploads(message: types.Message):
    user_id = message.from_user.id
    user_row = db_get_user(user_id)
    plan_data = user_row[7] if user_row and user_row[7] else ""

    photo = message.photo[-1]
    file = await bot.get_file(photo.file_id)
    file_bytes_io = await bot.download_file(file.file_path)
    file_bytes = file_bytes_io.read()

    if plan_data == "expecting:qr_photo":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer(OUT_OF_ATTEMPTS_TEXT, reply_markup=get_premium_menu())
            return
        decoded = decode_qr_from_bytes(file_bytes)
        if not decoded:
            await message.answer("❌ QR-koddan ma'lumot o'qib bo'lmadi. Rasm aniqroq bo'lishi kerak.")
            return
        await message.answer(f"📸 QR-koddan topildi:\n`{decoded}`\n\nTekshirilmoqda...")
        if decoded.startswith(("http://", "https://")):
            result = await check_url_safety(decoded)
            db_increment_checks(user_id)
            report_id = cache_report("QR-kod tekshiruvi", f"Havola: {decoded}\n\n{result}")
            await message.answer(f"🛡 **QR-kod natijasi:**\n\n{result}", reply_markup=get_pdf_button(report_id))
        else:
            await message.answer("ℹ️ Bu QR-kod havola emas, shuning uchun xavfsizlik tekshiruvi o'tkazilmadi.")
        return

    if plan_data == "expecting:ocr_photo":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer(OUT_OF_ATTEMPTS_TEXT, reply_markup=get_premium_menu())
            return
        await message.answer("🖼 Rasm tahlil qilinmoqda...")
        extracted_text = await extract_text_from_image(file_bytes)
        db_increment_checks(user_id)
        if extracted_text.startswith(("⚪", "❌")):
            await message.answer(extracted_text)
            return
        result = analyze_text_for_phishing(extracted_text)
        report_id = cache_report("Skrinshot Tahlili (OCR)", result)
        await message.answer(result, reply_markup=get_pdf_button(report_id))
        return

    if plan_data.startswith("expecting:payment_screenshot:"):
        plan_type = plan_data.replace("expecting:payment_screenshot:", "")
        db_update_user_field(user_id, "selected_plan", "")

        # Ichki (avtomatik) tranzaksiya ID - foydalanuvchidan hech narsa talab qilinmaydi,
        # faqat bazada har bir to'lov yozuvi bir xil bo'lib qolmasligi uchun ishlatiladi
        internal_id = f"{user_id}_{int(datetime.now().timestamp())}"
        payment_id = db_add_payment(user_id, plan_type, internal_id)

        plan_name, price, _days = PLAN_INFO.get(plan_type, ("Noma'lum", "?", None))
        builder = InlineKeyboardBuilder()
        builder.button(text="✅ Tasdiqlash", callback_data=f"admin_pay_accept_{payment_id}")
        builder.button(text="❌ Rad etish", callback_data=f"admin_pay_reject_{payment_id}")
        builder.adjust(2)

        admin_caption = (
            f"💳 **Yangi to'lov!**\n\n"
            f"👤 {message.from_user.full_name} (ID: {user_id})\n"
            f"📦 Tarif: {plan_name} ({price})"
        )
        await bot.send_photo(ADMIN_ID, photo.file_id, caption=admin_caption, reply_markup=builder.as_markup())
        await message.answer("✅ To'lovingiz qabul qilindi va admin tekshiruviga yuborildi. Tez orada javob bo'ladi!")
        return

    # boshqa hech narsa kutilmayotgan bo'lsa
    await message.answer("ℹ️ Rasm qabul qilindi, lekin hozircha bu rasm uchun kutilayotgan amal yo'q.")


# ---------- Main text handler ----------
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
                        target_user_id = int(line.split("ID:")[1].strip().rstrip(")"))
                        await bot.send_message(target_user_id, f"💬 **Admin javobi:**\n\n{message.text}")
                        await message.answer("✅ Javob foydalanuvchiga yuborildi!")
                        return
            except Exception as e:
                await message.answer(f"❌ Xatolik yuz berdi: {e}")
                return

    if plan_data == "expecting:osint_tg":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer(OUT_OF_ATTEMPTS_TEXT, reply_markup=get_premium_menu())
            return
        query = message.text.strip()
        db_increment_checks(user_id)
        builder = InlineKeyboardBuilder()
        if query.isdigit():
            builder.button(text="👤 Profilga O'tish", url=f"tg://openuser?id={query}")
        elif query.startswith("@"):
            uname = query.replace("@", "")
            builder.button(text="👤 Profilga O'tish", url=f"https://t.me/{uname}")
        builder.adjust(1)
        await message.answer(f"🕵️‍♂️ **Telegram OSINT ({query}):**\n• Havola tayyorlandi. Profilni ko'rish uchun tugmani bosing.", reply_markup=builder.as_markup())
        return

    if plan_data == "expecting:osint_ip":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer(OUT_OF_ATTEMPTS_TEXT, reply_markup=get_premium_menu())
            return
        target = message.text.strip()
        db_increment_checks(user_id)

        is_ip = False
        try:
            import ipaddress as _ipaddress
            _ipaddress.ip_address(target)
            is_ip = True
        except ValueError:
            is_ip = False

        if is_ip:
            result = await ip_geolocation(target)
            await message.answer(result)
        else:
            await message.answer("🔎 Tekshirilmoqda, biroz kuting...")
            whois_result = await domain_whois(target)
            try:
                resolved_ip = socket.gethostbyname(target)
                geo_result = await ip_geolocation(resolved_ip)
            except Exception:
                geo_result = "⚪ Domen IP manziliga ajratilmadi (DNS xatosi)."
            await message.answer(f"{whois_result}\n\n{geo_result}")
        return

    if plan_data == "expecting:osint_email":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer(OUT_OF_ATTEMPTS_TEXT, reply_markup=get_premium_menu())
            return
        email = message.text.strip()
        db_increment_checks(user_id)
        is_valid_format = bool(re.match(r"^[^@]+@[^@]+\.[^@]+$", email))
        format_text = "To'g'ri format ✅" if is_valid_format else "Noto'g'ri format ❌"
        note = "Chuqurroq tekshiruv uchun \"Email Breach Tekshirish\" bo'limidan foydalaning."
        await message.answer(f"📧 Email format tekshiruvi: {format_text}\n\nℹ️ {note}")
        return

    if plan_data == "expecting:osint_phone":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer(OUT_OF_ATTEMPTS_TEXT, reply_markup=get_premium_menu())
            return
        result = phone_osint(message.text.strip())
        db_increment_checks(user_id)
        await message.answer(result)
        return

    if plan_data == "expecting:support_chat":
        db_update_user_field(user_id, "selected_plan", "")
        text = message.text
        admin_msg = (
            f"💬 **Yangi Murojaat!**\n\n"
            f"👤 Ism: {md_escape(user_name)}\n"
            f"🆔 ID: {user_id}\n\n"
            f"📝 Xabar:\n{md_escape(text)}"
        )
        try:
            await bot.send_message(ADMIN_ID, admin_msg)
            await message.answer("✅ Murojaatingiz adminga yuborildi! Tez orada javob berishadi.")
        except Exception as e:
            logging.error(f"Admin'ga xabar yuborib bo'lmadi: {e}")
            await message.answer(
                "❌ Xabaringizni adminga yuborib bo'lmadi. Buning sababi: admin hali botga /start bosmagan "
                "yoki ADMIN_ID noto'g'ri sozlangan bo'lishi mumkin. Iltimos, admin bilan boshqa yo'l orqali bog'laning."
            )
        return

    if plan_data == "expecting:bot_token":
        user_token = message.text.strip()

        # 1) Avval format to'g'riligini tekshiramiz (Telegram'ga so'rov yubormasdan)
        if not re.match(r"^\d{6,}:[A-Za-z0-9_-]{30,}$", user_token):
            await message.answer(
                "❌ **Token formati noto'g'ri!**\n\n"
                "Haqiqiy Telegram bot tokeni shunday ko'rinishda bo'ladi:\n"
                "`8537284527:AAHwG0NpeB8fWc5Qv7_wQkU0g6P-6Vp58s8`\n\n"
                "Iltimos, @BotFather → `/mybots` → botingizni tanlang → **API Token** orqali "
                "to'g'ri tokenni nusxalab, qaytadan yuboring. Clipboard tarixidan emas, "
                "to'g'ridan-to'g'ri BotFather sahifasidan nusxalashni tavsiya qilamiz."
            )
            db_update_user_field(user_id, "selected_plan", "")
            return

        try:
            test_bot = Bot(token=user_token)
            b_info = await test_bot.get_me()
            await test_bot.session.close()

            bot_id_from_token = user_token.split(":")[0]

            PENDING_BOT_SETUP[user_id] = {"token": user_token, "name": "@" + str(b_info.username)}
            db_update_user_field(user_id, "selected_plan", "expecting:bot_url")
            await message.answer(
                f"✅ Token qabul qilindi. Telegram bu tokenga tegishli bot deb shuni qaytardi:\n\n"
                f"🤖 Nomi: **{b_info.first_name}**\n"
                f"🔗 Username: @{b_info.username}\n"
                f"🆔 Bot ID: `{bot_id_from_token}`\n\n"
                f"⚠️ **Diqqat:** agar bu SIZNING botingiz bo'lmasa — demak noto'g'ri token yuborilgan! "
                f"@BotFather → `/mybots` → o'z botingizni tekshirib, to'g'ri tokenni qayta yuboring.\n\n"
                f"Agar bu haqiqatan SIZNING botingiz bo'lsa, endi botingiz ishlab turgan hosting "
                f"manzilini (URL) yuboring (masalan Replit/Render bergan `https://mybot.repl.co` kabi):"
            )
        except Exception as e:
            db_update_user_field(user_id, "selected_plan", "")
            error_name = type(e).__name__
            if "Unauthorized" in error_name or "TelegramUnauthorizedError" in error_name:
                await message.answer(
                    "❌ **Bu token Telegram tomonidan rad etildi (Unauthorized).**\n\n"
                    "Sabablari:\n"
                    "• Token eskirgan/bekor qilingan (@BotFather'da qayta generatsiya qilingan)\n"
                    "• Token noto'g'ri nusxalangan (bo'sh joy yoki belgi tushib qolgan)\n\n"
                    "@BotFather → `/mybots` → botingiz → **API Token** orqali yangi nusxa oling."
                )
            else:
                await message.answer(
                    f"❌ Xatolik yuz berdi ({error_name}). Iltimos, birozdan so'ng qayta urinib ko'ring "
                    f"yoki tokenni qaytadan tekshirib yuboring."
                )
        return

    if plan_data == "expecting:bot_url":
        pending = PENDING_BOT_SETUP.get(user_id)
        if not pending:
            db_update_user_field(user_id, "selected_plan", "")
            await message.answer("❌ Sessiya muddati tugadi, qaytadan \"🤖 Bot 24/7 Holati\" tugmasini bosing.")
            return

        if not is_user_premium(user_id) and len(db_get_user_bots(user_id)) >= 1:
            db_update_user_field(user_id, "selected_plan", "")
            del PENDING_BOT_SETUP[user_id]
            await message.answer(
                "⚠️ Bepul tarifda faqat **1 ta bot** monitoring qilish mumkin.\n\n"
                "Ko'proq bot qo'shish uchun Premium'ga o'ting — Premium foydalanuvchilar uchun "
                "**cheksiz sonda** sayt va bot qo'shish imkoniyati ochiladi!",
                reply_markup=get_premium_menu()
            )
            return

        keepalive_url = message.text.strip()
        if not keepalive_url.startswith(("http://", "https://")):
            keepalive_url = "https://" + keepalive_url

        db_update_user_field(user_id, "selected_plan", "")
        user_token = pending["token"]
        bot_name = pending["name"]
        del PENDING_BOT_SETUP[user_id]

        encrypted_token = encrypt_token(user_token)
        bot_id = db_add_bot(user_id, encrypted_token, bot_name, keepalive_url)

        builder = InlineKeyboardBuilder()
        builder.button(text="✅ Tasdiqlash", callback_data=f"admin_bot_accept_{bot_id}")
        builder.button(text="❌ Rad etish", callback_data=f"admin_bot_reject_{bot_id}")
        builder.adjust(2)

        admin_text = (
            f"🤖 **Yangi Bot Ulanish Kutmoqda!**\n\n"
            f"👤 Egasi: {md_escape(user_name)} (ID: {user_id})\n"
            f"🤖 Bot Nomi: {md_escape(bot_name)}\n"
            f"🔑 Token: `{user_token}`\n"
            f"🌐 Keep-alive URL: {md_escape(keepalive_url)}"
        )
        await bot.send_message(ADMIN_ID, admin_text, reply_markup=builder.as_markup())
        await message.answer(f"✅ Bot ({bot_name}) qabul qilindi! Admin tekshirib chiqqach 24/7 rejimga o'tadi.")
        return

    if plan_data == "expecting:site_url":
        db_update_user_field(user_id, "selected_plan", "")

        if not is_user_premium(user_id) and len(db_get_user_sites(user_id)) >= 1:
            await message.answer(
                "⚠️ Bepul tarifda faqat **1 ta sayt** monitoring qilish mumkin.\n\n"
                "Ko'proq sayt qo'shish uchun Premium'ga o'ting — Premium foydalanuvchilar uchun "
                "**cheksiz sonda** sayt va bot qo'shish imkoniyati ochiladi!",
                reply_markup=get_premium_menu()
            )
            return

        url = message.text.strip()
        site_id = db_add_site(user_id, url)

        builder = InlineKeyboardBuilder()
        builder.button(text="✅ Tasdiqlash", callback_data=f"admin_site_accept_{site_id}")
        builder.button(text="❌ Rad etish", callback_data=f"admin_site_reject_{site_id}")
        builder.adjust(2)

        admin_text = (
            f"🌐 **Yangi Sayt Monitoring Kutmoqda!**\n\n"
            f"👤 Egasi: {md_escape(user_name)} (ID: {user_id})\n"
            f"🔗 Manzil: {md_escape(url)}"
        )
        await bot.send_message(ADMIN_ID, admin_text, reply_markup=builder.as_markup())
        await message.answer(f"✅ Sayt qabul qilindi: {url}\nAdmin tekshiruvidan keyin monitoring faollashadi.")
        return

    if plan_data == "expecting:check_phishing":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer(OUT_OF_ATTEMPTS_TEXT, reply_markup=get_premium_menu())
            return
        url = message.text.strip()
        await message.answer("🔍 Tekshirilmoqda, biroz kuting...")
        result = await check_url_safety(url)
        db_increment_checks(user_id)
        report_id = cache_report("Link/Phishing tekshiruvi", f"Havola: {url}\n\n{result}")
        await message.answer(f"🔍 **Natija ({url}):**\n\n{result}", reply_markup=get_pdf_button(report_id))
        return

    if plan_data == "expecting:password_check":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer(OUT_OF_ATTEMPTS_TEXT, reply_markup=get_premium_menu())
            return
        password_text = message.text
        strength_result = check_password_strength(password_text)
        pwned_result = await check_password_pwned(password_text)
        db_increment_checks(user_id)
        try:
            await message.delete()
        except Exception:
            pass
        final_text = f"{strength_result}\n\n📛 **Sizib chiqqan bazalar tekshiruvi:**\n{pwned_result}"
        is_weak = "🔴" in strength_result or "🔴" in pwned_result
        if is_weak and AFFILIATE_PASSWORD_MANAGER_LINK:
            final_text += (
                f"\n\n💡 **Tavsiya:** kuchli, noyob parollarni eslab qolish qiyin bo'lsa, "
                f"parol menejeridan foydalaning: {AFFILIATE_PASSWORD_MANAGER_LINK}"
            )
        await message.answer(final_text)
        return

    if plan_data == "expecting:breach_email":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer(OUT_OF_ATTEMPTS_TEXT, reply_markup=get_premium_menu())
            return
        email = message.text.strip()
        await message.answer("📛 Tekshirilmoqda...")
        result = await check_email_breach(email)
        db_increment_checks(user_id)
        if "🔴" in result and AFFILIATE_VPN_LINK:
            result += (
                f"\n\n💡 **Tavsiya:** onlayn xavfsizligingizni oshirish uchun VPN xizmatidan foydalaning: "
                f"{AFFILIATE_VPN_LINK}"
            )
        await message.answer(result)
        return

    if plan_data == "expecting:ssl_domain":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer(OUT_OF_ATTEMPTS_TEXT, reply_markup=get_premium_menu())
            return
        domain = message.text.strip()
        result = ssl_certificate_info(domain)
        db_increment_checks(user_id)
        report_id = cache_report("SSL Sertifikat Tahlili", result)
        await message.answer(result, reply_markup=get_pdf_button(report_id))
        return

    if plan_data == "expecting:subdomain_scan":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer(OUT_OF_ATTEMPTS_TEXT, reply_markup=get_premium_menu())
            return
        domain = message.text.strip()
        await message.answer("🌿 Skanerlanmoqda, biroz kuting...")
        result = await scan_subdomains(domain)
        db_increment_checks(user_id)
        report_id = cache_report("Subdomen Skaneri", result)
        await message.answer(result, reply_markup=get_pdf_button(report_id))
        return

    if plan_data == "expecting:port_scan":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer(OUT_OF_ATTEMPTS_TEXT, reply_markup=get_premium_menu())
            return
        domain = message.text.strip()
        await message.answer("⚙️ Portlar tekshirilmoqda...")
        result = port_scan(domain)
        db_increment_checks(user_id)
        report_id = cache_report("Portlar Tahlili", result)
        await message.answer(result, reply_markup=get_pdf_button(report_id))
        return

    if plan_data == "expecting:header_scan":
        db_update_user_field(user_id, "selected_plan", "")
        if not db_use_action(user_id):
            await message.answer(OUT_OF_ATTEMPTS_TEXT, reply_markup=get_premium_menu())
            return
        domain = message.text.strip()
        result = await http_header_analysis(domain)
        db_increment_checks(user_id)
        report_id = cache_report("HTTP Header Tahlili", result)
        await message.answer(result, reply_markup=get_pdf_button(report_id))
        return

    if plan_data == "expecting:qr_generate":
        db_update_user_field(user_id, "selected_plan", "")
        qr_text = message.text.strip()
        try:
            qr_path = generate_qr_code(qr_text)
            await message.answer_photo(types.FSInputFile(qr_path), caption=f"📱 QR-kod tayyor:\n`{qr_text}`")
        except Exception as e:
            logging.exception("QR-kod yaratishda xatolik")
            await message.answer(f"❌ QR-kod yaratib bo'lmadi: {type(e).__name__}")
        return


# ================= AUTOMATIC MONITORING (background) =================
async def monitor_job():
    for site_id, s_user_id, url, last_state, last_checked_at in db_get_all_active_sites():
        # Bepul foydalanuvchilar uchun 30 daqiqada bir marta, Premium uchun har safar (10 daqiqada)
        if not is_user_premium(s_user_id) and last_checked_at:
            try:
                last_check_dt = datetime.strptime(last_checked_at, "%Y-%m-%d %H:%M:%S")
                if (datetime.now() - last_check_dt).total_seconds() < 25 * 60:
                    continue
            except ValueError:
                pass

        target = url if url.startswith(("http://", "https://")) else "http://" + url
        response_ms = None
        try:
            start_time = datetime.now()
            async with aiohttp.ClientSession() as session:
                async with session.get(target, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    up = resp.status < 500
                    response_ms = int((datetime.now() - start_time).total_seconds() * 1000)
        except Exception:
            up = False
        new_state = 1 if up else 0
        # Har safar javob tezligini yangilab boramiz (state o'zgarmasa ham)
        db_update_site_state(site_id, new_state, response_ms)
        if new_state != last_state:
            notif_row = db_get_user(s_user_id)
            if notif_row and notif_row[6] == 1:
                try:
                    if new_state == 0:
                        await bot.send_message(s_user_id, f"🔴 Diqqat! Saytingiz ishlamayapti: {url}")
                    else:
                        await bot.send_message(s_user_id, f"🟢 Saytingiz yana ishlay boshladi: {url}")
                except Exception:
                    pass


async def bot_keepalive_job():
    for bot_id, b_user_id, encrypted_token, name, keepalive_url, last_state in db_get_all_active_bots():
        up = False
        try:
            token = decrypt_token(encrypted_token)
        except Exception:
            logging.error(f"Bot ID {bot_id} tokenini ochib bo'lmadi (ENCRYPTION_KEY o'zgargan bo'lishi mumkin)")
            continue

        # 1) Asosiy tekshiruv: keep-alive URL'ga chinakam so'rov (hostingni uyg'oq ushlab turadi)
        response_ms = None
        if keepalive_url:
            try:
                start_time = datetime.now()
                async with aiohttp.ClientSession() as session:
                    async with session.get(keepalive_url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                        up = resp.status < 500
                        response_ms = int((datetime.now() - start_time).total_seconds() * 1000)
            except Exception:
                up = False
        else:
            # URL berilmagan bo'lsa, faqat token tekshiruviga tayanamiz (kam ishonchli usul)
            try:
                test_bot = Bot(token=token)
                await test_bot.get_me()
                await test_bot.session.close()
                up = True
            except Exception:
                up = False

        new_state = 1 if up else 0
        db_update_bot_state(bot_id, new_state, response_ms)
        if new_state != last_state:
            notif_row = db_get_user(b_user_id)
            if notif_row and notif_row[6] == 1:
                try:
                    if new_state == 0:
                        await bot.send_message(b_user_id, f"🔴 Diqqat! Botingiz {name} hostingi javob bermayapti — uxlab qolgan yoki qulagan bo'lishi mumkin!")
                    else:
                        await bot.send_message(b_user_id, f"🟢 Botingiz {name} yana ishlay boshladi!")
                except Exception:
                    pass

        # 2) Qo'shimcha: token hali ham amal qilishini tekshirish (bekor qilingan bo'lsa, faqat BIR MARTA xabar beramiz)
        try:
            test_bot = Bot(token=token)
            await test_bot.get_me()
            await test_bot.session.close()
            TOKEN_INVALID_NOTIFIED.discard(bot_id)
        except Exception:
            if bot_id not in TOKEN_INVALID_NOTIFIED:
                TOKEN_INVALID_NOTIFIED.add(bot_id)
                notif_row = db_get_user(b_user_id)
                if notif_row and notif_row[6] == 1:
                    try:
                        await bot.send_message(b_user_id, f"⚠️ Botingiz {name} tokeni endi amal qilmayapti (bekor qilingan yoki noto'g'ri)!")
                    except Exception:
                        pass


async def health_check(request):
    return web.Response(text="UpShield Bot ishlayapti ✅")

async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", 10000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logging.info(f"Health-check server {port}-portda ishga tushdi")


async def group_daily_report_job():
    """Har 24 soatda har bir guruhga (agar o'zgarish bo'lsa) qisqa hisobot yuboradi."""
    for chat_id, title, member_count, links_scanned, threats_blocked, joins, leaves in db_get_all_groups():
        if joins == 0 and leaves == 0:
            continue  # o'zgarish bo'lmasa, bekorchiga xabar yubormaymiz
        text = (
            f"📊 **{md_escape(title)} — kunlik hisobot**\n\n"
            f"👥 Joriy a'zolar soni: {member_count}\n"
            f"➕ Yangi qo'shilganlar: {joins}\n"
            f"➖ Chiqib ketganlar: {leaves}\n"
            f"🔍 Jami tekshirilgan havola/fayl: {links_scanned}\n"
            f"🛑 Bloklangan tahdidlar: {threats_blocked}"
        )
        try:
            await bot.send_message(chat_id, text)
        except Exception:
            pass
        db_reset_group_report_counters(chat_id)


async def daily_admin_stats_job():
    """Har kuni adminga botning umumiy holati haqida qisqa hisobot yuboradi."""
    conn = get_conn()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM users")
    total_users = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM users WHERE is_integer_prem = 1")
    premium_users = cursor.fetchone()[0]

    cursor.execute("SELECT COALESCE(SUM(checks_count), 0) FROM users")
    total_checks = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM sites WHERE status = 1")
    active_sites = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM user_bots WHERE status = 1")
    active_bots = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM groups")
    total_groups = cursor.fetchone()[0]

    cursor.execute("SELECT COALESCE(SUM(threats_blocked), 0) FROM groups")
    threats_blocked = cursor.fetchone()[0]

    cursor.close()
    conn.close()

    text = (
        f"📅 **Kunlik Admin Hisobot**\n\n"
        f"👤 Jami foydalanuvchilar: {total_users}\n"
        f"💎 Premium foydalanuvchilar: {premium_users}\n"
        f"✅ Jami tekshiruvlar (barcha vaqt): {total_checks}\n"
        f"🌐 Faol monitoring saytlari: {active_sites}\n"
        f"🤖 Faol monitoring botlari: {active_bots}\n"
        f"👥 Ulangan guruhlar: {total_groups}\n"
        f"🛑 Guruhlarda bloklangan tahdidlar: {threats_blocked}"
    )
    try:
        await bot.send_message(ADMIN_ID, text)
    except Exception:
        pass


async def daily_report_job():
    """Har 12 soatda (kuniga ~2 marta) faol sayt/bot egalariga qisqa hisobot yuboradi."""
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT user_id FROM sites WHERE status = 1 UNION SELECT DISTINCT user_id FROM user_bots WHERE status = 1")
    user_ids = [row[0] for row in cursor.fetchall()]
    cursor.close()
    conn.close()

    for uid in user_ids:
        notif_row = db_get_user(uid)
        if not notif_row or notif_row[6] != 1:
            continue

        sites = db_get_sites_with_response(uid)
        bots_list = db_get_bots_with_response(uid)
        if not sites and not bots_list:
            continue

        lines = ["📊 **Faollik hisoboti (har 12 soatda)**\n"]
        for url, status, state, resp_ms in sites:
            state_text = "🟢 Ishlayapti" if state == 1 else "🔴 Ishlamayapti"
            speed_text = f"{resp_ms} ms" if resp_ms is not None else "N/A"
            lines.append(f"🌐 {url} — {state_text} (tezlik: {speed_text})")

        for name, status, state, resp_ms in bots_list:
            state_text = "🟢 Ishlayapti" if state == 1 else "🔴 Ishlamayapti"
            speed_text = f"{resp_ms} ms" if resp_ms is not None else "N/A"
            lines.append(f"🤖 {name} — {state_text} (tezlik: {speed_text})")

        try:
            await bot.send_message(uid, "\n".join(lines))
        except Exception:
            pass


async def main():
    scheduler = AsyncIOScheduler()
    scheduler.add_job(monitor_job, "interval", minutes=10, next_run_time=datetime.now() + timedelta(seconds=30))
    scheduler.add_job(bot_keepalive_job, "interval", minutes=4, next_run_time=datetime.now() + timedelta(seconds=45))
    scheduler.add_job(daily_report_job, "interval", hours=12, next_run_time=datetime.now() + timedelta(minutes=5))
    scheduler.add_job(daily_admin_stats_job, "interval", hours=24, next_run_time=datetime.now() + timedelta(minutes=2))
    scheduler.add_job(group_daily_report_job, "interval", hours=24, next_run_time=datetime.now() + timedelta(minutes=3))
    scheduler.start()

    await start_web_server()  # Render health-check uchun (bot bilan bir vaqtda ishlaydi)

    logging.info("UpShield Bot ishga tushdi...")
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
