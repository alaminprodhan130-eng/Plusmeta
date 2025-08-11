import os
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder, CommandHandler, MessageHandler, CallbackQueryHandler,
    ContextTypes, filters, ConversationHandler
)
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.errors import SessionPasswordNeededError
import nest_asyncio

# === Environment Variables থেকে ডেটা নাও ===
API_ID = int(os.getenv("API_ID", 28981728))
API_HASH = os.getenv("API_HASH", "0bd5d70147496fa1c759a2db217b033a")
BOT_TOKEN = os.getenv("BOT_TOKEN", "তোমার-বট-টোকেন")
STRING_SESSION = os.getenv("STRING_SESSION", None)  # Railway/Heroku তে সেভ করার জন্য

PHONE, CODE, PASSWORD = range(3)
user_data_store = {}

nest_asyncio.apply()
semaphore = asyncio.Semaphore(10)

def get_keyboard(user_id):
    user_info = user_data_store.get(user_id, {})
    numbers = user_info.get('numbers', [])
    buttons = [[InlineKeyboardButton(num, callback_data=f"num_{num}")] for num in numbers]
    buttons.append([InlineKeyboardButton("নাম্বার চেক করো", callback_data='check')])
    buttons.append([InlineKeyboardButton("সব মুছুন", callback_data='clear')])
    return InlineKeyboardMarkup(buttons)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    await update.message.reply_text(
        "📌 স্বাগতম!\n\n"
        "প্রথমে /login দিয়ে লগইন করো অথবা আগের সেশন থাকলে সরাসরি নম্বর পাঠাও।",
        reply_markup=get_keyboard(user_id)
    )

async def login_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("👉 ফোন নম্বর পাঠাও (+8801xxxxxxxxx ফরম্যাটে):")
    return PHONE

async def login_phone_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    phone = update.message.text.strip()
    client = TelegramClient(StringSession(), API_ID, API_HASH)
    await client.connect()
    try:
        await client.send_code_request(phone)
    except Exception as e:
        await update.message.reply_text(f"❌ ফোন নম্বর সঠিক নয়: {e}")
        await client.disconnect()
        return ConversationHandler.END

    context.user_data['phone'] = phone
    context.user_data['client'] = client
    await update.message.reply_text("📩 SMS/Telegram এ পাওয়া কোড পাঠাও:")
    return CODE

async def login_code_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    code = update.message.text.strip()
    phone = context.user_data['phone']
    client: TelegramClient = context.user_data['client']

    try:
        await client.sign_in(phone, code)
    except SessionPasswordNeededError:
        await update.message.reply_text("🔐 ২এফএ পাসওয়ার্ড পাঠাও:")
        return PASSWORD
    except Exception as e:
        await update.message.reply_text(f"❌ লগইন ব্যর্থ: {e}")
        await client.disconnect()
        return ConversationHandler.END

    session_str = client.session.save()
    os.environ["STRING_SESSION"] = session_str  # লোকাল টেস্টে সেভ
    print("✅ String Session:", session_str)

    user_data_store[update.message.from_user.id] = {
        'session': session_str,
        'numbers': [],
        'client': client
    }
    await update.message.reply_text("✅ লগইন সফল! এখন নাম্বার পাঠাও।")
    return ConversationHandler.END

