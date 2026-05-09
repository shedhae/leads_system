-- Migration: Create campaign_insights table
-- Stores LLM-generated feedback derived from campaign_metrics + global metrics.
-- id_campaign is NULLABLE: NULL = global insight, non-NULL = per-campaign insight.
-- Multiple rows per campaign are allowed (history of insight runs); the latest
-- row by created_at is the one Agent 4 consumes.

CREATE TABLE IF NOT EXISTS campaign_insights (
    id              SERIAL PRIMARY KEY,

    id_campaign     VARCHAR(50) NULL
                        REFERENCES campaigns(id_campaign) ON DELETE CASCADE,

    -- LLM output (strict shape — validated by Pydantic before insert)
    problems        JSONB NOT NULL DEFAULT '[]'::jsonb,
    insights        JSONB NOT NULL DEFAULT '[]'::jsonb,
    recommendations JSONB NOT NULL DEFAULT '[]'::jsonb,
    top_patterns    JSONB NOT NULL DEFAULT '{}'::jsonb,

    created_at      TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_campaign_insights_id_campaign
    ON campaign_insights(id_campaign);

CREATE INDEX IF NOT EXISTS idx_campaign_insights_created_at
    ON campaign_insights(created_at DESC);
