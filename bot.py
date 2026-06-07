"""
Amul Protein Tracker — Telegram Bot
Commands: /start, /track, /list, /remove, /email, /pincode, /help
"""

import os
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, ConversationHandler, filters
)
from database import Database

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ["BOT_TOKEN"]

# Conversation states
WAITING_EMAIL   = 1
WAITING_PINCODE = 2

db = Database()

# ── /start ─────────────────────────────────────────────────────────────────────
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db.upsert_user(user.id, user.first_name)
    await update.message.reply_text(
        f"👋 Hey {user.first_name}! I track Amul protein products and alert you the moment they're back in stock.\n\n"
        "Here's what you can do:\n"
        "• /track — choose products to watch\n"
        "• /list — see your watchlist\n"
        "• /remove — stop tracking a product\n"
        "• /email — set your alert email\n"
        "• /pincode — set your delivery pincode\n"
        "• /help — show this menu\n\n"
        "Start by setting your pincode with /pincode so I check availability for your area."
    )

# ── /help ──────────────────────────────────────────────────────────────────────
async def help_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await start(update, ctx)

# ── /pincode ───────────────────────────────────────────────────────────────────
async def pincode_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user_data = db.get_user(update.effective_user.id)
    current = user_data["pincode"] if user_data and user_data["pincode"] else "not set"
    await update.message.reply_text(
        f"📍 Your current pincode: *{current}*\n\nSend me your 6-digit delivery pincode:",
        parse_mode="Markdown"
    )
    return WAITING_PINCODE

