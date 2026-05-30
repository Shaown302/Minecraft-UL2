-- ============================================================
--  MineBOT v2 — Supabase PostgreSQL Schema
--  Run this in your Supabase SQL Editor
-- ============================================================

-- Enable UUID generation
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ─────────────────────────────────────────
--  USERS
-- ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    telegram_id         BIGINT UNIQUE NOT NULL,
    username            TEXT,
    first_name          TEXT NOT NULL,
    last_name           TEXT,
    email               TEXT,
    minecraft_username  TEXT NOT NULL,
    minecraft_edition   TEXT,
    gender              TEXT,
    country             TEXT,
    bio                 TEXT,
    join_date           TIMESTAMPTZ DEFAULT NOW(),
    is_banned           BOOLEAN DEFAULT FALSE,
    is_muted            BOOLEAN DEFAULT FALSE,
    ban_reason          TEXT,
    mute_until          TIMESTAMPTZ,
    warn_count          INT DEFAULT 0,
    is_verified         BOOLEAN DEFAULT FALSE,
    invite_link         TEXT,
    invite_used         BOOLEAN DEFAULT FALSE,
    registration_state  TEXT DEFAULT 'pending',
    notes               TEXT,
    last_seen           TIMESTAMPTZ DEFAULT NOW(),
    message_count       INT DEFAULT 0,
    xp                  INT DEFAULT 0,
    level               INT DEFAULT 1,
    achievements        JSONB DEFAULT '[]',
    created_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_telegram_id ON users(telegram_id);
CREATE INDEX IF NOT EXISTS idx_users_minecraft_username ON users(minecraft_username);
CREATE INDEX IF NOT EXISTS idx_users_is_banned ON users(is_banned);
CREATE INDEX IF NOT EXISTS idx_users_is_verified ON users(is_verified);
CREATE INDEX IF NOT EXISTS idx_users_xp ON users(xp DESC);

-- ─────────────────────────────────────────
--  GROUP SETTINGS  (key-value store)
-- ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS group_settings (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    key         TEXT UNIQUE NOT NULL,
    value       TEXT NOT NULL,
    updated_at  TIMESTAMPTZ DEFAULT NOW(),
    updated_by  BIGINT
);

-- Seed defaults
INSERT INTO group_settings (key, value) VALUES
    ('server_ip',        'NOT_SET'),
    ('group_id',         'NOT_SET'),
    ('admin_ids',        '7333244376'),
    ('welcome_template', 'Welcome to the server, {first_name}! 🎮\nYour Minecraft username: **{minecraft_username}**\nYou are member #{member_count}. Have fun!'),
    ('ip_delete_seconds','120'),
    ('max_warns',        '3'),
    ('bot_active',       'true'),
    ('admin_password',   'changeme123'),
    ('rules',            '📜 *Server Rules*\n\n1. Be respectful to everyone\n2. No griefing or stealing\n3. No hacking or cheating clients\n4. Keep chat clean and friendly\n5. Listen to admins\n\nHave fun and happy mining! ⛏️')
ON CONFLICT (key) DO NOTHING;

