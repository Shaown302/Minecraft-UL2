# ─────────────────────────────────────────────────────────────
#  handlers/onboarding.py  — Registration ConversationHandler
# ─────────────────────────────────────────────────────────────
import logging
from telegram import Update, ReplyKeyboardRemove
from telegram.ext import (
    ContextTypes, ConversationHandler, CommandHandler,
    MessageHandler, CallbackQueryHandler, filters,
)
import database as db
from telegram import InlineKeyboardMarkup, InlineKeyboardButton
from utils.helpers import (
    is_valid_minecraft_username,
    cancel_keyboard, registration_done_keyboard,
)

logger = logging.getLogger(__name__)

# Conversation states
ASK_MC_USERNAME = 0
ASK_EDITION = 1
ASK_GENDER = 2

GROUP_ID = None  # Set at startup from env

def set_group_id(gid: int):
    global GROUP_ID
    GROUP_ID = gid


# ─── /start ──────────────────────────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    chat = update.effective_chat

    if chat.type != "private":
        return ConversationHandler.END

    # Check if already registered
    existing = db.get_user(user.id)
    if existing and existing.get("registration_state") == "complete":
        # Check if they are actively in the group
        in_group = False
        gid_str = db.get_setting("group_id")
        if gid_str and gid_str != "NOT_SET":
            try:
                member = await ctx.bot.get_chat_member(chat_id=int(gid_str), user_id=user.id)
                if member.status in ("member", "creator", "administrator", "restricted"):
                    in_group = True
            except Exception as e:
                logger.warning(f"Failed to check membership for {user.id}: {e}")

        if in_group:
            await update.message.reply_text(
                f"✅ *Welcome back, {user.first_name}!*\n\n"
                f"You're already registered as `{existing['minecraft_username']}` and are already in the group!\n"
                f"Use /info in the group to see your profile.",
                parse_mode="Markdown",
            )
        else:
            # They are registered but NOT in the group. Generate a new link for them.
            await update.message.reply_text("🔄 You are not in the group! Generating a new invite link for you...")
            await _generate_and_send_invite(update, ctx, existing)
            
        return ConversationHandler.END

    # Unique greeting asking for MC username directly
    greeting = (
        f"🎮 *Halt! Who goes there?*\n\n"
        f"I see you're new here, {user.first_name}. Before I open the gates to our exclusive Minecraft community, I need to know your identity in the blocky world.\n\n"
        f"⛏️ *What is your exact Minecraft Username?*\n"
        f"_(Make sure it's correct! You cannot change this later without admin help.)_"
    )
    await update.message.reply_text(
        greeting,
        parse_mode="Markdown",
        reply_markup=cancel_keyboard(),
    )

    return ASK_MC_USERNAME


# ─── Step 1: Minecraft Username ─────────────────────────────