async def login_password_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    password = update.message.text.strip()
    client = context.user_data['client']
    try:
        await client.sign_in(password=password)
    except Exception as e:
        await update.message.reply_text(f"❌ পাসওয়ার্ড ভুল: {e}")
        return ConversationHandler.END

    session_str = client.session.save()
    os.environ["STRING_SESSION"] = session_str
    print("✅ String Session:", session_str)

    user_data_store[update.message.from_user.id] = {
        'session': session_str,
        'numbers': [],
        'client': client
    }
    await update.message.reply_text("✅ ২এফএ লগইন সফল!")
    return ConversationHandler.END

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    if user_id not in user_data_store:
        await update.message.reply_text("❌ প্রথমে /login দিয়ে লগইন করো।")
        return

    lines = update.message.text.strip().splitlines()
    cleaned = []
    for line in lines:
        num = line.strip().replace("+", "").replace(" ", "")
        if num.isdigit():
            if num.startswith("880"):
                cleaned.append("+" + num)
            elif num.startswith("0"):
                cleaned.append("+880" + num[1:])
            elif num.startswith("88"):
                cleaned.append("+" + num)
            else:
                cleaned.append("+" + num)
    cleaned = list(dict.fromkeys(cleaned))

    if not cleaned:
        await update.message.reply_text("⚠️ সঠিক নাম্বার দাও।")
        return

    user_data_store[user_id]['numbers'] = cleaned
    await update.message.reply_text(
        f"✅ {len(cleaned)} নাম্বার সেভ হয়েছে।",
        reply_markup=get_keyboard(user_id)
    )

async def check_single_number(client, num):
    async with semaphore:
        try:
            entity = await client.get_entity(num)
            full_name = f"{entity.first_name or ''} {entity.last_name or ''}".strip() or "নাম পাওয়া যায়নি"
            return (num, full_name, True)
        except:
            return (num, None, False)

async def check_numbers_telethon(client, numbers):
    return await asyncio.gather(*[check_single_number(client, num) for num in numbers])

async def button_click(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    user_info = user_data_store.get(user_id)

    if query.data == 'check':
        if not user_info or not user_info['numbers']:
            await query.edit_message_text("❌ কোনো নাম্বার নেই।")
            return
        await query.edit_message_text("⏳ চেক হচ্ছে...")
        results = await check_numbers_telethon(user_info['client'], user_info['numbers'])
        found = [f"{n} ➡️ {name}" for n, name, ok in results if ok]
        not_found = [n for n, _, ok in results if not ok]
        msg = ""
        if found:
            msg += "✅ পাওয়া গেছে:\n" + "\n".join(found) + "\n\n"
        if not_found:
            msg += "❌ পাওয়া যায়নি:\n" + "\n".join(not_found)
        await query.edit_message_text(msg, reply_markup=get_keyboard(user_id))

    elif query.data.startswith('num_'):
        number = query.data[4:]
        if not user_info: return
        client = user_info['client']
        try:
            entity = await client.get_entity(number)
            full_name = f"{entity.first_name or ''} {entity.last_name or ''}".strip() or "নাম পাওয়া যায়নি"
            response = f"✅ {number} - {full_name}"
        except:
            response = f"❌ {number} পাওয়া যায়নি।"
        await query.edit_message_text(response, reply_markup=get_keyboard(user_id))

    elif query.data == 'clear':
        if user_info:
            user_info['numbers'] = []
        await query.edit_message_text("🗑 সব নাম্বার মুছে গেছে।", reply_markup=get_keyboard(user_id))

async def login_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("❌ লগইন ক্যান্সেল হয়েছে।")
    return ConversationHandler.END

async def main():
    # যদি STRING_SESSION থাকে তবে সরাসরি লগইন করো
    if STRING_SESSION:
        client = TelegramClient(StringSession(STRING_SESSION), API_ID, API_HASH)
        await client.connect()
        print("✅ Saved Session দিয়ে লগইন হয়েছে!")
        # Default একটি ইউজারের জন্য সেভ
        user_data_store[0] = {'session': STRING_SESSION, 'numbers': [], 'client': client}

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    conv_handler = ConversationHandler(
        entry_points=[CommandHandler('login', login_start)],
        states={
            PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, login_phone_handler)],
            CODE: [MessageHandler(filters.TEXT & ~filters.COMMAND, login_code_handler)],
            PASSWORD: [MessageHandler(filters.TEXT & ~filters.COMMAND, login_password_handler)],
        },
        fallbacks=[CommandHandler('cancel', login_cancel)],
    )

    app.add_handler(conv_handler)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(CallbackQueryHandler(button_click))

    print("🤖 Bot Online...")
    await app.run_polling()

if __name__ == '__main__':
    nest_asyncio.apply()
    asyncio.run(main())
