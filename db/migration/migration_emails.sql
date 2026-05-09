-- ═══════════════════════════════════════════════════════════════════════════════
-- Email Table Migration
-- ═══════════════════════════════════════════════════════════════════════════════
-- Creates the emails table for storing email sequences and tracking their status.
-- ═══════════════════════════════════════════════════════════════════════════════


-- ═══════════════════════════════════════════════════════════════════════════════
-- CREATE EMAILS TABLE
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS emails (
    id SERIAL PRIMARY KEY,
    sequence_id INTEGER NOT NULL REFERENCES sequences(id) ON DELETE CASCADE,
    subject VARCHAR(500) NOT NULL,
    body TEXT NOT NULL,
    status VARCHAR(20) DEFAULT 'pending' NOT NULL CHECK (
        status IN (
            'pending', 'scheduled', 'processing', 'sent',
            'delivered', 'opened', 'clicked', 'replied', 'failed'
        )
    ),
    delay_days INTEGER DEFAULT 0 NOT NULL,
    scheduled_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL,
    sent_at TIMESTAMP,
    delivered_at TIMESTAMP,
    opened_at TIMESTAMP,
    clicked_at TIMESTAMP,
    replied_at TIMESTAMP,
    attempts INTEGER DEFAULT 0 NOT NULL,
    max_attempts INTEGER DEFAULT 3 NOT NULL,
    last_attempt_at TIMESTAMP,
    is_processing BOOLEAN DEFAULT FALSE NOT NULL
);

-- Create indexes for common queries
CREATE INDEX IF NOT EXISTS idx_emails_sequence_id ON emails(sequence_id);
CREATE INDEX IF NOT EXISTS idx_emails_status ON emails(status);
CREATE INDEX IF NOT EXISTS idx_emails_scheduled_at ON emails(scheduled_at);
CREATE INDEX IF NOT EXISTS idx_emails_created_at ON emails(created_at);
CREATE INDEX IF NOT EXISTS idx_emails_sent_at ON emails(sent_at);
CREATE INDEX IF NOT EXISTS idx_emails_opened_at ON emails(opened_at);
CREATE INDEX IF NOT EXISTS idx_emails_clicked_at ON emails(clicked_at);
CREATE INDEX IF NOT EXISTS idx_emails_replied_at ON emails(replied_at);
CREATE INDEX IF NOT EXISTS idx_emails_status_sent_at ON emails(status, sent_at);
CREATE INDEX IF NOT EXISTS idx_emails_status_scheduled_at ON emails(status, scheduled_at);


-- ═══════════════════════════════════════════════════════════════════════════════
-- VERIFICATION QUERIES
-- ═══════════════════════════════════════════════════════════════════════════════

-- Check emails table
SELECT 'Emails table created' as status, COUNT(*) as email_count FROM emails;

-- Sample query: Get emails for a sequence
-- SELECT id, subject, status, delay_days, sent_at, opened_at, clicked_at
-- FROM emails
-- WHERE sequence_id = 1
-- ORDER BY created_at ASC;

-- Sample query: Get pending emails
-- SELECT id, sequence_id, subject, status
-- FROM emails
-- WHERE status = 'pending'
-- ORDER BY created_at ASC;

-- Sample query: Get opened emails
-- SELECT id, sequence_id, subject, opened_at
-- FROM emails
-- WHERE opened_at IS NOT NULL
-- ORDER BY opened_at DESC;

-- Sample query: Get engagement metrics for a sequence
-- SELECT 
--     COUNT(*) as total_emails,
--     SUM(CASE WHEN status != 'pending' THEN 1 ELSE 0 END) as sent,
--     SUM(CASE WHEN opened_at IS NOT NULL THEN 1 ELSE 0 END) as opened,
--     SUM(CASE WHEN clicked_at IS NOT NULL THEN 1 ELSE 0 END) as clicked,
--     SUM(CASE WHEN replied_at IS NOT NULL THEN 1 ELSE 0 END) as replied
-- FROM emails
-- WHERE sequence_id = 1;
