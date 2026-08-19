# ===================================================================
# PREMIUM CC SHOP BOT – Multi‑Chain Deposit (USDT, BTC, LTC, TON)
# by Just-Lisa – Deploy on Render.com
# ===================================================================

import os
import logging
import sqlite3
import json
import re
import requests
import time
import random
import string
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

# ========== CONFIG (from environment) ==========
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = [int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()]
REQUIRED_CHANNEL = "@xGNIDRAC"

# ---------- WALLET ADDRESSES ----------
WALLETS = {
    "BTC": os.getenv("BTC_WALLET", "bc1qdy496jcz6hdqrypevn4mqdttpartvnptl4l2ej"),
    "LTC": os.getenv("LTC_WALLET", "ltc1qq68xauyrgt6p8wfu2ympf83l9eu6sfp6ej50vx"),
    "TRX": os.getenv("TRX_WALLET", "TRXTTJkhvcdSoKtHCnzaQa8ZYqwA2egQsSLPjE"),   # USDT (TRC20)
    "ETH": os.getenv("ETH_WALLET", "0x8F4EfD2e3F75a0272E5ea97A56E85185131A6F37"), # USDT (ERC20)
    "BNB": os.getenv("BNB_WALLET", "0x8F4EfD2e3F75a0272E5ea97A56E85185131A6F37"), # USDT (BEP20)
    "TON": os.getenv("TON_WALLET", "UQChaS9cAUrEexd3C6pSp_asyf4hRsueVNqeT60GbKQtGnsz"),
}

# API keys (optional but recommended for higher limits)
TRONGRID_API_KEY = os.getenv("TRONGRID_API_KEY", "")
ETHERSCAN_API_KEY = os.getenv("ETHERSCAN_API_KEY", "")
BLOCKCHAIR_API_KEY = os.getenv("BLOCKCHAIR_API_KEY", "")
TONCENTER_API_KEY = os.getenv("TONCENTER_API_KEY", "")

# ---------- PRICES (in points = 1 USD) ----------
PRICES = {
    "dump_hq": 10,
    "dump_uhq": 15,
    "dump_random": 5,
    "cc_high": 3,
    "cc_low": 2,
    "cc_approved": 1,
}
REFERRAL_THRESHOLD = 10   # 10 referrals = 1 point

# ---------- EMOJI MAP ----------
EMOJI = {
    "heart": "❤️", "flower": "🌸", "skull": "💀", "star": "⭐",
    "check": "✅", "globe": "🌐", "rose": "🌹", "fire": "🔥",
    "diamond": "💎", "money": "💰", "profile": "👤", "back": "⬅",
    "warning": "⚠️", "info": "ℹ️", "success": "✅", "error": "❌",
    "dumps": "💳", "ccs": "💎", "specifics": "📦", "request": "📩",
    "refer": "🔗", "deposit": "💰", "admin": "🔐", "stats": "📊",
    "broadcast": "📢", "addpoints": "➕", "addspecific": "📦"
}

