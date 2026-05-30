# ─────────────────────────────────────────────────────────────
#  bot.py  — MineBOT main entry point (webhook mode for Render)
# ─────────────────────────────────────────────────────────────
import os
import logging
import asyncio
from dotenv import load_dotenv
from telegram.error import Conflict

load_dotenv()

from telegram import (
    Update, BotCommand, BotCommandScopeDefault,
    BotCommandScopeAllChatAdministrators,
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler, ChatMemberHandler,
    InlineQueryHandler, CallbackQueryHandler, filters,
)
from aiohttp import web

# ─── Local imports ────────────────────────────────────────────
import database as db
from utils.scheduler import start_scheduler
from handlers.onboarding import build_onboarding_handler, set_group_id
from handlers.group import (
    handle_chat_member, handle_ip_request, cmd_info,
    cmd_ip, cmd_rules, cmd_help, cmd_me, cmd_leaderboard, cmd_ping, cmd_report,
    handle_group_message, callback_noop, callback_show_rules,
)
from handlers.admin import (
    cmd_ban, cmd_unban, cmd_mute, cmd_unmute, cmd_kick,
    cmd_warn, cmd_resetwarn, cmd_setip, cmd_stats,
    cmd_userinfo, cmd_broadcast, cmd_commands,
    cmd_setrules, cmd_setgroup, cmd_reports, cmd_resetuser,
)
from handlers.inline import handle_inline_query

# ─── Logging ──────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ─── Config ───────────────────────────────────────────────────
BOT_TOKEN: str       = os.environ.get("BOT_TOKEN", "")
PORT: int            = int(os.environ.get("PORT", 10000))
GROUP_ID: int        = int(os.environ.get("GROUP_ID", "0"))


# ═══════════════════════════════════════════════════════════════
#  BOT SETUP
# ═══════════════════════════════════════════════════════════════

async def post_init(app: Application):
    """Run after the application starts."""
    # Always sync GROUP_ID from env → DB on startup (source of truth is .env)
    if GROUP_ID != 0:
        db.set_setting("group_id", str(GROUP_ID))
        logger.info(f"✅ group_id synced to DB: {GROUP_ID}")
    else:
        current_gid = db.get_setting("group_id")
        if current_gid and current_gid != "NOT_SET":
            GROUP_ID_RESOLVED = int(current_gid)
            logger.info(f"Using group_id from DB: {GROUP_ID_RESOLVED}")
        else:
            logger.warning("⚠️ GROUP_ID is not set in .env or DB!")
    set_group_id(GROUP_ID)

    # Always sync ADMIN_IDS from env → DB on startup (source of truth is .env)
    admin_ids_env = os.environ.get("ADMIN_IDS", "")
    if admin_ids_env:
        db.set_setting("admin_ids", admin_ids_env)
        logger.info(f"✅ admin_ids synced to DB: {admin_ids_env}")
    else:
        logger.warning("⚠️ ADMIN_IDS is not set in .env!")

    # Set bot commands menu for users
    await app.bot.set_my_commands(
        [
            BotCommand("start", "Register / Get your invite link"),
            BotCommand("ip", "View the server IP"),
            BotCommand("rules", "Read the server rules"),
            BotCommand("help", "Show all user commands"),
            BotCommand("info", "View a user's profile (reply to their message)"),
            BotCommand("me", "View your profile"),
            BotCommand("leaderboard", "View points leaderboard"),
            BotCommand("ping", "Check bot status"),
            BotCommand("report", "Report a player"),
        ],
        scope=BotCommandScopeDefault()
    )

    # Set bot commands menu for admins
    await app.bot.set_my_commands(
        [
            BotCommand("start", "Register / Get your invite link"),
            BotCommand("info", "View a user's profile"),
            BotCommand("ban", "Ban user"),
            BotCommand("unban", "Unban user"),
            BotCommand("mute", "Mute user (e.g. 30m, 2h, 1d)"),
            BotCommand("unmute", "Unmute user"),
            BotCommand("kick", "Kick user"),
            BotCommand("warn", "Issue warning"),
            BotCommand("resetwarn", "Reset warnings"),
            BotCommand("setip", "Set server IP"),
            BotCommand("stats", "Group statistics"),
            BotCommand("userinfo", "Full user profile"),
            BotCommand("broadcast", "Message all users"),
            BotCommand("commands", "Show all admin commands"),
            BotCommand("setrules", "Update server rules"),
            BotCommand("setgroup", "Configure group settings"),
            BotCommand("reports", "View player reports"),
            BotCommand("resetuser", "Reset user data"),
        ],
        scope=BotCommandScopeAllChatAdministrators()
    )

    # Start scheduler for timed deletions
    start_scheduler()

    logger.info("MineBOT post_init complete. Running in polling mode.")


