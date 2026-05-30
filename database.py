# ─────────────────────────────────────────────────────────────
#  database.py  — All Supabase operations for MineBOT v2
# ─────────────────────────────────────────────────────────────
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from supabase import create_client, Client
from dotenv import load_dotenv

load_dotenv()

_supabase_url: str = os.environ.get("SUPABASE_URL", "")
_supabase_key: str = os.environ.get("SUPABASE_SERVICE_KEY", "")

if not _supabase_url or not _supabase_key:
    import logging
    logging.getLogger(__name__).critical(
        "FATAL: SUPABASE_URL and SUPABASE_SERVICE_KEY must be set in environment variables!"
    )

db: Client = create_client(_supabase_url, _supabase_key) if (_supabase_url and _supabase_key) else None  # type: ignore


# ═══════════════════════════════════════════════════════════════
#  USER OPERATIONS
# ═══════════════════════════════════════════════════════════════

def get_user(telegram_id: int) -> Optional[dict]:
    """Fetch a user by Telegram ID."""
    res = db.table("users").select("*").eq("telegram_id", telegram_id).maybe_single().execute()
    return res.data if res else None


def get_user_by_mc(minecraft_username: str) -> Optional[dict]:
    """Fetch a user by their Minecraft username (case-insensitive)."""
    res = (
        db.table("users")
        .select("*")
        .ilike("minecraft_username", minecraft_username)
        .maybe_single()
        .execute()
    )
    return res.data if res else None


def create_user(telegram_id: int, first_name: str, minecraft_username: str, username: Optional[str] = None) -> dict:
    """Create a new user record with minimal data."""
    payload = {
        "telegram_id": telegram_id,
        "first_name": first_name,
        "username": username,
        "minecraft_username": minecraft_username,
        "registration_state": "started",
    }
    res = db.table("users").insert(payload).execute()
    return res.data[0]


def update_user(telegram_id: int, **fields) -> dict:
    """Update any fields on a user row."""
    res = (
        db.table("users")
        .update(fields)
        .eq("telegram_id", telegram_id)
        .execute()
    )
    return res.data[0] if res.data else {}


def upsert_user(telegram_id: int, **fields) -> dict:
    """Insert or update a user record."""
    payload = {"telegram_id": telegram_id, **fields}
    res = db.table("users").upsert(payload, on_conflict="telegram_id").execute()
    return res.data[0] if res.data else {}


def user_exists(telegram_id: int) -> bool:
    """Check if a user record exists."""
    res = (
        db.table("users")
        .select("telegram_id")
        .eq("telegram_id", telegram_id)
        .execute()
    )
    return bool(res.data)


def is_registered(telegram_id: int) -> bool:
    """Check if user has completed registration."""
    res = (
        db.table("users")
        .select("registration_state")
        .eq("telegram_id", telegram_id)
        .maybe_single()
        .execute()
    )
    if not res or not res.data:
        return False
    return res.data.get("registration_state") == "complete"