# ========== DATABASE ==========
DB_PATH = "data/shop.db"
os.makedirs("data", exist_ok=True)

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        balance REAL DEFAULT 0,
        ref_code TEXT UNIQUE,
        referred_by INTEGER,
        join_date TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        txid TEXT UNIQUE,
        amount REAL,
        currency TEXT,
        status TEXT,
        timestamp TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS specifics (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        button_name TEXT UNIQUE,
        cost REAL,
        content TEXT,
        is_file BOOLEAN
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS referrals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        referrer_id INTEGER,
        referee_id INTEGER,
        timestamp TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        request_text TEXT,
        status TEXT DEFAULT 'pending',
        timestamp TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS pending_deposits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        txid TEXT UNIQUE,
        amount REAL,
        currency TEXT,
        status TEXT DEFAULT 'pending',
        timestamp TEXT
    )''')
    conn.commit()
    conn.close()
    logging.info("Database initialized.")

# ---------- DB HELPERS ----------
def get_user(user_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    conn.close()
    return row

def create_user(user_id, username, ref_code=None):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    if get_user(user_id):
        conn.close()
        return False
    code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    while True:
        c.execute("SELECT 1 FROM users WHERE ref_code = ?", (code,))
        if not c.fetchone():
            break
        code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    referrer_id = None
    if ref_code:
        c.execute("SELECT user_id FROM users WHERE ref_code = ?", (ref_code,))
        row = c.fetchone()
        if row:
            referrer_id = row[0]
            c.execute("INSERT INTO referrals (referrer_id, referee_id, timestamp) VALUES (?, ?, ?)",
                      (referrer_id, user_id, datetime.now().isoformat()))
            c.execute("SELECT COUNT(*) FROM referrals WHERE referrer_id = ?", (referrer_id,))
            count = c.fetchone()[0]
            if count % REFERRAL_THRESHOLD == 0:
                c.execute("UPDATE users SET balance = balance + 1 WHERE user_id = ?", (referrer_id,))
    c.execute("INSERT INTO users (user_id, username, ref_code, referred_by, join_date) VALUES (?, ?, ?, ?, ?)",
              (user_id, username, code, referrer_id, datetime.now().isoformat()))
    conn.commit()
    conn.close()
    return True

def update_balance(user_id, amount):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
    conn.commit()
    conn.close()

def get_balance(user_id):
    row = get_user(user_id)
    return row[2] if row else 0.0

def add_transaction(user_id, txid, amount, currency, status):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT INTO transactions (user_id, txid, amount, currency, status, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
              (user_id, txid, amount, currency, status, datetime.now().isoformat()))
    conn.commit()
    conn.close()

# ========== CHANNEL VERIFICATION ==========
async def is_member(user_id, context):
    try:
        member = await context.bot.get_chat_member(REQUIRED_CHANNEL, user_id)
        return member.status in ["member", "administrator", "creator"]
    except:
        return False

# ========== CRYPTO VERIFICATION FUNCTIONS ==========
def get_usd_price(symbol):
    """Get current USD price for a crypto symbol."""
    try:
        url = f"https://api.coingecko.com/api/v3/simple/price?ids={symbol}&vs_currencies=usd"
        resp = requests.get(url, timeout=10)
        data = resp.json()
        return data.get(symbol, {}).get("usd", 0)
    except:
        return 0

def check_btc(txid, wallet):
    try:
        url = f"https://blockchain.info/rawtx/{txid}?format=json"
        resp = requests.get(url, timeout=15)
        data = resp.json()
        total = 0
        for out in data.get("out", []):
            if out.get("addr") == wallet:
                total += out.get("value", 0) / 1e8
        if total > 0:
            confirmations = 1 if data.get("block_height") else 0
            return {"received": total, "confirmations": confirmations}
        return None
    except:
        return None

def check_ltc(txid, wallet):
    try:
        url = f"https://api.blockchair.com/litecoin/dashboards/transaction/{txid}"
        resp = requests.get(url, timeout=15)
        data = resp.json()
        tx_data = data.get("data", {}).get(txid, {})
        outputs = tx_data.get("outputs", [])
        total = 0
        for out in outputs:
            if out.get("recipient") == wallet:
                total += out.get("value", 0) / 1e8
        if total > 0:
            return {"received": total, "confirmations": tx_data.get("confirmations", 0)}
        return None
    except:
        return None

def check_trc20_usdt(txid, wallet):
    """Check TRC20 USDT transfer to our wallet."""
    try:
        url = f"https://api.trongrid.io/v1/transactions/{txid}/trc20transfers"
        headers = {}
        if TRONGRID_API_KEY:
            headers["TRON-PRO-API-KEY"] = TRONGRID_API_KEY
        resp = requests.get(url, headers=headers, timeout=15)
        data = resp.json()
        if "data" in data:
            for transfer in data["data"]:
                if transfer.get("to") == wallet and transfer.get("token_info", {}).get("symbol") == "USDT":
                    amount = int(transfer.get("value", 0)) / 1e6
                    return {"received": amount, "confirmations": 1}
        return None
    except:
        return None

def check_erc20_usdt(txid, wallet, chain="eth"):
    """Check ERC20/BEP20 USDT transfer to our wallet."""
    if chain == "eth":
        api_url = "https://api.etherscan.io/api"
        usdt_contract = "0xdAC17F958D2ee523a2206206994597C13D831ec7"
    else:  # BSC
        api_url = "https://api.bscscan.com/api"
        usdt_contract = "0x55d398326f99059fF775485246999027B3197955"
    try:
        params = {
            "module": "account",
            "action": "tokentx",
            "contractaddress": usdt_contract,
            "address": wallet,
            "page": 1,
            "offset": 100,
            "sort": "desc",
            "apikey": ETHERSCAN_API_KEY
        }
        resp = requests.get(api_url, params=params, timeout=15)
        data = resp.json()
        if data.get("status") != "1":
            return None
        for tx in data.get("result", []):
            if tx.get("hash") == txid:
                value = int(tx.get("value")) / 1e18
                return {"received": value, "confirmations": 1}
        return None
    except:
        return None

def check_ton(txid, wallet):
    try:
        url = f"https://toncenter.com/api/v2/getTransaction?hash={txid}"
        if TONCENTER_API_KEY:
            url += f"&api_key={TONCENTER_API_KEY}"
        resp = requests.get(url, timeout=15)
        data = resp.json()
        if data.get("ok"):
            tx = data.get("result")
            dest = tx.get("out_msgs", [{}])[0].get("dest", "")
            if dest == wallet:
                amount = int(tx.get("out_msgs", [{}])[0].get("value", 0)) / 1e9
                return {"received": amount, "confirmations": 1}
        return None
    except:
        return None

# Map currency -> check function
CHECK_FUNCTIONS = {
    "BTC": check_btc,
    "LTC": check_ltc,
    "TRX": check_trc20_usdt,      # USDT on TRC20
    "ETH": lambda txid, wallet: check_erc20_usdt(txid, wallet, "eth"),
    "BNB": lambda txid, wallet: check_erc20_usdt(txid, wallet, "bsc"),
    "TON": check_ton,
}

async def verify_deposit(txid, currency, user_id):
    wallet = WALLETS.get(currency)
    if not wallet:
        return False, f"Wallet for {currency} not configured."
    check_func = CHECK_FUNCTIONS.get(currency)
    if not check_func:
        return False, f"Unsupported currency: {currency}."
    result = check_func(txid, wallet)
    if not result:
        return False, "Transaction not found or doesn't send to our wallet."
    amount_received = result["received"]
    # For USDT on TRX/ETH/BNB, assume 1 USDT = 1 USD
    if currency in ["TRX", "ETH", "BNB"]:
        amount_usd = amount_received
    else:
        symbol_map = {"BTC": "bitcoin", "LTC": "litecoin", "TON": "the-open-network"}
        price = get_usd_price(symbol_map.get(currency, ""))
        if price == 0:
            return False, "Could not fetch current USD price."
        amount_usd = amount_received * price
    if amount_usd < 1:
        return False, f"Minimum deposit is 1 USD. You sent {amount_usd:.2f} USD."
    # Credit user
    update_balance(user_id, amount_usd)
    add_transaction(user_id, txid, amount_usd, currency, "completed")
    # Notify admins
    for admin_id in ADMIN_IDS:
        try:
            await context.bot.send_message(admin_id, f"💰 Deposit: User {user_id} deposited {amount_usd:.2f} USD via {currency} (TXID: {txid})")
        except:
            pass
    return True, f"Deposit of {amount_usd:.2f} USD (≈{amount_received:.8f} {currency}) credited."

# ========== TELEGRAM HANDLERS ==========
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_id = user.id
    username = user.username or user.first_name
    if not get_user(user_id):
        ref_code = None
        if context.args and context.args[0].startswith("ref_"):
            ref_code = context.args[0][4:]
        create_user(user_id, username, ref_code)
    await update.message.reply_text(
        f"{EMOJI['fire']} **Welcome to the Underground Bazaar**\n"
        f"Join {REQUIRED_CHANNEL} and use /menu.\n"
        f"All prices in **points** (1 point = 1 USD).",
        parse_mode="Markdown"
    )

async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not await is_member(user_id, context):
        await update.message.reply_text(f"❌ You must join {REQUIRED_CHANNEL} first.")
        return
    keyboard = [
        [InlineKeyboardButton(f"{EMOJI['dumps']} Dumps", callback_data="menu_dumps"),
         InlineKeyboardButton(f"{EMOJI['ccs']} CCS", callback_data="menu_ccs")],
        [InlineKeyboardButton(f"{EMOJI['specifics']} Specifics", callback_data="menu_specifics"),
         InlineKeyboardButton(f"{EMOJI['request']} Request", callback_data="menu_request")],
        [InlineKeyboardButton(f"{EMOJI['refer']} Refer", callback_data="menu_refer"),
         InlineKeyboardButton(f"{EMOJI['deposit']} Deposit", callback_data="menu_deposit")],
        [InlineKeyboardButton(f"{EMOJI['profile']} My Profile", callback_data="menu_profile")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        f"{EMOJI['fire']} **Main Menu**",
        reply_markup=reply_markup,
        parse_mode="Markdown"
    )

# ---------- CALLBACK HANDLER ----------
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data = query.data

    if not await is_member(user_id, context):
        await query.edit_message_text(f"❌ Join {REQUIRED_CHANNEL} first.")
        return

    # ---------- DUMPS ----------
    if data == "menu_dumps":
        keyboard = [
            [InlineKeyboardButton(f"HQ Dumps ({PRICES['dump_hq']} pts)", callback_data="dump_hq")],
            [InlineKeyboardButton(f"UHQ Dumps ({PRICES['dump_uhq']} pts)", callback_data="dump_uhq")],
            [InlineKeyboardButton(f"Random Dumps ({PRICES['dump_random']} pts)", callback_data="dump_random")],
            [InlineKeyboardButton(f"{EMOJI['back']} Back", callback_data="back_main")]
        ]
        await query.edit_message_text(
            f"{EMOJI['dumps']} **Dumps Section**",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )
        return

    if data.startswith("dump_"):
        cost = PRICES[data]
        if get_balance(user_id) < cost:
            await query.edit_message_text(f"❌ Insufficient balance. Need {cost} points.")
            return
        update_balance(user_id, -cost)
        dump = f"4111 1111 1111 1111\nExp: {random.randint(1,12):02d}/{random.randint(24,28)}\nCVV: {random.randint(100,999)}\nBIN: {random.randint(400000, 499999)}"
        await query.edit_message_text(
            f"{EMOJI['success']} **Dump Delivered**\n\n`{dump}`",
            parse_mode="Markdown"
        )
        add_transaction(user_id, f"dump_{data}_{int(time.time())}", cost, "DUMP", "completed")
        # Log to admins
        for admin in ADMIN_IDS:
            await context.bot.send_message(admin, f"🧾 User {user_id} bought {data} for {cost} pts.")
        return

    # ---------- CCS ----------
    if data == "menu_ccs":
        keyboard = [
            [InlineKeyboardButton(f"High Charged ({PRICES['cc_high']} pts)", callback_data="cc_high")],
            [InlineKeyboardButton(f"Low Charged ({PRICES['cc_low']} pts)", callback_data="cc_low")],
            [InlineKeyboardButton(f"Approved ({PRICES['cc_approved']} pts)", callback_data="cc_approved")],
            [InlineKeyboardButton(f"{EMOJI['back']} Back", callback_data="back_main")]
        ]
        await query.edit_message_text(
            f"{EMOJI['ccs']} **CC Section**",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )
        return

    if data.startswith("cc_"):
        cost = PRICES[data]
        if get_balance(user_id) < cost:
            await query.edit_message_text(f"❌ Need {cost} points.")
            return
        update_balance(user_id, -cost)
        cc = f"{random.randint(400000, 499999)} {random.randint(1000, 9999)} {random.randint(1000, 9999)} {random.randint(1000, 9999)}"
        await query.edit_message_text(
            f"{EMOJI['success']} **CC Delivered**\n\n`{cc}\nExp: {random.randint(1,12):02d}/{random.randint(24,28)}\nCVV: {random.randint(100,999)}`",
            parse_mode="Markdown"
        )
        add_transaction(user_id, f"cc_{data}_{int(time.time())}", cost, "CC", "completed")
        for admin in ADMIN_IDS:
            await context.bot.send_message(admin, f"🧾 User {user_id} bought {data} for {cost} pts.")
        return

    # ---------- SPECIFICS ----------
    if data == "menu_specifics":
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT button_name, cost FROM specifics")
        rows = c.fetchall()
        conn.close()
        if not rows:
            await query.edit_message_text("📦 No specifics available.")
            return
        keyboard = []
        for name, cost in rows:
            keyboard.append([InlineKeyboardButton(f"{name} ({cost} pts)", callback_data=f"spec_{name}")])
        keyboard.append([InlineKeyboardButton(f"{EMOJI['back']} Back", callback_data="back_main")])
        await query.edit_message_text(
            f"{EMOJI['specifics']} **Specifics**",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )
        return

    if data.startswith("spec_"):
        name = data[5:]
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT cost, content, is_file FROM specifics WHERE button_name = ?", (name,))
        row = c.fetchone()
        conn.close()
        if not row:
            await query.edit_message_text("❌ Specific not found.")
            return
        cost, content, is_file = row
        if get_balance(user_id) < cost:
            await query.edit_message_text(f"❌ Need {cost} points.")
            return
        update_balance(user_id, -cost)
        if is_file:
            await query.edit_message_text("📎 Sending file...")
            await context.bot.send_document(chat_id=user_id, document=content)
        else:
            await query.edit_message_text(f"**{name}**\n\n{content}", parse_mode="Markdown")
        add_transaction(user_id, f"spec_{name}_{int(time.time())}", cost, "SPECIFIC", "completed")
        for admin in ADMIN_IDS:
            await context.bot.send_message(admin, f"🧾 User {user_id} bought specific '{name}' for {cost} pts.")
        return

    # ---------- REQUEST ----------
    if data == "menu_request":
        context.user_data['request_state'] = 'waiting_for_request'
        await query.edit_message_text(
            f"{EMOJI['request']} **Request a BIN/Bank**\n"
            "Send me the exact BIN or bank name.\n"
            "Admins will review and notify you.\n\n"
            "_Type your request now._",
            parse_mode="Markdown"
        )
        return

    # ---------- REFER ----------
    if data == "menu_refer":
        user = get_user(user_id)
        if not user:
            await query.edit_message_text("Please /start first.")
            return
        ref_code = user[3]
        bot_username = (await context.bot.get_me()).username
        link = f"https://t.me/{bot_username}?start=ref_{ref_code}"
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM referrals WHERE referrer_id = ?", (user_id,))
        count = c.fetchone()[0]
        conn.close()
        await query.edit_message_text(
            f"{EMOJI['refer']} **Referral Link**\n\n`{link}`\n\n"
            f"Referrals: {count}\n"
            f"Next point at {REFERRAL_THRESHOLD - (count % REFERRAL_THRESHOLD)} more.",
            parse_mode="Markdown"
        )
        return

    # ---------- DEPOSIT ----------
    if data == "menu_deposit":
        keyboard = [
            [InlineKeyboardButton("BTC", callback_data="dep_btc"),
             InlineKeyboardButton("LTC", callback_data="dep_ltc")],
            [InlineKeyboardButton("USDT (TRC20)", callback_data="dep_trx"),
             InlineKeyboardButton("USDT (ERC20)", callback_data="dep_eth")],
            [InlineKeyboardButton("USDT (BEP20)", callback_data="dep_bnb"),
             InlineKeyboardButton("TON", callback_data="dep_ton")],
            [InlineKeyboardButton(f"{EMOJI['back']} Back", callback_data="back_main")]
        ]
        await query.edit_message_text(
            f"{EMOJI['deposit']} **Select Currency**",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )
        return

    if data.startswith("dep_"):
        currency = data[4:].upper()
        wallet = WALLETS.get(currency)
        if not wallet:
            await query.edit_message_text(f"❌ Wallet for {currency} not configured.")
            return
        await query.edit_message_text(
            f"💵 **Deposit {currency}**\n\n"
            f"Send **{currency}** (USDT tokens if applicable) to this address:\n`{wallet}`\n\n"
            f"After sending, use `/check {currency} <TXID>` to verify and credit your balance.\n"
            f"Minimum deposit: **1 USD** equivalent.\n\n"
            f"_Example: `/check LTC abc123...`_",
            parse_mode="Markdown"
        )
        return

    # ---------- PROFILE ----------
    if data == "menu_profile":
        user = get_user(user_id)
        if not user:
            await query.edit_message_text("Please /start first.")
            return
        bal = user[2]
        ref_code = user[3]
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM referrals WHERE referrer_id = ?", (user_id,))
        ref_count = c.fetchone()[0]
        conn.close()
        await query.edit_message_text(
            f"{EMOJI['profile']} **Your Profile**\n\n"
            f"User ID: `{user_id}`\n"
            f"Balance: **{bal:.2f}** points\n"
            f"Referrals: {ref_count}\n"
            f"Referral Code: `{ref_code}`",
            parse_mode="Markdown"
        )
        return

    # ---------- BACK ----------
    if data == "back_main":
        await menu(update, context)
        return

# ========== DEPOSIT CHECK COMMAND ==========
async def check_deposit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    args = context.args
    if len(args) < 2:
        await update.message.reply_text("Usage: /check <CURRENCY> <TXID>\nExample: /check LTC abc123...")
        return
    currency = args[0].upper()
    txid = args[1].strip()
    if currency not in WALLETS:
        await update.message.reply_text(f"Unsupported currency. Choose from: {', '.join(WALLETS.keys())}")
        return
    # Check if already processed
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT 1 FROM transactions WHERE txid = ? AND status='completed'", (txid,))
    if c.fetchone():
        conn.close()
        await update.message.reply_text("✅ This transaction has already been credited.")
        return
    conn.close()
    # Verify
    success, msg = await verify_deposit(txid, currency, user_id, context)
    if success:
        await update.message.reply_text(f"{EMOJI['success']} {msg}")
    else:
        await update.message.reply_text(f"{EMOJI['error']} {msg}")

# ========== REQUEST HANDLER (user text) ==========
async def user_request_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get('request_state') != 'waiting_for_request':
        return
    text = update.message.text
    if not text:
        await update.message.reply_text("Please send text request.")
        return
    user_id = update.effective_user.id
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT INTO requests (user_id, request_text, status, timestamp) VALUES (?, ?, ?, ?)",
              (user_id, text, 'pending', datetime.now().isoformat()))
    conn.commit()
    conn.close()
    await update.message.reply_text("✅ Request sent to admin.")
    context.user_data['request_state'] = None
    for admin in ADMIN_IDS:
        await context.bot.send_message(admin, f"📨 New request from {user_id}:\n\n{text}")

# ========== ADMIN COMMANDS ==========
async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("⛔ Access denied.")
        return
    keyboard = [
        [InlineKeyboardButton(f"{EMOJI['stats']} Stats", callback_data="admin_stats")],
        [InlineKeyboardButton(f"{EMOJI['broadcast']} Broadcast", callback_data="admin_broadcast")],
        [InlineKeyboardButton(f"{EMOJI['addpoints']} Add Points", callback_data="admin_addpoints")],
        [InlineKeyboardButton(f"{EMOJI['addspecific']} Add Specific", callback_data="admin_addspecific")],
        [InlineKeyboardButton("📨 Requests", callback_data="admin_requests")]
    ]
    await update.message.reply_text(
        f"{EMOJI['admin']} **Admin Panel**",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown"
    )

async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    if user_id not in ADMIN_IDS:
        await query.edit_message_text("⛔ Access denied.")
        return
    data = query.data

    if data == "admin_stats":
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM users")
        users = c.fetchone()[0]
        c.execute("SELECT SUM(balance) FROM users")
        total_bal = c.fetchone()[0] or 0
        c.execute("SELECT COUNT(*) FROM transactions WHERE status='completed'")
        tx_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM pending_deposits WHERE status='pending'")
        pending = c.fetchone()[0]
        conn.close()
        await query.edit_message_text(
            f"📊 **Stats**\n👥 Users: {users}\n💰 Total balance: {total_bal:.2f}\n💳 Tx: {tx_count}\n⏳ Pending deposits: {pending}"
        )
        return

    if data == "admin_broadcast":
        context.user_data['admin_state'] = 'broadcast'
        await query.edit_message_text("Send the message to broadcast (text, photo, video). Type 'cancel' to abort.")
        return

    if data == "admin_addpoints":
        context.user_data['admin_state'] = 'addpoints'
        await query.edit_message_text("Send `/add <user_id> <amount>`")
        return

    if data == "admin_addspecific":
        context.user_data['admin_state'] = 'addspecific_name'
        await query.edit_message_text("Send the button name (e.g., 'Visa Gold').")
        return

    if data == "admin_requests":
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT id, user_id, request_text, timestamp FROM requests WHERE status='pending'")
        rows = c.fetchall()
        conn.close()
        if not rows:
            await query.edit_message_text("No pending requests.")
            return
        for req_id, uid, text, ts in rows:
            keyboard = [
                [InlineKeyboardButton("✅ Approve", callback_data=f"req_approve_{req_id}"),
                 InlineKeyboardButton("❌ Reject", callback_data=f"req_reject_{req_id}")]
            ]
            await query.message.reply_text(
                f"Request #{req_id} from {uid}:\n{text}\nTime: {ts}",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        await query.edit_message_text("Requests displayed above.")
        return

    if data.startswith("req_approve_"):
        req_id = int(data.split("_")[2])
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT user_id FROM requests WHERE id = ?", (req_id,))
        row = c.fetchone()
        if row:
            uid = row[0]
            c.execute("UPDATE requests SET status='approved' WHERE id = ?", (req_id,))
            conn.commit()
            await context.bot.send_message(uid, "✅ Your request has been approved.")
        conn.close()
        await query.edit_message_text("✅ Approved.")
        return

    if data.startswith("req_reject_"):
        req_id = int(data.split("_")[2])
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT user_id FROM requests WHERE id = ?", (req_id,))
        row = c.fetchone()
        if row:
            uid = row[0]
            c.execute("UPDATE requests SET status='rejected' WHERE id = ?", (req_id,))
            conn.commit()
            await context.bot.send_message(uid, "❌ Your request was rejected.")
        conn.close()
        await query.edit_message_text("❌ Rejected.")
        return

# ========== ADMIN MESSAGE HANDLER ==========
async def admin_message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id not in ADMIN_IDS:
        return
    state = context.user_data.get('admin_state')
    if not state:
        return

    if state == 'broadcast':
        if update.message.text and update.message.text.lower() == 'cancel':
            context.user_data['admin_state'] = None
            await update.message.reply_text("Broadcast cancelled.")
            return
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT user_id FROM users")
        users = c.fetchall()
        conn.close()
        count = 0
        for (uid,) in users:
            try:
                await update.message.copy(chat_id=uid)
                count += 1
                time.sleep(0.05)
            except:
                pass
        await update.message.reply_text(f"Broadcast sent to {count} users.")
        context.user_data['admin_state'] = None
        return

    if state == 'addpoints':
        if update.message.text and update.message.text.lower() == 'cancel':
            context.user_data['admin_state'] = None
            await update.message.reply_text("Cancelled.")
            return
        parts = update.message.text.split()
        if len(parts) != 3 or parts[0].lower() != '/add':
            await update.message.reply_text("Invalid. Use `/add <user_id> <amount>`")
            return
        try:
            target = int(parts[1])
            amount = float(parts[2])
        except:
            await update.message.reply_text("Invalid numbers.")
            return
        if get_user(target):
            update_balance(target, amount)
            await update.message.reply_text(f"Added {amount} points to user {target}.")
            await context.bot.send_message(target, f"💰 Admin added {amount} points to your balance.")
        else:
            await update.message.reply_text("User not found.")
        context.user_data['admin_state'] = None
        return

    if state == 'addspecific_name':
        context.user_data['spec_name'] = update.message.text
        context.user_data['admin_state'] = 'addspecific_cost'
        await update.message.reply_text("Send the cost in points (e.g., 5).")
        return

    if state == 'addspecific_cost':
        try:
            cost = float(update.message.text)
        except:
            await update.message.reply_text("Invalid cost.")
            return
        context.user_data['spec_cost'] = cost
        context.user_data['admin_state'] = 'addspecific_content'
        await update.message.reply_text("Send the content (text or file).")
        return

    if state == 'addspecific_content':
        name = context.user_data.get('spec_name')
        cost = context.user_data.get('spec_cost')
        if not name or cost is None:
            await update.message.reply_text("Error. Restart with /admin.")
            context.user_data['admin_state'] = None
            return
        is_file = False
        content = ""
        if update.message.text:
            content = update.message.text
        elif update.message.document:
            is_file = True
            content = update.message.document.file_id
        elif update.message.photo:
            is_file = True
            content = update.message.photo[-1].file_id
        else:
            await update.message.reply_text("Unsupported content.")
            return
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("INSERT OR REPLACE INTO specifics (button_name, cost, content, is_file) VALUES (?, ?, ?, ?)",
                  (name, cost, content, is_file))
        conn.commit()
        conn.close()
        await update.message.reply_text(f"Specific '{name}' added.")
        context.user_data['admin_state'] = None

# ========== MAIN ==========
def main():
    init_db()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("menu", menu))
    app.add_handler(CommandHandler("check", check_deposit))
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CallbackQueryHandler(button_handler, pattern="^(menu_|dump_|cc_|spec_|dep_|back_|admin_|req_)"))
    app.add_handler(CallbackQueryHandler(admin_callback, pattern="^(admin_|req_)"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, user_request_handler))
    app.add_handler(MessageHandler(filters.ALL, admin_message_handler))
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