def build_app() -> Application:
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .connect_timeout(30.0)
        .read_timeout(30.0)
        .write_timeout(30.0)
        .pool_timeout(30.0)
        .build()
    )

    # ── Onboarding (private chat registration flow) ────────────
    app.add_handler(build_onboarding_handler())

    # ── Group join/leave gate ─────────────────────────────────
    app.add_handler(ChatMemberHandler(handle_chat_member, ChatMemberHandler.CHAT_MEMBER))

    # ── Group IP trigger ──────────────────────────────────────
    app.add_handler(MessageHandler(
        filters.ChatType.GROUPS & filters.TEXT & ~filters.COMMAND,
        handle_ip_request,
        block=False,
    ))

    # ── Group passive tracking (runs after IP check) ──────────
    app.add_handler(MessageHandler(
        filters.ChatType.GROUPS & ~filters.COMMAND,
        handle_group_message,
        block=False,
    ))

    # ── User Commands ─────────────────────────────────────────
    app.add_handler(CommandHandler("info", cmd_info))
    app.add_handler(CommandHandler("ip", cmd_ip))
    app.add_handler(CommandHandler("rules", cmd_rules))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("me", cmd_me))
    app.add_handler(CommandHandler("leaderboard", cmd_leaderboard))
    app.add_handler(CommandHandler("ping", cmd_ping))
    app.add_handler(CommandHandler("report", cmd_report))

    # ── Admin commands ────────────────────────────────────────
    app.add_handler(CommandHandler("ban",       cmd_ban))
    app.add_handler(CommandHandler("unban",     cmd_unban))
    app.add_handler(CommandHandler("mute",      cmd_mute))
    app.add_handler(CommandHandler("unmute",    cmd_unmute))
    app.add_handler(CommandHandler("kick",      cmd_kick))
    app.add_handler(CommandHandler("warn",      cmd_warn))
    app.add_handler(CommandHandler("resetwarn", cmd_resetwarn))
    app.add_handler(CommandHandler("setip",     cmd_setip))
    app.add_handler(CommandHandler("stats",     cmd_stats))
    app.add_handler(CommandHandler("userinfo",  cmd_userinfo))
    app.add_handler(CommandHandler("broadcast", cmd_broadcast))
    app.add_handler(CommandHandler("commands",  cmd_commands))

    # ── Inline mode ───────────────────────────────────────────
    app.add_handler(InlineQueryHandler(handle_inline_query))

    # ── Callback buttons ──────────────────────────────────────
    app.add_handler(CallbackQueryHandler(callback_noop,       pattern="^noop$"))
    app.add_handler(CallbackQueryHandler(callback_show_rules, pattern="^show_rules$"))

    # ── Global error handler ──────────────────────────────────
    async def error_handler(update: object, context) -> None:
        err = context.error
        if isinstance(err, Conflict):
            # Harmless: happens briefly when Render restarts the service
            logger.warning("⚠️ Conflict error (another instance was still running). Ignoring — this resolves itself.")
            return
        logger.error(f"Unhandled error: {err}", exc_info=err)

    app.add_error_handler(error_handler)

    return app


