-- ==============================================================================
-- MineBOT Database Migration v3
-- Adds minecraft_edition column to users table
-- ==============================================================================

ALTER TABLE users 
ADD COLUMN IF NOT EXISTS minecraft_edition TEXT;

-- Done! ✅
