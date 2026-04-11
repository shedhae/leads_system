-- Minimal Database Migration: Add ONLY Agent 2 Classification columns
-- Agent 1 data is passed in-memory, Agent 2 stores results

-- Agent 2: Classification Results (Agent 2 populates these)
ALTER TABLE companies ADD COLUMN IF NOT EXISTS classification VARCHAR;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS classification_confidence FLOAT DEFAULT 0.0;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS classification_reasoning TEXT;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS priority_score INTEGER DEFAULT 0;

-- Create index for fast lookups
CREATE INDEX IF NOT EXISTS idx_companies_classification ON companies(classification);
CREATE INDEX IF NOT EXISTS idx_companies_priority ON companies(priority_score DESC);

-- Verify
SELECT column_name, data_type 
FROM information_schema.columns 
WHERE table_name = 'companies' 
ORDER BY ordinal_position;
