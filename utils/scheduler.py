# ─────────────────────────────────────────────────────────────
#  utils/scheduler.py  — APScheduler for timed message deletion
# ─────────────────────────────────────────────────────────────
import asyncio
import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.date import DateTrigger
from datetime import datetime, timezone, timedelta

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler(timezone="UTC")


def start_scheduler():
    """Start the scheduler — call once at bot startup."""
    if not scheduler.running:
        scheduler.start()
        logger.info("APScheduler started.")


def schedule_message_deletion(
    bot,
    chat_id: int,
    message_id: int,
    delay_seconds: int,
    extra_message_ids: list[int] = None,
):
    """
    Schedule one or more messages to be deleted after `delay_seconds`.
    `extra_message_ids` are additional messages to delete at the same time
    (e.g. the trigger message + the bot's IP reply).
    """
    run_at = datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)

    async def _delete():
        ids_to_delete = [message_id] + (extra_message_ids or [])
        for mid in ids_to_delete:
            try:
                await bot.delete_message(chat_id=chat_id, message_id=mid)
                logger.info(f"Deleted message {mid} in chat {chat_id}")
            except Exception as e:
                logger.warning(f"Could not delete message {mid}: {e}")

        # Mark as deleted in DB
        try:
            from database import mark_ip_deleted
            mark_ip_deleted(message_id, chat_id)
        except Exception as e:
            logger.warning(f"Could not mark IP deleted in DB: {e}")

    scheduler.add_job(
        _delete,
        trigger=DateTrigger(run_date=run_at),
        id=f"del_{chat_id}_{message_id}",
        replace_existing=True,
        misfire_grace_time=30,
    )
    logger.info(
        f"Scheduled deletion of messages {[message_id] + (extra_message_ids or [])} "
        f"in {delay_seconds}s"
    )


def schedule_unmute(bot, chat_id: int, user_id: int, delay_seconds: int):
    """Schedule a user unmute after a delay."""
    run_at = datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)

    async def _unmute():
        try:
            from telegram import ChatPermissions
            await bot.restrict_chat_member(
                chat_id=chat_id,
                user_id=user_id,
                permissions=ChatPermissions(
                    can_send_messages=True,
                    can_send_media_messages=True,
                    can_send_polls=True,
                    can_send_other_messages=True,
                    can_add_web_page_previews=True,
                ),
            )
            from database import unmute_user
            unmute_user(user_id)
            logger.info(f"Auto-unmuted user {user_id} in chat {chat_id}")
        except Exception as e:
            logger.warning(f"Could not auto-unmute {user_id}: {e}")

    scheduler.add_job(
        _unmute,
        trigger=DateTrigger(run_date=run_at),
        id=f"unmute_{user_id}",
        replace_existing=True,
        misfire_grace_time=60,
    )
