-- ═══════════════════════════════════════════════════════════════════════════════
-- Sequence Table Migration
-- ═══════════════════════════════════════════════════════════════════════════════
-- Creates the sequences table for storing email sequences linked to contacts and campaigns.
-- Relationships:
--   - Company (1) has many (0..*) Contacts
--   - Contact (1) has many (0..*) Sequences
--   - Campaign (1) has many (0..*) Sequences
--   - Sequence (1) has many (0..*) Emails
-- ═══════════════════════════════════════════════════════════════════════════════


-- ═══════════════════════════════════════════════════════════════════════════════
-- CREATE SEQUENCES TABLE
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS sequences (
    id SERIAL PRIMARY KEY,
    contact_id INTEGER NOT NULL REFERENCES contacts(id_contact) ON DELETE CASCADE,
    campaign_id VARCHAR(50) NOT NULL REFERENCES campaigns(id_campaign) ON DELETE CASCADE,
    status VARCHAR(20) DEFAULT 'draft' NOT NULL CHECK (
        status IN ('draft', 'scheduled', 'validated', 'active', 'completed', 'interrupted')
    ),
    quality_score INTEGER CHECK (quality_score >= 0 AND quality_score <= 100),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL,
    started_at TIMESTAMP,
    completed_at TIMESTAMP
);

-- Create indexes for common queries
CREATE INDEX IF NOT EXISTS idx_sequences_contact_id ON sequences(contact_id);
CREATE INDEX IF NOT EXISTS idx_sequences_campaign_id ON sequences(campaign_id);
CREATE INDEX IF NOT EXISTS idx_sequences_status ON sequences(status);
CREATE INDEX IF NOT EXISTS idx_sequences_created_at ON sequences(created_at);
CREATE INDEX IF NOT EXISTS idx_sequences_started_at ON sequences(started_at);


-- ═══════════════════════════════════════════════════════════════════════════════
-- VERIFICATION QUERIES
-- ═══════════════════════════════════════════════════════════════════════════════

-- Check sequences table
SELECT 'Sequences table created' as status, COUNT(*) as sequence_count FROM sequences;

-- Sample query: Get sequences for a contact
-- SELECT id, campaign_id, status, quality_score, created_at
-- FROM sequences
-- WHERE contact_id = 1
-- ORDER BY created_at DESC;

-- Sample query: Get sequences for a campaign
-- SELECT id, contact_id, status, quality_score
-- FROM sequences
-- WHERE campaign_id = 'camp_abc123'
-- ORDER BY created_at DESC;

-- Sample query: Get active sequences
-- SELECT id, contact_id, campaign_id, quality_score
-- FROM sequences
-- WHERE status = 'active'
-- ORDER BY started_at DESC;
