-- ═══════════════════════════════════════════════════════════════════════════════
-- Campaign Metrics Migration
-- ═══════════════════════════════════════════════════════════════════════════════
-- Creates the campaign_metrics table for tracking campaign performance metrics
-- including email engagement rates and conversion tracking.
-- ═══════════════════════════════════════════════════════════════════════════════


-- ═══════════════════════════════════════════════════════════════════════════════
-- CREATE CAMPAIGN METRICS TABLE
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS campaign_metrics (
    id_campaign VARCHAR(50) PRIMARY KEY REFERENCES campaigns(id_campaign) ON DELETE CASCADE,
    
    -- Absolute Metrics
    total_companies INTEGER NOT NULL DEFAULT 0,
    total_contacts INTEGER NOT NULL DEFAULT 0,
    total_sent INTEGER NOT NULL DEFAULT 0,
    total_opened INTEGER NOT NULL DEFAULT 0,
    total_clicked INTEGER NOT NULL DEFAULT 0,
    total_replied INTEGER NOT NULL DEFAULT 0,
    total_converted INTEGER NOT NULL DEFAULT 0,
    
    -- Rate Metrics (percentage: 0-100)
    open_rate FLOAT NOT NULL DEFAULT 0.0,
    click_rate FLOAT NOT NULL DEFAULT 0.0,
    reply_rate FLOAT NOT NULL DEFAULT 0.0,
    conversion_rate FLOAT NOT NULL DEFAULT 0.0,
    
    -- Timestamps
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL
);

-- Create indexes for common queries
CREATE INDEX IF NOT EXISTS idx_campaign_metrics_updated_at ON campaign_metrics(updated_at);


-- ═══════════════════════════════════════════════════════════════════════════════
-- Add Comment for Documentation
-- ═══════════════════════════════════════════════════════════════════════════════

COMMENT ON TABLE campaign_metrics IS 'Stores performance metrics for each campaign including email engagement and conversion rates';
COMMENT ON COLUMN campaign_metrics.id_campaign IS 'Foreign key reference to campaigns table';
COMMENT ON COLUMN campaign_metrics.open_rate IS 'Email open rate as percentage (0-100)';
COMMENT ON COLUMN campaign_metrics.click_rate IS 'Email click rate as percentage (0-100)';
COMMENT ON COLUMN campaign_metrics.reply_rate IS 'Email reply rate as percentage (0-100)';
COMMENT ON COLUMN campaign_metrics.conversion_rate IS 'Lead conversion rate as percentage (0-100)';
