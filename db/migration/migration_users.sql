-- ═══════════════════════════════════════════════════════════════════════════════
-- Users Table Migration
-- ═══════════════════════════════════════════════════════════════════════════════
-- Run this if you created the DB via SQL migrations instead of init_db.py.
-- If you already ran init_db.py after adding the User model, this is a no-op
-- (CREATE TABLE IF NOT EXISTS is idempotent).
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS users (
    id              SERIAL PRIMARY KEY,
    email           VARCHAR(255) UNIQUE NOT NULL,
    -- bcrypt hash — never the plain-text password
    hashed_password VARCHAR(255) NOT NULL,
    role            VARCHAR(20)  NOT NULL DEFAULT 'admin',
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);

-- Verification
SELECT 'Users table ready' AS status, COUNT(*) AS user_count FROM users;
