-- ═══════════════════════════════════════════════════════════════════════════════
-- Email Replies Table Migration
-- ═══════════════════════════════════════════════════════════════════════════════
-- Stores inbound replies from prospects, delivered via Postmark webhook.
-- Each row links a client reply back to the specific email that triggered it.
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS email_replies (
    id          SERIAL PRIMARY KEY,

    -- Which of our sent emails triggered this reply
    email_id    INTEGER NOT NULL REFERENCES emails(id) ON DELETE CASCADE,

    -- Denormalized for faster queries (avoids joining emails → sequences)
    sequence_id INTEGER NOT NULL REFERENCES sequences(id) ON DELETE CASCADE,

    from_address VARCHAR(255) NOT NULL,
    subject      VARCHAR(500),
    body         TEXT,

    -- When Postmark delivered the webhook (i.e. when reply was received)
    received_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL,

    -- Postmark MessageID of the reply (used for threading / deduplication)
    thread_id    VARCHAR(255)
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_email_replies_email_id    ON email_replies(email_id);
CREATE INDEX IF NOT EXISTS idx_email_replies_sequence_id ON email_replies(sequence_id);
CREATE INDEX IF NOT EXISTS idx_email_replies_received_at ON email_replies(received_at);
CREATE INDEX IF NOT EXISTS idx_email_replies_thread_id   ON email_replies(thread_id);


-- ═══════════════════════════════════════════════════════════════════════════════
-- VERIFICATION
-- ═══════════════════════════════════════════════════════════════════════════════

SELECT 'email_replies table created' AS status, COUNT(*) AS reply_count FROM email_replies;
