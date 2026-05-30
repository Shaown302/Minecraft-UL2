# ─────────────────────────────────────────────────────────────
#  handlers/admin.py  — All admin commands
# ─────────────────────────────────────────────────────────────
import logging
from datetime import datetime, timezone
from telegram import Update, ChatPermissions
from telegram.ext import ContextTypes

import database as db
from utils.helpers import is_admin, parse_duration, fmt_datetime, fmt_user_card
from utils.scheduler import schedule_unmute

logger = logging.getLogger(__name__)

# ─── Admin check decorator ────────────────────────────────────

def admin_only(func):
    async def wrapper(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        uid = update.effective_user.id
        if not is_admin(uid):
            # Also check Telegram admin status in the group
            try:
                member = await ctx.bot.get_chat_member(
                    chat_id=update.effective_chat.id, user_id=uid
                )
                if member.status not in ("administrator", "creator"):
                    await update.message.reply_text("⛔ Admin only command.")
                    return
            except Exception:
                await update.message.reply_text("⛔ Admin only command.")
                return
        return await func(update, ctx)
    wrapper.__name__ = func.__name__
    return wrapper


def _parse_target(ctx) -> tuple[int | None, str]:
    """Extract target user ID and optional reason from command args."""
    args = ctx.args or []
    if not args:
        return None, ""
    try:
        tid = int(args[0])
    except ValueError:
        return None, ""
    reason = " ".join(args[1:]) if len(args) > 1 else ""
    return tid, reason


# ═══════════════════════════════════════════════════════════════
#  /ban <id> [reason]
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_ban(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tid, reason = _parse_target(ctx)
    if not tid:
        await update.message.reply_text("Usage: `/ban <telegram_id> [reason]`", parse_mode="Markdown")
        return

    group_id = int(db.get_setting("group_id") or "0")
    try:
        await ctx.bot.ban_chat_member(chat_id=group_id, user_id=tid)
    except Exception as e:
        logger.warning(f"Telegram ban failed: {e}")

    db.ban_user(tid, reason, update.effective_user.id)
    reason_text = f"\nReason: _{reason}_" if reason else ""
    await update.message.reply_text(
        f"🔨 *User `{tid}` has been banned.*{reason_text}",
        parse_mode="Markdown",
    )


# ═══════════════════════════════════════════════════════════════
#  /unban <id>
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_unban(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tid, _ = _parse_target(ctx)
    if not tid:
        await update.message.reply_text("Usage: `/unban <telegram_id>`", parse_mode="Markdown")
        return

    group_id = int(db.get_setting("group_id") or "0")
    try:
        await ctx.bot.unban_chat_member(chat_id=group_id, user_id=tid, only_if_banned=True)
    except Exception as e:
        logger.warning(f"Telegram unban failed: {e}")

    db.unban_user(tid, update.effective_user.id)
    await update.message.reply_text(f"✅ User `{tid}` has been unbanned.", parse_mode="Markdown")


# ═══════════════════════════════════════════════════════════════
#  /mute <id> <duration>   e.g. /mute 12345 1h
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_mute(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = ctx.args or []
    if len(args) < 2:
        await update.message.reply_text(
            "Usage: `/mute <telegram_id> <duration>`\n"
            "Duration examples: `30m`, `2h`, `1d`",
            parse_mode="Markdown",
        )
        return

    try:
        tid = int(args[0])
    except ValueError:
        await update.message.reply_text("❌ Invalid Telegram ID.")
        return

    delta = parse_duration(args[1])
    if not delta:
        await update.message.reply_text("❌ Invalid duration. Use `30m`, `2h`, `1d`.", parse_mode="Markdown")
        return

    until_dt = datetime.now(timezone.utc) + delta
    group_id = int(db.get_setting("group_id") or "0")

    try:
        await ctx.bot.restrict_chat_member(
            chat_id=group_id,
            user_id=tid,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=until_dt,
        )
    except Exception as e:
        logger.warning(f"Telegram mute failed: {e}")

    db.mute_user(tid, until_dt, update.effective_user.id)
    schedule_unmute(ctx.bot, group_id, tid, int(delta.total_seconds()))

    await update.message.reply_text(
        f"🔇 User `{tid}` muted until *{fmt_datetime(until_dt.isoformat())}*",
        parse_mode="Markdown",
    )


# ═══════════════════════════════════════════════════════════════
#  /unmute <id>
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_unmute(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tid, _ = _parse_target(ctx)
    if not tid:
        await update.message.reply_text("Usage: `/unmute <telegram_id>`", parse_mode="Markdown")
        return

    group_id = int(db.get_setting("group_id") or "0")
    try:
        await ctx.bot.restrict_chat_member(
            chat_id=group_id,
            user_id=tid,
            permissions=ChatPermissions(
                can_send_messages=True,
                can_send_media_messages=True,
                can_send_polls=True,
                can_send_other_messages=True,
                can_add_web_page_previews=True,
            ),
        )
    except Exception as e:
        logger.warning(f"Telegram unmute failed: {e}")

    db.unmute_user(tid, update.effective_user.id)
    await update.message.reply_text(f"🔊 User `{tid}` has been unmuted.", parse_mode="Markdown")


# ═══════════════════════════════════════════════════════════════
#  /kick <id>
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_kick(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tid, _ = _parse_target(ctx)
    if not tid:
        await update.message.reply_text("Usage: `/kick <telegram_id>`", parse_mode="Markdown")
        return

    group_id = int(db.get_setting("group_id") or "0")
    try:
        await ctx.bot.ban_chat_member(chat_id=group_id, user_id=tid)
        import asyncio; await asyncio.sleep(0.3)
        await ctx.bot.unban_chat_member(chat_id=group_id, user_id=tid)
    except Exception as e:
        logger.warning(f"Telegram kick failed: {e}")

    db.log_action("KICK", update.effective_user.id, tid, {})
    await update.message.reply_text(f"👢 User `{tid}` has been kicked.", parse_mode="Markdown")


# ═══════════════════════════════════════════════════════════════
#  /warn <id> [reason]
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_warn(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tid, reason = _parse_target(ctx)
    if not tid:
        await update.message.reply_text("Usage: `/warn <telegram_id> [reason]`", parse_mode="Markdown")
        return

    user = db.get_user(tid)
    if not user:
        await update.message.reply_text("❌ User not found in database.")
        return

    max_warns = int(db.get_setting("max_warns") or "3")
    new_count = db.add_warning(tid, update.effective_user.id, reason)
    reason_text = f"\nReason: _{reason}_" if reason else ""

    await update.message.reply_text(
        f"⚠️ Warning issued to `{tid}`.\n"
        f"Total warnings: *{new_count}/{max_warns}*{reason_text}",
        parse_mode="Markdown",
    )

    # Auto-ban if max warns reached
    if new_count >= max_warns:
        group_id = int(db.get_setting("group_id") or "0")
        try:
            await ctx.bot.ban_chat_member(chat_id=group_id, user_id=tid)
        except Exception:
            pass
        db.ban_user(tid, f"Auto-ban: reached {max_warns} warnings", update.effective_user.id)
        await update.message.reply_text(
            f"🔨 User `{tid}` has been *auto-banned* for reaching {max_warns} warnings!",
            parse_mode="Markdown",
        )


# ═══════════════════════════════════════════════════════════════
#  /resetwarn <id>
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_resetwarn(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tid, _ = _parse_target(ctx)
    if not tid:
        await update.message.reply_text("Usage: `/resetwarn <telegram_id>`", parse_mode="Markdown")
        return

    db.reset_warnings(tid, update.effective_user.id)
    await update.message.reply_text(f"✅ Warnings reset for `{tid}`.", parse_mode="Markdown")


# ═══════════════════════════════════════════════════════════════
#  /setip <ip:port>
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_setip(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.args:
        await update.message.reply_text(
            f"Current IP: `{db.get_server_ip()}`\n\nUsage: `/setip <ip:port>`",
            parse_mode="Markdown",
        )
        return

    new_ip = ctx.args[0].strip()
    db.set_server_ip(new_ip, update.effective_user.id)
    await update.message.reply_text(
        f"✅ Server IP updated to: `{new_ip}`",
        parse_mode="Markdown",
    )


# ═══════════════════════════════════════════════════════════════
#  /stats
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    stats = db.get_user_stats()
    group_id = int(db.get_setting("group_id") or "0")
    try:
        member_count = await ctx.bot.get_chat_member_count(chat_id=group_id)
    except Exception:
        member_count = "N/A"

    text = (
        f"📊 *MineBOT Statistics*\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"👥 *Total Registered:* {stats.get('total_users', 0)}\n"
        f"✅ *Verified Members:* {stats.get('verified_users', 0)}\n"
        f"🚫 *Banned:* {stats.get('banned_users', 0)}\n"
        f"🔇 *Muted:* {stats.get('muted_users', 0)}\n"
        f"📅 *Joined Today:* {stats.get('new_today', 0)}\n"
        f"📅 *Joined This Week:* {stats.get('new_this_week', 0)}\n"
        f"🏘️ *Group Members:* {member_count}\n"
        f"🖥️ *Server IP:* `{db.get_server_ip()}`"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


# ═══════════════════════════════════════════════════════════════
#  /userinfo <id>  (admin full view)
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_userinfo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tid, _ = _parse_target(ctx)
    if not tid:
        await update.message.reply_text("Usage: `/userinfo <telegram_id>`", parse_mode="Markdown")
        return

    user = db.get_user(tid)
    if not user:
        await update.message.reply_text("❌ User not found.")
        return

    card = fmt_user_card(user, is_admin_viewer=True)
    await update.message.reply_text(card, parse_mode="Markdown")


# ═══════════════════════════════════════════════════════════════
#  /broadcast <message>
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_broadcast(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.args:
        await update.message.reply_text(
            "Usage: `/broadcast <message>`\nSends a DM to all registered users.",
            parse_mode="Markdown",
        )
        return

    text = " ".join(ctx.args)
    users = db.get_all_users(limit=5000)
    sent = 0
    failed = 0

    status_msg = await update.message.reply_text(f"📢 Broadcasting to {len(users)} users...")

    for u in users:
        try:
            await ctx.bot.send_message(
                chat_id=u["telegram_id"],
                text=f"📢 *Announcement*\n\n{text}",
                parse_mode="Markdown",
            )
            sent += 1
        except Exception:
            failed += 1

    await status_msg.edit_text(
        f"📢 Broadcast complete!\n✅ Sent: {sent}\n❌ Failed: {failed}"
    )


# ═══════════════════════════════════════════════════════════════
#  /commands
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_commands(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    help_text = (
        "🛡️ *Admin Commands*\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "`/ban <id> [reason]` — Ban user\n"
        "`/unban <id>` — Unban user\n"
        "`/mute <id> <duration>` — Mute (30m, 2h, 1d)\n"
        "`/unmute <id>` — Unmute user\n"
        "`/kick <id>` — Kick user\n"
        "`/warn <id> [reason]` — Issue warning\n"
        "`/resetwarn <id>` — Reset warnings\n"
        "`/userinfo <id>` — Full user profile\n"
        "`/setip <ip:port>` — Set server IP\n"
        "`/setrules <text>` — Set server rules\n"
        "`/setgroup <id>` — Set group ID\n"
        "`/reports` — View pending reports\n"
        "`/resetuser <id>` — Full user reset\n"
        "`/broadcast <msg>` — Message all users\n"
        "`/stats` — Server statistics\n"
        "`/commands` — Show this message"
    )
    await update.message.reply_text(help_text, parse_mode="Markdown")

# ═══════════════════════════════════════════════════════════════
#  /setrules <text>
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_setrules(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.args:
        await update.message.reply_text("Usage: `/setrules <rules text...>`", parse_mode="Markdown")
        return
        
    rules_text = " ".join(ctx.args)
    db.set_rules(rules_text, update.effective_user.id)
    await update.message.reply_text("✅ Server rules updated successfully.", parse_mode="Markdown")


# ═══════════════════════════════════════════════════════════════
#  /setgroup <id>
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_setgroup(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.args:
        await update.message.reply_text("Usage: `/setgroup <group_id>`", parse_mode="Markdown")
        return
        
    group_id = ctx.args[0].strip()
    db.set_setting("group_id", group_id, update.effective_user.id)
    
    # Also update the running bot's cached GROUP_ID globally
    import bot
    try:
        bot.GROUP_ID = int(group_id)
        bot.set_group_id(bot.GROUP_ID)
    except ValueError:
        pass
        
    await update.message.reply_text(f"✅ Group ID updated to: `{group_id}`", parse_mode="Markdown")


# ═══════════════════════════════════════════════════════════════
#  /reports
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_reports(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    reports = db.get_reports("pending", limit=10)
    if not reports:
        await update.message.reply_text("✅ No pending reports.", parse_mode="Markdown")
        return
        
    text = "🚨 *Pending Reports*\n━━━━━━━━━━━━━━━━━━\n"
    for r in reports:
        reporter = db.get_user(r["reporter_id"])
        reported = db.get_user(r["reported_id"])
        
        reporter_name = f"@{reporter['username']}" if reporter and reporter.get('username') else str(r['reporter_id'])
        reported_name = f"@{reported['username']}" if reported and reported.get('username') else str(r['reported_id'])
        
        text += f"🆔 `Report {r['id'][:8]}`\n"
        text += f"🕵️ From: {reporter_name}\n"
        text += f"🎯 Target: {reported_name}\n"
        text += f"📝 Reason: _{r['reason']}_\n\n"
        
    await update.message.reply_text(text, parse_mode="Markdown")


# ═══════════════════════════════════════════════════════════════
#  /resetuser <id>
# ═══════════════════════════════════════════════════════════════

@admin_only
async def cmd_resetuser(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tid, _ = _parse_target(ctx)
    if not tid:
        await update.message.reply_text("Usage: `/resetuser <telegram_id>`\nThis clears warns, mutes, and bans.", parse_mode="Markdown")
        return
        
    db.reset_user(tid, update.effective_user.id)
    await update.message.reply_text(f"✅ User `{tid}` has been completely reset (bans/mutes/warns cleared).", parse_mode="Markdown")