async def got_mc_username(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    if not is_valid_minecraft_username(text):
        await update.message.reply_text(
            "❌ Invalid Minecraft username!\n\n"
            "Must be 3-16 characters using only letters, numbers, and underscores.\n"
            "Try again:",
            reply_markup=cancel_keyboard(),
        )
        return ASK_MC_USERNAME

    uid = update.effective_user.id
    
    # Check if MC username already taken
    existing_mc = db.get_user_by_mc(text)
    if existing_mc and existing_mc.get("telegram_id") != uid:
        await update.message.reply_text(
            f"❌ The Minecraft username `{text}` is already registered by another player.\n"
            f"Please enter your real Minecraft username:",
            parse_mode="Markdown",
            reply_markup=cancel_keyboard(),
        )
        return ASK_MC_USERNAME

    ctx.user_data["mc_username"] = text
    
    keyboard = [
        [
            InlineKeyboardButton("☕ Java Edition", callback_data="ed_java"),
        ],
        [
            InlineKeyboardButton("📱 Bedrock Edition", callback_data="ed_bedrock"),
        ],
        [
            InlineKeyboardButton("📱 Pocket Edition", callback_data="ed_pocket")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        f"✅ Valid username: `{text}`\n\n"
        f"Which version of Minecraft do you play?",
        parse_mode="Markdown",
        reply_markup=reply_markup,
    )
    return ASK_EDITION


async def got_edition(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    
    edition_map = {
        "ed_java": "Java Edition",
        "ed_bedrock": "Bedrock Edition",
        "ed_pocket": "Pocket Edition"
    }
    edition = edition_map.get(query.data, "Unknown")
    ctx.user_data["mc_edition"] = edition
    
    keyboard = [
        [
            InlineKeyboardButton("Male ♂️", callback_data="gender_male"),
            InlineKeyboardButton("Female ♀️", callback_data="gender_female")
        ],
        [
            InlineKeyboardButton("Prefer not to say", callback_data="gender_none")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(
        f"✅ Edition selected: *{edition}*\n\n"
        f"One last thing! Please select your gender:",
        parse_mode="Markdown",
        reply_markup=reply_markup,
    )
    return ASK_GENDER


async def got_gender(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    
    gender_map = {
        "gender_male": "Male",
        "gender_female": "Female",
        "gender_none": "Prefer not to say"
    }
    gender = gender_map.get(query.data, "Prefer not to say")
    edition = ctx.user_data.get("mc_edition", "Unknown")
    mc_username = ctx.user_data.get("mc_username", "")
    uid = update.effective_user.id

    # Save user directly to DB now that we have all required fields
    db.upsert_user(
        uid,
        first_name=update.effective_user.first_name,
        last_name=update.effective_user.last_name or "",
        username=update.effective_user.username or "",
        minecraft_username=mc_username,
        minecraft_edition=edition,
        gender=gender,
        registration_state="complete",
    )

    await query.edit_message_text(f"✅ Gender selected: *{gender}*", parse_mode="Markdown")

    # Generate invite link
    user_data = db.get_user(uid)
    await _generate_and_send_invite(update, ctx, user_data)
    
    ctx.user_data.clear()
    return ConversationHandler.END


async def _generate_and_send_invite(
    update: Update, ctx: ContextTypes.DEFAULT_TYPE, user_data: dict
):
    uid = update.effective_user.id
    gid_str = db.get_setting("group_id")
    
    if not gid_str or gid_str == "NOT_SET":
        await update.effective_message.reply_text(
            f"✅ *Registration complete!*\n\n"
            f"But the group ID is not set yet. Please contact an admin.\n"
            f"Your Minecraft username: `{user_data.get('minecraft_username')}`",
            parse_mode="Markdown",
        )
        return
        
    gid = int(gid_str)
    mc = user_data.get("minecraft_username", "")
    
    try:
        # Try to create a one-time link
        link_obj = await ctx.bot.create_chat_invite_link(
            chat_id=gid,
            member_limit=1,
            name=f"User {uid}",
        )
        invite_link = link_obj.invite_link
        is_one_time = True
    except Exception as e:
        logger.error(f"Failed to create one-time invite link: {e}. Falling back to primary link.")
        try:
            # Fallback to the primary group invite link
            invite_link = await ctx.bot.export_chat_invite_link(chat_id=gid)
            is_one_time = False
        except Exception as e2:
            logger.error(f"Failed to export primary invite link: {e2}")
            await update.effective_message.reply_text(
                f"✅ *Registration complete!*\n\n"
                f"But I couldn't generate an invite link (make sure I am an admin in the main group!).\n"
                f"Please contact a human admin to get access.\n\n"
                f"Your Minecraft username: `{mc}`",
                parse_mode="Markdown",
            )
            return

    db.save_invite_link(uid, invite_link)

    warning_text = (
        f"⚠️ *DO NOT SHARE THIS LINK.* It expires instantly after you join."
        if is_one_time else
        f"⚠️ *Keep this link safe and do not share it!*"
    )

    await update.effective_message.reply_text(
        f"🎉 *Identity Confirmed!*\n\n"
        f"Welcome to the inner circle, *{user_data.get('first_name')}*!\n"
        f"Minecraft Username: `{mc}`\n\n"
        f"🔗 *Your Exclusive Portal:*\n{invite_link}\n\n"
        f"{warning_text}",
        parse_mode="Markdown",
        reply_markup=registration_done_keyboard(invite_link),
    )


# ─── Cancel ───────────────────────────────────────────────────

async def cancel_registration(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            "❌ Registration cancelled. Type /start to begin again."
        )
    else:
        await update.message.reply_text(
            "❌ Registration cancelled. Type /start to begin again.",
            reply_markup=ReplyKeyboardRemove(),
        )
    ctx.user_data.clear()
    return ConversationHandler.END


# ─── Build ConversationHandler ────────────────────────────────

def build_onboarding_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[CommandHandler("start", cmd_start, filters.ChatType.PRIVATE)],
        states={
            ASK_MC_USERNAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, got_mc_username),
            ],
            ASK_EDITION: [
                CallbackQueryHandler(got_edition, pattern="^ed_"),
            ],
            ASK_GENDER: [
                CallbackQueryHandler(got_gender, pattern="^gender_"),
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel_registration),
            CallbackQueryHandler(cancel_registration, pattern="^cancel_reg$"),
        ],
        allow_reentry=True,
        persistent=False,
    )