-- ─────────────────────────────────────────
--  WARNINGS
-- ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS warnings (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    telegram_id BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    warned_by   BIGINT NOT NULL,
    reason      TEXT,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_warnings_telegram_id ON warnings(telegram_id);

-- ─────────────────────────────────────────
--  AUDIT LOG
-- ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS audit_log (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    action          TEXT NOT NULL,
    performed_by    BIGINT NOT NULL,
    target_user_id  BIGINT,
    details         JSONB DEFAULT '{}',
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_log_created_at ON audit_log(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_log_target_user_id ON audit_log(target_user_id);

-- ─────────────────────────────────────────
--  ADMIN SESSIONS  (for dashboard login)
-- ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS admin_sessions (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    admin_id    BIGINT NOT NULL,
    token       TEXT UNIQUE NOT NULL,
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    expires_at  TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_admin_sessions_token ON admin_sessions(token);

-- ─────────────────────────────────────────
--  IP BROADCAST LOG  (track sent messages)
-- ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS ip_broadcasts (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id      BIGINT NOT NULL,
    chat_id         BIGINT NOT NULL,
    triggered_by    BIGINT,
    sent_at         TIMESTAMPTZ DEFAULT NOW(),
    deleted_at      TIMESTAMPTZ
);

-- ─────────────────────────────────────────
--  REPORTS
-- ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS reports (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reporter_id     BIGINT NOT NULL,
    reported_id     BIGINT NOT NULL,
    reason          TEXT NOT NULL,
    chat_id         BIGINT,
    message_id      BIGINT,
    status          TEXT DEFAULT 'pending',  -- pending | resolved | dismissed
    resolved_by     BIGINT,
    resolved_at     TIMESTAMPTZ,
    admin_note      TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_reports_status ON reports(status);
CREATE INDEX IF NOT EXISTS idx_reports_reported_id ON reports(reported_id);

-- ─────────────────────────────────────────
--  SERVER STATUS HISTORY
-- ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS server_status (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ip          TEXT NOT NULL,
    set_by      BIGINT NOT NULL,
    note        TEXT,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

-- ─────────────────────────────────────────
--  ACHIEVEMENTS
-- ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS user_achievements (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    telegram_id     BIGINT NOT NULL,
    achievement     TEXT NOT NULL,
    description     TEXT,
    awarded_at      TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(telegram_id, achievement)
);

CREATE INDEX IF NOT EXISTS idx_achievements_telegram_id ON user_achievements(telegram_id);

-- ─────────────────────────────────────────
--  ROW LEVEL SECURITY
-- ─────────────────────────────────────────

ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE group_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE warnings ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE admin_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE ip_broadcasts ENABLE ROW LEVEL SECURITY;
ALTER TABLE reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE server_status ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_achievements ENABLE ROW LEVEL SECURITY;

-- Service role full access (bot backend)
CREATE POLICY "service_role_all_users"          ON users              FOR ALL TO service_role USING (true) WITH CHECK (true);
CREATE POLICY "service_role_all_settings"       ON group_settings     FOR ALL TO service_role USING (true) WITH CHECK (true);
CREATE POLICY "service_role_all_warnings"       ON warnings           FOR ALL TO service_role USING (true) WITH CHECK (true);
CREATE POLICY "service_role_all_audit"          ON audit_log          FOR ALL TO service_role USING (true) WITH CHECK (true);
CREATE POLICY "service_role_all_sessions"       ON admin_sessions     FOR ALL TO service_role USING (true) WITH CHECK (true);
CREATE POLICY "service_role_all_broadcasts"     ON ip_broadcasts      FOR ALL TO service_role USING (true) WITH CHECK (true);
CREATE POLICY "service_role_all_reports"        ON reports            FOR ALL TO service_role USING (true) WITH CHECK (true);
CREATE POLICY "service_role_all_server_status"  ON server_status      FOR ALL TO service_role USING (true) WITH CHECK (true);
CREATE POLICY "service_role_all_achievements"   ON user_achievements  FOR ALL TO service_role USING (true) WITH CHECK (true);

-- Anon read & write access (for dashboard)
CREATE POLICY "anon_read_users_safe"    ON users              FOR SELECT TO anon USING (true);
CREATE POLICY "anon_update_users"       ON users              FOR UPDATE TO anon USING (true) WITH CHECK (true);
CREATE POLICY "anon_delete_users"       ON users              FOR DELETE TO anon USING (true);

CREATE POLICY "anon_read_settings"      ON group_settings     FOR SELECT TO anon USING (true);
CREATE POLICY "anon_update_settings"    ON group_settings     FOR UPDATE TO anon USING (true) WITH CHECK (true);
CREATE POLICY "anon_insert_settings"    ON group_settings     FOR INSERT TO anon WITH CHECK (true);

CREATE POLICY "anon_read_warnings"      ON warnings           FOR SELECT TO anon USING (true);
CREATE POLICY "anon_insert_warnings"    ON warnings           FOR INSERT TO anon WITH CHECK (true);
CREATE POLICY "anon_delete_warnings"    ON warnings           FOR DELETE TO anon USING (true);

CREATE POLICY "anon_read_audit"         ON audit_log          FOR SELECT TO anon USING (true);
CREATE POLICY "anon_insert_audit"        ON audit_log          FOR INSERT TO anon WITH CHECK (true);

CREATE POLICY "anon_read_sessions"      ON admin_sessions     FOR SELECT TO anon USING (expires_at > NOW());
CREATE POLICY "anon_insert_sessions"    ON admin_sessions     FOR INSERT TO anon WITH CHECK (true);
CREATE POLICY "anon_delete_sessions"    ON admin_sessions     FOR DELETE TO anon USING (true);

CREATE POLICY "anon_read_reports"       ON reports            FOR SELECT TO anon USING (true);
CREATE POLICY "anon_update_reports"     ON reports            FOR UPDATE TO anon USING (true) WITH CHECK (true);

CREATE POLICY "anon_read_server_status" ON server_status      FOR SELECT TO anon USING (true);
CREATE POLICY "anon_read_achievements"  ON user_achievements  FOR SELECT TO anon USING (true);

-- ─────────────────────────────────────────
--  HELPER FUNCTIONS
-- ─────────────────────────────────────────

-- Auto-update updated_at for group_settings
CREATE OR REPLACE FUNCTION update_settings_timestamp()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER settings_updated_at
    BEFORE UPDATE ON group_settings
    FOR EACH ROW EXECUTE FUNCTION update_settings_timestamp();

-- Get aggregate user stats (v2 — with gender + reports)
CREATE OR REPLACE FUNCTION get_user_stats()
RETURNS JSON AS $$
DECLARE result JSON;
BEGIN
    SELECT json_build_object(
        'total_users',      (SELECT COUNT(*) FROM users),
        'verified_users',   (SELECT COUNT(*) FROM users WHERE is_verified = TRUE),
        'banned_users',     (SELECT COUNT(*) FROM users WHERE is_banned = TRUE),
        'muted_users',      (SELECT COUNT(*) FROM users WHERE is_muted = TRUE AND mute_until > NOW()),
        'new_today',        (SELECT COUNT(*) FROM users WHERE created_at >= NOW() - INTERVAL '1 day'),
        'new_this_week',    (SELECT COUNT(*) FROM users WHERE created_at >= NOW() - INTERVAL '7 days'),
        'male_count',       (SELECT COUNT(*) FROM users WHERE gender = 'Male'),
        'female_count',     (SELECT COUNT(*) FROM users WHERE gender = 'Female'),
        'pending_reports',  (SELECT COUNT(*) FROM reports WHERE status = 'pending'),
        'total_xp',         (SELECT COALESCE(SUM(xp), 0) FROM users)
    ) INTO result;
    RETURN result;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

-- Leaderboard: top players by XP
CREATE OR REPLACE FUNCTION get_leaderboard(lim INT DEFAULT 10)
RETURNS JSON AS $$
DECLARE result JSON;
BEGIN
    SELECT json_agg(row_to_json(t)) INTO result
    FROM (
        SELECT
            telegram_id,
            first_name,
            minecraft_username,
            message_count,
            xp,
            level,
            gender
        FROM users
        WHERE registration_state = 'complete'
          AND is_banned = FALSE
        ORDER BY xp DESC, message_count DESC
        LIMIT lim
    ) t;
    RETURN COALESCE(result, '[]'::json);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;
