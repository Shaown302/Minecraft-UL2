-- ==============================================================================
-- MineBOT Database Migration v4
-- Seeds default admin_ids key and adds missing RLS write policies for anon role
-- ==============================================================================

-- 1. Seed default admin_ids in group_settings (default to the current owner ID)
INSERT INTO group_settings (key, value)
VALUES ('admin_ids', '7333244376')
ON CONFLICT (key) DO NOTHING;

-- 2. Add write policies for 'anon' role (Admin Dashboard)

-- admin_sessions: Allow anon to create and delete sessions
CREATE POLICY anon_insert_sessions ON admin_sessions FOR INSERT TO anon WITH CHECK (true);
CREATE POLICY anon_delete_sessions ON admin_sessions FOR DELETE TO anon USING (true);

-- users: Allow anon to update user records (ban, mute, verify, notes, etc.) and delete (purge unverified)
CREATE POLICY anon_update_users ON users FOR UPDATE TO anon USING (true) WITH CHECK (true);
CREATE POLICY anon_delete_users ON users FOR DELETE TO anon USING (true);

-- warnings: Allow anon to issue warnings and delete warnings
CREATE POLICY anon_insert_warnings ON warnings FOR INSERT TO anon WITH CHECK (true);
CREATE POLICY anon_delete_warnings ON warnings FOR DELETE TO anon USING (true);

-- audit_log: Allow anon to write audit logs
CREATE POLICY anon_insert_audit ON audit_log FOR INSERT TO anon WITH CHECK (true);

-- group_settings: Allow anon to update settings (IP, welcome message, etc.)
CREATE POLICY anon_update_settings ON group_settings FOR UPDATE TO anon USING (true) WITH CHECK (true);
CREATE POLICY anon_insert_settings ON group_settings FOR INSERT TO anon WITH CHECK (true);

-- reports: Allow anon to resolve reports
CREATE POLICY anon_update_reports ON reports FOR UPDATE TO anon USING (true) WITH CHECK (true);

-- Done! ✅
