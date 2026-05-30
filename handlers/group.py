# ─────────────────────────────────────────────────────────────
#  handlers/group.py  — Group events, IP broadcast, /info
# ─────────────────────────────────────────────────────────────
import logging
import asyncio
from telegram import Update, ChatPermissions, ChatMemberUpdated
from telegram.ext import ContextTypes
from telegram.constants import ChatMemberStatus

import database as db
from utils.helpers import (
    is_ip_request, is_admin, fmt_user_card,
    build_welcome_message, welcome_keyboard,
)
from utils.scheduler import schedule_message_deletion

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════
#  JOIN / LEAVE HANDLER
# ═══════════════════════════════════════════════════════════════

async def handle_chat_member(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Fires when a member joins or leaves the group."""
    result: ChatMemberUpdated = update.chat_member
    if not result:
        return

    old_status = result.old_chat_member.status
    new_status = result.new_chat_member.status
    user = result.new_chat_member.user
    chat = result.chat

    # ── User JOINED ──────────────────────────────────────────
    joined = (
        old_status in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED)
        and new_status in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR)
    )

    if joined:
        await _handle_user_joined(ctx, chat, user)

    # ── User LEFT / REMOVED ───────────────────────────────────
    left = (
        old_status in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR)
        and new_status in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED)
    )
    if left:
        logger.info(f"User {user.id} left group {chat.id}")


async def _handle_user_joined(ctx, chat, user):
    """Gate-check a new member. Kick if not registered."""
    # Bots don't need registration
    if user.is_bot:
        return

    uid = user.id
    user_data = db.get_user(uid)
    is_registered = user_data and user_data.get("registration_state") == "complete"

    if not is_registered:
        # Kick them
        try:
            await ctx.bot.ban_chat_member(chat_id=chat.id, user_id=uid)
            await asyncio.sleep(0.5)
            await ctx.bot.unban_chat_member(chat_id=chat.id, user_id=uid)
        except Exception as e:
            logger.warning(f"Could not kick unregistered user {uid}: {e}")

        # DM them
        try:
            await ctx.bot.send_message(
                chat_id=uid,
                text=(
                    f"🚫 *Access Denied!*\n\n"
                    f"You joined *{chat.title}* without completing registration.\n\n"
                    f"Please register first by clicking /start here, then use your "
                    f"personal invite link to join.\n\n"
                    f"It only takes 1 minute! 🎮"
                ),
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.warning(f"Could not DM kicked user {uid}: {e}")
        return

    # ── Registered user — mark verified & send welcome ────────
    db.mark_invite_used(uid)

    # Get member count
    try:
        member_count = await ctx.bot.get_chat_member_count(chat_id=chat.id)
    except Exception:
        member_count = 0

    template = db.get_welcome_template()
    welcome_text = build_welcome_message(template, user_data, member_count)

    try:
        await ctx.bot.send_message(
            chat_id=chat.id,
            text=welcome_text,
            parse_mode="Markdown",
            reply_markup=welcome_keyboard(),
        )
    except Exception as e:
        logger.error(f"Failed to send welcome message: {e}")


# ═══════════════════════════════════════════════════════════════
#  IP BROADCAST HANDLER
# ═══════════════════════════════════════════════════════════════

async def handle_ip_request(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Detect IP-related messages in group and respond with auto-delete."""
    msg = update.message
    if not msg or not msg.text:
        return

    # Only respond in group/supergroup
    if msg.chat.type not in ("group", "supergroup"):
        return

    if not is_ip_request(msg.text):
        return

    server_ip = db.get_server_ip()
    if server_ip == "NOT_SET":
        return  # Silently ignore if IP not configured

    delete_after = db.get_ip_delete_seconds()

    # Touch user activity
    try:
        db.touch_user(msg.from_user.id)
    except Exception:
        pass

    reply_text = (
        f"🖥️ *Minecraft Server IP*\n\n"
        f"`{server_ip}`\n\n"
        f"⏳ This message will self-destruct in *{delete_after} seconds*.\n"
        f"Copy it quickly! 🏃"
    )

    sent = await msg.reply_text(reply_text, parse_mode="Markdown")

    # Log broadcast
    db.log_ip_broadcast(sent.message_id, msg.chat.id, msg.from_user.id)

    # Schedule deletion of both messages
    schedule_message_deletion(
        bot=ctx.bot,
        chat_id=msg.chat.id,
        message_id=sent.message_id,
        delay_seconds=delete_after,
        extra_message_ids=[msg.message_id],
    )


# ═══════════════════════════════════════════════════════════════
#  /info COMMAND
# ═══════════════════════════════════════════════════════════════

async def cmd_info(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/info — must be used as a reply to a target user's message."""
    msg = update.message
    if not msg:
        return

    invoker_id = msg.from_user.id
    invoker_is_admin = is_admin(invoker_id)

    # Must be a reply
    if not msg.reply_to_message:
        await msg.reply_text(
            "ℹ️ Reply to a user's message and type `/info` to see their profile.",
            parse_mode="Markdown",
        )
        return

    target_user = msg.reply_to_message.from_user
    if target_user.is_bot:
        await msg.reply_text("🤖 That's a bot, not a human!")
        return

    user_data = db.get_user(target_user.id)
    if not user_data:
        await msg.reply_text(
            f"❌ No profile found for *{target_user.first_name}*.\n"
            f"They may not have registered yet.",
            parse_mode="Markdown",
        )
        return

    card = fmt_user_card(user_data, is_admin_viewer=invoker_is_admin)

    # Delete the /info command message after showing result (optional, clean look)
    try:
        await msg.delete()
    except Exception:
        pass

    await msg.reply_to_message.reply_text(
        card,
        parse_mode="Markdown",
    )


# ═══════════════════════════════════════════════════════════════
#  USER COMMANDS: /ip, /rules, /help
# ═══════════════════════════════════════════════════════════════

async def cmd_ip(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Explicitly fetch the server IP via command."""
    msg = update.message
    if not msg:
        return
        
    server_ip = db.get_server_ip()
    if server_ip == "NOT_SET":
        await msg.reply_text("❌ The server IP has not been set yet.")
        return
    await msg.reply_text(f"🖥️ *Minecraft Server IP*\n\n`{server_ip}`", parse_mode="Markdown")


async def cmd_rules(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Show server rules via command (dynamically from DB)."""
    msg = update.message
    if not msg:
        return
        
    rules = db.get_rules()
    await msg.reply_text(rules, parse_mode="Markdown")


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Show user commands."""
    msg = update.message
    if not msg:
        return
        
    help_text = (
        "🤖 *MineBOT Commands*\n\n"
        "🔹 `/start` - Register or get your invite link (DM only)\n"
        "🔹 `/ip` - View the server IP\n"
        "🔹 `/rules` - Read the server rules\n"
        "🔹 `/me` - View your own profile\n"
        "🔹 `/leaderboard` - Show top 10 most active players\n"
        "🔹 `/ping` - Check bot latency\n"
        "🔹 `/report` - Report a user (reply to their message)\n"
        "🔹 `/info` - View a user's profile (reply to them)\n"
        "🔹 `/help` - Show this menu\n"
    )
    await msg.reply_text(help_text, parse_mode="Markdown")


async def cmd_me(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """View your own profile."""
    msg = update.message
    if not msg:
        return
        
    uid = msg.from_user.id
    user_data = db.get_user(uid)
    
    if not user_data:
        await msg.reply_text("❌ You don't have a profile yet. Use /start in my DMs to register.")
        return
        
    card = fmt_user_card(user_data, is_admin_viewer=False)
    await msg.reply_text(card, parse_mode="Markdown")


async def cmd_leaderboard(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Show the top 10 players by XP/messages."""
    msg = update.message
    if not msg:
        return
        
    top_players = db.get_leaderboard(10)
    
    if not top_players:
        await msg.reply_text("🏆 *Leaderboard is empty.*", parse_mode="Markdown")
        return
        
    lines = ["🏆 *Top 10 Active Miners* 🏆\n"]
    medals = ["🥇", "🥈", "🥉"]
    
    for i, p in enumerate(top_players):
        medal = medals[i] if i < 3 else f"#{i+1}"
        mc_name = p.get("minecraft_username", "Unknown")
        lvl = p.get("level", 1)
        xp = p.get("xp", 0)
        lines.append(f"{medal} *{mc_name}* (Lvl {lvl} | {xp} XP)")
        
    await msg.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_ping(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Check bot latency."""
    msg = update.message
    if not msg:
        return
        
    start_time = msg.date
    reply = await msg.reply_text("🏓 Pong!")
    end_time = reply.date
    latency = (end_time - start_time).total_seconds() * 1000
    
    await reply.edit_text(f"🏓 Pong! Latency: `{latency:.0f}ms`", parse_mode="Markdown")


async def cmd_report(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Report a user."""
    msg = update.message
    if not msg:
        return
        
    if not msg.reply_to_message:
        await msg.reply_text("ℹ️ Reply to the message of the user you want to report, and add a reason: `/report <reason>`", parse_mode="Markdown")
        return
        
    target = msg.reply_to_message.from_user
    if target.is_bot:
        await msg.reply_text("❌ You cannot report a bot.")
        return
        
    if target.id == msg.from_user.id:
        await msg.reply_text("❌ You cannot report yourself.")
        return
        
    reason = " ".join(ctx.args) if ctx.args else "No reason provided"
    
    db.create_report(
        reporter_id=msg.from_user.id,
        reported_id=target.id,
        reason=reason,
        chat_id=msg.chat.id,
        message_id=msg.reply_to_message.message_id
    )
    
    await msg.reply_text("✅ *Report submitted successfully.* Admins have been notified.", parse_mode="Markdown")



# ═══════════════════════════════════════════════════════════════
#  PASSIVE TRACKING — update last_seen on any group message
# ═══════════════════════════════════════════════════════════════

async def handle_group_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Passively track user activity and enforce mutes."""
    msg = update.message
    if not msg or not msg.from_user or msg.from_user.is_bot:
        return

    uid = msg.from_user.id

    # Delete messages from muted users
    if db.is_muted(uid):
        try:
            await msg.delete()
        except Exception:
            pass
        return

    # Update last_seen and XP in background (don't block the handler)
    try:
        db.add_xp(uid, 1)
    except Exception:
        pass


# ═══════════════════════════════════════════════════════════════
#  CALLBACK: noop & show_rules
# ═══════════════════════════════════════════════════════════════

async def callback_noop(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer("✅ You're a verified member!", show_alert=False)


async def callback_show_rules(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    rules = db.get_rules()
    await update.callback_query.answer()
    await update.callback_query.message.reply_text(rules, parse_mode="Markdown")