def get_all_users(limit: int = 500, offset: int = 0) -> list:
    """Fetch all users for admin dashboard."""
    res = (
        db.table("users")
        .select("*")
        .order("created_at", desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    )
    return res.data or []


def search_users(query: str) -> list:
    """Search users by name, MC username, or telegram ID."""
    # Try numeric first (telegram ID)
    results = []
    try:
        tid = int(query)
        r = db.table("users").select("*").eq("telegram_id", tid).execute()
        results = r.data or []
    except ValueError:
        pass

    if not results:
        r = db.table("users").select("*").ilike("minecraft_username", f"%{query}%").execute()
        results = r.data or []
    if not results:
        r = db.table("users").select("*").ilike("first_name", f"%{query}%").execute()
        results = r.data or []

    return results


def delete_user(telegram_id: int) -> bool:
    """Hard delete a user (use with caution)."""
    res = db.table("users").delete().eq("telegram_id", telegram_id).execute()
    return bool(res.data)


def get_user_stats() -> dict:
    """Get aggregate user statistics."""
    res = db.rpc("get_user_stats").execute()
    return res.data or {}


# ═══════════════════════════════════════════════════════════════
#  BAN / MUTE / KICK
# ═══════════════════════════════════════════════════════════════

def ban_user(telegram_id: int, reason: str = "", admin_id: int = 0) -> bool:
    update_user(telegram_id, is_banned=True, ban_reason=reason)
    log_action("BAN", admin_id, telegram_id, {"reason": reason})
    return True


def unban_user(telegram_id: int, admin_id: int = 0) -> bool:
    update_user(telegram_id, is_banned=False, ban_reason=None)
    log_action("UNBAN", admin_id, telegram_id, {})
    return True


def mute_user(telegram_id: int, until: datetime, admin_id: int = 0) -> bool:
    update_user(telegram_id, is_muted=True, mute_until=until.isoformat())
    log_action("MUTE", admin_id, telegram_id, {"until": until.isoformat()})
    return True


def unmute_user(telegram_id: int, admin_id: int = 0) -> bool:
    update_user(telegram_id, is_muted=False, mute_until=None)
    log_action("UNMUTE", admin_id, telegram_id, {})
    return True


def is_banned(telegram_id: int) -> bool:
    res = (
        db.table("users")
        .select("is_banned")
        .eq("telegram_id", telegram_id)
        .maybe_single()
        .execute()
    )
    return bool(res and res.data and res.data.get("is_banned"))


def is_muted(telegram_id: int) -> bool:
    res = (
        db.table("users")
        .select("is_muted, mute_until")
        .eq("telegram_id", telegram_id)
        .maybe_single()
        .execute()
    )
    if not res or not res.data or not res.data.get("is_muted"):
        return False
    mute_until = res.data.get("mute_until")
    if mute_until:
        until_dt = datetime.fromisoformat(mute_until.replace("Z", "+00:00"))
        if until_dt < datetime.now(timezone.utc):
            # Auto-unmute expired
            update_user(telegram_id, is_muted=False, mute_until=None)
            return False
    return True


def reset_user(telegram_id: int, admin_id: int = 0) -> bool:
    """Full reset: clear bans, mutes, warns."""
    update_user(
        telegram_id,
        is_banned=False,
        ban_reason=None,
        is_muted=False,
        mute_until=None,
        warn_count=0,
        notes=None,
    )
    db.table("warnings").delete().eq("telegram_id", telegram_id).execute()
    log_action("RESET_USER", admin_id, telegram_id, {})
    return True


# ═══════════════════════════════════════════════════════════════
#  WARNINGS
# ═══════════════════════════════════════════════════════════════

def add_warning(telegram_id: int, warned_by: int, reason: str = "") -> int:
    """Add warning, increment counter. Returns new warn count."""
    db.table("warnings").insert({
        "telegram_id": telegram_id,
        "warned_by": warned_by,
        "reason": reason,
    }).execute()
    # Increment warn count
    user = get_user(telegram_id)
    new_count = (user.get("warn_count") or 0) + 1
    update_user(telegram_id, warn_count=new_count)
    log_action("WARN", warned_by, telegram_id, {"reason": reason, "warn_count": new_count})
    return new_count


def reset_warnings(telegram_id: int, admin_id: int = 0) -> bool:
    db.table("warnings").delete().eq("telegram_id", telegram_id).execute()
    update_user(telegram_id, warn_count=0)
    log_action("RESET_WARNS", admin_id, telegram_id, {})
    return True


def get_warnings(telegram_id: int) -> list:
    res = (
        db.table("warnings")
        .select("*")
        .eq("telegram_id", telegram_id)
        .order("created_at", desc=True)
        .execute()
    )
    return res.data or []


# ═══════════════════════════════════════════════════════════════
#  GROUP SETTINGS
# ═══════════════════════════════════════════════════════════════

def get_setting(key: str) -> Optional[str]:
    """Get a setting value by key."""
    res = (
        db.table("group_settings")
        .select("value")
        .eq("key", key)
        .maybe_single()
        .execute()
    )
    return res.data["value"] if (res and res.data) else None


def set_setting(key: str, value: str, admin_id: int = 0) -> bool:
    """Upsert a setting."""
    db.table("group_settings").upsert(
        {"key": key, "value": value, "updated_by": admin_id},
        on_conflict="key"
    ).execute()
    return True


def get_server_ip() -> str:
    return get_setting("server_ip") or "NOT_SET"


def set_server_ip(ip: str, admin_id: int = 0) -> bool:
    # Save to IP history
    db.table("server_status").insert({
        "ip": ip,
        "set_by": admin_id,
    }).execute()
    log_action("SET_IP", admin_id, None, {"new_ip": ip})
    return set_setting("server_ip", ip, admin_id)


def get_welcome_template() -> str:
    return get_setting("welcome_template") or "Welcome {first_name}! 🎮"


def get_ip_delete_seconds() -> int:
    val = get_setting("ip_delete_seconds")
    return int(val) if val else 120


def get_rules() -> str:
    """Get server rules from DB."""
    return get_setting("rules") or (
        "📜 *Server Rules*\n\n"
        "1. Be respectful to everyone\n"
        "2. No griefing or stealing\n"
        "3. No hacking or cheating clients\n"
        "4. Keep chat clean and friendly\n"
        "5. Listen to admins\n\n"
        "Have fun and happy mining! ⛏️"
    )


def set_rules(rules_text: str, admin_id: int = 0) -> bool:
    """Set server rules in DB."""
    log_action("SET_RULES", admin_id, None, {"length": len(rules_text)})
    return set_setting("rules", rules_text, admin_id)


# ═══════════════════════════════════════════════════════════════
#  INVITE LINKS
# ═══════════════════════════════════════════════════════════════

def save_invite_link(telegram_id: int, link: str) -> None:
    update_user(telegram_id, invite_link=link, invite_used=False)


def mark_invite_used(telegram_id: int) -> None:
    update_user(telegram_id, invite_used=True, is_verified=True)


# ═══════════════════════════════════════════════════════════════
#  IP BROADCAST TRACKING
# ═══════════════════════════════════════════════════════════════

def log_ip_broadcast(message_id: int, chat_id: int, triggered_by: Optional[int]) -> None:
    db.table("ip_broadcasts").insert({
        "message_id": message_id,
        "chat_id": chat_id,
        "triggered_by": triggered_by,
    }).execute()


def mark_ip_deleted(message_id: int, chat_id: int) -> None:
    from datetime import datetime, timezone
    db.table("ip_broadcasts").update(
        {"deleted_at": datetime.now(timezone.utc).isoformat()}
    ).eq("message_id", message_id).eq("chat_id", chat_id).execute()


# ═══════════════════════════════════════════════════════════════
#  REPORTS
# ═══════════════════════════════════════════════════════════════

def create_report(
    reporter_id: int,
    reported_id: int,
    reason: str,
    chat_id: int = None,
    message_id: int = None,
) -> dict:
    """Create a new user report."""
    payload = {
        "reporter_id": reporter_id,
        "reported_id": reported_id,
        "reason": reason,
    }
    if chat_id:
        payload["chat_id"] = chat_id
    if message_id:
        payload["message_id"] = message_id
    res = db.table("reports").insert(payload).execute()
    return res.data[0] if res.data else {}


def get_reports(status: str = "pending", limit: int = 20) -> list:
    """Get reports filtered by status."""
    res = (
        db.table("reports")
        .select("*")
        .eq("status", status)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return res.data or []


def resolve_report(report_id: str, admin_id: int, note: str = "", dismiss: bool = False) -> bool:
    """Resolve or dismiss a report."""
    status = "dismissed" if dismiss else "resolved"
    db.table("reports").update({
        "status": status,
        "resolved_by": admin_id,
        "resolved_at": datetime.now(timezone.utc).isoformat(),
        "admin_note": note,
    }).eq("id", report_id).execute()
    return True


# ═══════════════════════════════════════════════════════════════
#  LEADERBOARD & XP
# ═══════════════════════════════════════════════════════════════

def get_leaderboard(limit: int = 10) -> list:
    """Get top players by XP."""
    res = db.rpc("get_leaderboard", {"lim": limit}).execute()
    return res.data or []


def add_xp(telegram_id: int, amount: int = 1) -> None:
    """Increment a user's XP and recalculate level."""
    user = get_user(telegram_id)
    if not user:
        return
    new_xp = (user.get("xp") or 0) + amount
    new_level = (new_xp // 100) + 1  # Level up every 100 XP
    new_msg_count = (user.get("message_count") or 0) + 1
    update_user(
        telegram_id,
        xp=new_xp,
        level=new_level,
        message_count=new_msg_count,
        last_seen=datetime.now(timezone.utc).isoformat(),
    )


# ═══════════════════════════════════════════════════════════════
#  AUDIT LOG
# ═══════════════════════════════════════════════════════════════

def log_action(action: str, performed_by: int, target_user_id: Optional[int], details: dict) -> None:
    db.table("audit_log").insert({
        "action": action,
        "performed_by": performed_by,
        "target_user_id": target_user_id,
        "details": details,
    }).execute()


def get_audit_log(limit: int = 50) -> list:
    res = (
        db.table("audit_log")
        .select("*")
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return res.data or []


# ═══════════════════════════════════════════════════════════════
#  ADMIN SESSIONS  (dashboard auth)
# ═══════════════════════════════════════════════════════════════

def create_admin_session(admin_id: int) -> str:
    """Create a 24-hour session token for the dashboard."""
    token = secrets.token_urlsafe(48)
    expires = datetime.now(timezone.utc) + timedelta(hours=24)
    db.table("admin_sessions").insert({
        "admin_id": admin_id,
        "token": token,
        "expires_at": expires.isoformat(),
    }).execute()
    return token


def validate_admin_session(token: str) -> Optional[int]:
    """Returns admin_id if session is valid, else None."""
    res = (
        db.table("admin_sessions")
        .select("admin_id, expires_at")
        .eq("token", token)
        .maybe_single()
        .execute()
    )
    if not res or not res.data:
        return None
    expires_at = datetime.fromisoformat(res.data["expires_at"].replace("Z", "+00:00"))
    if expires_at < datetime.now(timezone.utc):
        return None
    return res.data["admin_id"]


def revoke_admin_session(token: str) -> None:
    db.table("admin_sessions").delete().eq("token", token).execute()


def cleanup_expired_sessions() -> None:
    db.table("admin_sessions").delete().lt(
        "expires_at", datetime.now(timezone.utc).isoformat()
    ).execute()


# ═══════════════════════════════════════════════════════════════
#  LAST SEEN  (passive tracking — legacy, now handled by add_xp)
# ═══════════════════════════════════════════════════════════════

def touch_user(telegram_id: int) -> None:
    """Update last_seen, increment message_count & XP."""
    add_xp(telegram_id, 1)