async def receive_pincode(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    if not (text.isdigit() and len(text) == 6):
        await update.message.reply_text("❌ That doesn't look right. Please send a valid 6-digit pincode:")
        return WAITING_PINCODE
    db.set_pincode(update.effective_user.id, text)
    await update.message.reply_text(
        f"✅ Pincode set to *{text}*. Stock availability will be checked for your area.",
        parse_mode="Markdown"
    )
    return ConversationHandler.END

# ── /email ─────────────────────────────────────────────────────────────────────
async def email_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user_data = db.get_user(update.effective_user.id)
    current = user_data["email"] if user_data and user_data["email"] else "not set"
    await update.message.reply_text(
        f"📧 Your current alert email: *{current}*\n\nSend me the email address to use for alerts:",
        parse_mode="Markdown"
    )
    return WAITING_EMAIL

async def receive_email(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    if "@" not in text or "." not in text:
        await update.message.reply_text("❌ That doesn't look like a valid email. Try again:")
        return WAITING_EMAIL
    db.set_email(update.effective_user.id, text)
    await update.message.reply_text(
        f"✅ Email set to *{text}*. You'll get alerts here when products are back in stock.",
        parse_mode="Markdown"
    )
    return ConversationHandler.END

# ── /track ─────────────────────────────────────────────────────────────────────
async def track_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    products = db.get_all_products()
    if not products:
        await update.message.reply_text(
            "⏳ Product list is still loading. The scraper runs every 15 minutes — try again shortly.\n"
            "If you just set this up, run the scraper manually first:\n`python scraper.py`",
            parse_mode="Markdown"
        )
        return

    watchlist_ids = db.get_user_watchlist_ids(update.effective_user.id)
    keyboard = []
    for p in products:
        label = ("✅ " if p["id"] in watchlist_ids else "") + p["name"]
        keyboard.append([InlineKeyboardButton(label, callback_data=f"toggle_{p['id']}")])
    keyboard.append([InlineKeyboardButton("Done ✓", callback_data="done")])

    await update.message.reply_text(
        "📦 *Select products to track* (tap to toggle):\n\n✅ = currently watching",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown"
    )

async def track_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "done":
        watchlist = db.get_user_watchlist(query.from_user.id)
        if watchlist:
            names = "\n".join(f"• {p['name']}" for p in watchlist)
            await query.edit_message_text(
                f"✅ *Your watchlist:*\n\n{names}\n\nYou'll be notified when any of these come back in stock.",
                parse_mode="Markdown"
            )
        else:
            await query.edit_message_text("ℹ️ Watchlist cleared. Use /track to add products.")
        return

    if query.data.startswith("toggle_"):
        product_id = int(query.data.replace("toggle_", ""))
        watchlist_ids = db.get_user_watchlist_ids(query.from_user.id)

        if product_id in watchlist_ids:
            db.remove_from_watchlist(query.from_user.id, product_id)
        else:
            db.add_to_watchlist(query.from_user.id, product_id)

        # Refresh the keyboard
        products = db.get_all_products()
        watchlist_ids = db.get_user_watchlist_ids(query.from_user.id)
        keyboard = []
        for p in products:
            label = ("✅ " if p["id"] in watchlist_ids else "") + p["name"]
            keyboard.append([InlineKeyboardButton(label, callback_data=f"toggle_{p['id']}")])
        keyboard.append([InlineKeyboardButton("Done ✓", callback_data="done")])

        await query.edit_message_reply_markup(InlineKeyboardMarkup(keyboard))

# ── /list ──────────────────────────────────────────────────────────────────────
async def list_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    watchlist = db.get_user_watchlist(update.effective_user.id)
    user_data = db.get_user(update.effective_user.id)

    if not watchlist:
        await update.message.reply_text(
            "📭 You're not tracking any products yet. Use /track to pick some."
        )
        return

    lines = []
    for p in watchlist:
        status = "🟢 In stock" if p["in_stock"] else "🔴 Out of stock"
        lines.append(f"• {p['name']}\n  {status} | ₹{p['price']}")

    email = user_data["email"] if user_data and user_data["email"] else "not set"
    pincode = user_data["pincode"] if user_data and user_data["pincode"] else "not set"

    await update.message.reply_text(
        f"📋 *Your watchlist:*\n\n" + "\n\n".join(lines) +
        f"\n\n📧 Alert email: {email}\n📍 Pincode: {pincode}",
        parse_mode="Markdown"
    )

# ── /remove ────────────────────────────────────────────────────────────────────
async def remove_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    watchlist = db.get_user_watchlist(update.effective_user.id)
    if not watchlist:
        await update.message.reply_text("📭 Your watchlist is empty — nothing to remove.")
        return

    keyboard = [[InlineKeyboardButton(p["name"], callback_data=f"remove_{p['id']}")] for p in watchlist]
    keyboard.append([InlineKeyboardButton("Cancel", callback_data="done")])
    await update.message.reply_text(
        "🗑 *Which product do you want to stop tracking?*",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown"
    )

async def remove_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "done":
        await query.edit_message_text("OK, no changes made.")
        return

    if query.data.startswith("remove_"):
        product_id = int(query.data.replace("remove_", ""))
        product = db.get_product(product_id)
        db.remove_from_watchlist(query.from_user.id, product_id)
        name = product["name"] if product else "that product"
        await query.edit_message_text(f"✅ Removed *{name}* from your watchlist.", parse_mode="Markdown")

# ── cancel helper ──────────────────────────────────────────────────────────────
async def cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Cancelled.")
    return ConversationHandler.END

# ── main ───────────────────────────────────────────────────────────────────────
def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    # Conversation handlers (for multi-step inputs)
    email_conv = ConversationHandler(
        entry_points=[CommandHandler("email", email_cmd)],
        states={WAITING_EMAIL: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_email)]},
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    pincode_conv = ConversationHandler(
        entry_points=[CommandHandler("pincode", pincode_cmd)],
        states={WAITING_PINCODE: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_pincode)]},
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("track", track_cmd))
    app.add_handler(CommandHandler("list", list_cmd))
    app.add_handler(CommandHandler("remove", remove_cmd))
    app.add_handler(email_conv)
    app.add_handler(pincode_conv)
    app.add_handler(CallbackQueryHandler(track_callback, pattern="^(toggle_|done)"))
    app.add_handler(CallbackQueryHandler(remove_callback, pattern="^(remove_|done)"))

    logger.info("Bot is running...")
    app.run_polling()

if __name__ == "__main__":
    main()
