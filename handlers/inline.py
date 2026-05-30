# ─────────────────────────────────────────────────────────────
#  handlers/inline.py  — Inline query mode
# ─────────────────────────────────────────────────────────────
import logging
from uuid import uuid4
from telegram import (
    Update, InlineQueryResultArticle, InputTextMessageContent,
)
from telegram.ext import ContextTypes

import database as db
from utils.helpers import fmt_datetime

logger = logging.getLogger(__name__)


async def handle_inline_query(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """
    Inline mode: @BotName <query>
    - If query is a number → look up by Telegram ID
    - Otherwise → search by Minecraft username or name
    """
    query = update.inline_query.query.strip()
    results = []

    if not query or len(query) < 2:
        await update.inline_query.answer(
            [],
            cache_time=0,
            switch_pm_text="🔍 Type a Minecraft username or user ID",
            switch_pm_parameter="inline_help",
        )
        return

    # Try numeric (Telegram ID)
    users = []
    try:
        tid = int(query)
        u = db.get_user(tid)
        if u:
            users = [u]
    except ValueError:
        pass

    # Text search
    if not users:
        users = db.search_users(query)[:10]  # max 10 results

    for user in users:
        mc = user.get("minecraft_username", "N/A")
        name = f"{user.get('first_name', '')} {user.get('last_name', '') or ''}".strip()
        country = user.get("country") or "Unknown"
        join = fmt_datetime(user.get("join_date"))
        status = "🟢 Active"
        if user.get("is_banned"):
            status = "🔴 Banned"
        elif user.get("is_muted"):
            status = "🟡 Muted"

        card = (
            f"⛏️ *{mc}*\n"
            f"👤 {name}\n"
            f"🌍 {country}\n"
            f"📅 Joined: {join}\n"
            f"⚠️ Warns: {user.get('warn_count', 0)}\n"
            f"📊 {status}"
        )

        results.append(
            InlineQueryResultArticle(
                id=str(uuid4()),
                title=f"⛏️ {mc}",
                description=f"{name} • {country} • {status}",
                input_message_content=InputTextMessageContent(
                    message_text=card,
                    parse_mode="Markdown",
                ),
                thumb_url="https://mc-heads.net/avatar/" + mc + "/50",
            )
        )

    if not results:
        results = [
            InlineQueryResultArticle(
                id=str(uuid4()),
                title="❌ No users found",
                description=f"No results for '{query}'",
                input_message_content=InputTextMessageContent(
                    message_text=f"❌ No user found for: `{query}`",
                    parse_mode="Markdown",
                ),
            )
        ]

    await update.inline_query.answer(results, cache_time=30)