# ═══════════════════════════════════════════════════════════════
#  LONG POLLING + DUMMY WEB SERVER (For Render Healthchecks)
# ═══════════════════════════════════════════════════════════════

async def run_bot():
    if not BOT_TOKEN or BOT_TOKEN == "1234567890:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghi":
        logger.error("❌ BOT_TOKEN is missing or invalid! Please set it in Render Environment Variables.")
        
    tg_app = build_app()

    # aiohttp web server to serve the Admin Dashboard and satisfy Render's port binding rule
    web_app = web.Application()

    async def serve_index(request):
        try:
            with open('website/index.html', 'r', encoding='utf-8') as f:
                content = f.read()
            # Inject ENV vars so user doesn't have to edit HTML
            content = content.replace("'YOUR_SUPABASE_URL'", f"'{os.environ.get('SUPABASE_URL', '')}'")
            content = content.replace("'YOUR_SUPABASE_ANON_KEY'", f"'{os.environ.get('SUPABASE_KEY', '')}'")
            
            # Inject admin IDs list
            admin_ids = os.environ.get("ADMIN_IDS", "")
            if admin_ids:
                admin_list = [int(x.strip()) for x in admin_ids.split(",") if x.strip().isdigit()]
                content = content.replace("const ADMIN_IDS     = [];", f"const ADMIN_IDS = {admin_list};")
            
            return web.Response(text=content, content_type="text/html")
        except Exception as e:
            return web.Response(text=f"Error loading index: {e}", status=500)

    async def serve_dashboard(request):
        try:
            with open('website/dashboard.html', 'r', encoding='utf-8') as f:
                content = f.read()
            content = content.replace("'YOUR_SUPABASE_URL'", f"'{os.environ.get('SUPABASE_URL', '')}'")
            content = content.replace("'YOUR_SUPABASE_ANON_KEY'", f"'{os.environ.get('SUPABASE_KEY', '')}'")
            return web.Response(text=content, content_type="text/html")
        except Exception as e:
            return web.Response(text=f"Error loading dashboard: {e}", status=500)

    async def serve_css(request):
        return web.FileResponse('website/style.css')

    web_app.router.add_get("/", serve_index)
    web_app.router.add_get("/index.html", serve_index)
    web_app.router.add_get("/dashboard.html", serve_dashboard)
    web_app.router.add_get("/style.css", serve_css)
    web_app.router.add_get("/health", serve_index)

    # Graceful shutdown
    async def on_shutdown(app):
        logger.info("Shutting down...")
        try:
            if tg_app.updater and tg_app.updater.running:
                await tg_app.updater.stop()
            await tg_app.stop()
            await tg_app.shutdown()
        except Exception as e:
            logger.error(f"Error during shutdown: {e}")

    web_app.on_shutdown.append(on_shutdown)

    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    
    # 1. Start web server FIRST so Render detects the port is open
    await site.start()
    logger.info(f"✅ Dummy Web Server listening on port {PORT}")

    # 2. Start Telegram Bot Polling
    try:
        # Delete any leftover webhook to prevent conflicts
        await tg_app.bot.delete_webhook(drop_pending_updates=True)
        # Wait a few seconds to let any old Render instance finish shutting down
        logger.info("Waiting 5s for old instance to terminate...")
        await asyncio.sleep(5)

        await tg_app.initialize()
        await tg_app.start()
        await tg_app.updater.start_polling(drop_pending_updates=True)
        logger.info("✅ Telegram Bot started successfully in Polling Mode!")
    except Exception as e:
        logger.error(f"❌ Failed to start Telegram Bot: {e}")
        logger.error("Ensure your BOT_TOKEN is correct and Render can access the internet.")

    # Run forever
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


# ═══════════════════════════════════════════════════════════════
#  ENTRY POINT
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    asyncio.run(run_bot())
