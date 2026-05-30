# ─────────────────────────────────────────────────────────────
#  utils/helpers.py  — Shared utilities for MineBOT
# ─────────────────────────────────────────────────────────────
import os
import re
from datetime import datetime, timezone, timedelta
from typing import Optional

ADMIN_IDS: list[int] = [
    int(x.strip()) for x in os.environ.get("ADMIN_IDS", "").split(",") if x.strip()
]

# ─── Validation ───────────────────────────────────────────────

MC_USERNAME_RE = re.compile(r'^[a-zA-Z0-9_]{3,16}$')
EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')

IP_TRIGGER_RE = re.compile(
    r'\b(ip|server\s*ip|server\s*address|what.{0,10}ip|give.{0,10}ip|'
    r'the\s*ip|join\s*ip|mc\s*ip|minecraft\s*ip|how\s*to\s*join)\b',
    re.IGNORECASE
)


def is_valid_minecraft_username(name: str) -> bool:
    return bool(MC_USERNAME_RE.match(name))


def is_valid_email(email: str) -> bool:
    return bool(EMAIL_RE.match(email))


def is_ip_request(text: str) -> bool:
    return bool(IP_TRIGGER_RE.search(text))


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


# ─── Duration parsing ─────────────────────────────────────────

DURATION_RE = re.compile(r'^(\d+)([smhd])$', re.IGNORECASE)

def parse_duration(text: str) -> Optional[timedelta]:
    """Parse '30m', '2h', '1d', '60s' into timedelta."""
    m = DURATION_RE.match(text.strip())
    if not m:
        return None
    value, unit = int(m.group(1)), m.group(2).lower()
    return {
        's': timedelta(seconds=value),
        'm': timedelta(minutes=value),
        'h': timedelta(hours=value),
        'd': timedelta(days=value),
    }[unit]


def mute_until_from_duration(text: str) -> Optional[datetime]:
    delta = parse_duration(text)
    if not delta:
        return None
    return datetime.now(timezone.utc) + delta


# ─── Text formatting ──────────────────────────────────────────

def fmt_datetime(dt_str: Optional[str]) -> str:
    if not dt_str:
        return "N/A"
    try:
        dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
        return dt.strftime("%d %b %Y, %H:%M UTC")
    except Exception:
        return dt_str


def fmt_user_card(user: dict, is_admin_viewer: bool = False) -> str:
    """Format user info for /info command."""
    full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
    if user.get('username'):
        full_name += f" (@{user['username']})"

    gender_str = user.get("gender", "Unknown")
    gender_icon = ""
    if gender_str == "Male":
        gender_icon = "♂️"
    elif gender_str == "Female":
        gender_icon = "♀️"

    lines = [
        f"👤 *User Info*",
        f"━━━━━━━━━━━━━━━━━━",
        f"🏷️ *Name:* {full_name}",
        f" ⚥ *Gender:* {gender_str} {gender_icon}".strip(),
        f"⛏️ *Minecraft:* `{user.get('minecraft_username', 'N/A')}`",
        f"🎮 *Edition:* {user.get('minecraft_edition', 'Unknown')}",
        f"🌍 *Country:* {user.get('country') or 'N/A'}",
        f"⭐ *Level:* {user.get('level', 1)} ({user.get('xp', 0)} XP)",
        f"📅 *Joined:* {fmt_datetime(user.get('join_date'))}",
        f"⚠️ *Warnings:* {user.get('warn_count', 0)}",
        f"✅ *Verified:* {'Yes' if user.get('is_verified') else 'No'}",
    ]

    status_parts = []
    if user.get("is_banned"):
        status_parts.append("🔴 BANNED")
    if user.get("is_muted"):
        status_parts.append("🔇 MUTED")
    if status_parts:
        lines.append(f"🚫 *Status:* {', '.join(status_parts)}")

    if is_admin_viewer:
        lines += [
            f"\n🔐 *Admin View*",
            f"━━━━━━━━━━━━━━━━━━",
            f"🆔 *Telegram ID:* `{user.get('telegram_id')}`",
            f"📧 *Email:* {user.get('email') or 'N/A'}",
            f"📝 *Bio:* {user.get('bio') or 'N/A'}",
            f"🔗 *Invite Used:* {'Yes' if user.get('invite_used') else 'No'}",
            f"💬 *Messages:* {user.get('message_count', 0)}",
            f"👁️ *Last Seen:* {fmt_datetime(user.get('last_seen'))}",
        ]
        if user.get("notes"):
            lines.append(f"📋 *Notes:* {user['notes']}")
        if user.get("is_banned") and user.get("ban_reason"):
            lines.append(f"⛔ *Ban Reason:* {user['ban_reason']}")

    return "\n".join(lines)


def build_welcome_message(template: str, user: dict, member_count: int) -> str:
    """Substitute template variables with actual user data."""
    return (
        template
        .replace("{first_name}", user.get("first_name", ""))
        .replace("{last_name}", user.get("last_name", "") or "")
        .replace("{minecraft_username}", user.get("minecraft_username", ""))
        .replace("{username}", f"@{user['username']}" if user.get("username") else "")
        .replace("{join_date}", fmt_datetime(user.get("join_date")))
        .replace("{member_count}", str(member_count))
        .replace("{country}", user.get("country") or "Unknown")
    )


# ─── Keyboards (InlineKeyboardMarkup helpers) ─────────────────

from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def welcome_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Verified Member", callback_data="noop"),
        InlineKeyboardButton("📜 Rules", callback_data="show_rules"),
    ]])


def registration_done_keyboard(invite_link: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🚀 Join Group", url=invite_link)
    ]])


def cancel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("❌ Cancel Registration", callback_data="cancel_reg")
    ]])
