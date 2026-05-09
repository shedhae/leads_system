-- ═══════════════════════════════════════════════════════════════════════════════
-- Company Management System Migration
-- ═══════════════════════════════════════════════════════════════════════════════
-- Creates the companies table and campaign_companies association table
-- for many-to-many relationship between campaigns and companies.
-- ═══════════════════════════════════════════════════════════════════════════════


-- ═══════════════════════════════════════════════════════════════════════════════
-- CREATE COMPANIES TABLE
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS companies (
    id_company SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    domain VARCHAR(255) NOT NULL UNIQUE,
    country VARCHAR(100) NOT NULL,
    linkedin_url VARCHAR(500) UNIQUE,
    industry VARCHAR(100) NOT NULL,
    classification VARCHAR(100),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL
);

-- Create indexes for common queries
CREATE INDEX IF NOT EXISTS idx_companies_domain ON companies(domain);
CREATE INDEX IF NOT EXISTS idx_companies_country ON companies(country);
CREATE INDEX IF NOT EXISTS idx_companies_industry ON companies(industry);
CREATE INDEX IF NOT EXISTS idx_companies_classification ON companies(classification);
CREATE INDEX IF NOT EXISTS idx_companies_created_at ON companies(created_at);


-- ═══════════════════════════════════════════════════════════════════════════════
-- CREATE MANY-TO-MANY ASSOCIATION TABLE
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS campaign_companies (
    id_campaign VARCHAR(50) REFERENCES campaigns(id_campaign) ON DELETE CASCADE,
    id_company INTEGER REFERENCES companies(id_company) ON DELETE CASCADE,
    PRIMARY KEY (id_campaign, id_company)
);

-- Create index for efficient lookups
CREATE INDEX IF NOT EXISTS idx_campaign_companies_company ON campaign_companies(id_company);


-- ═══════════════════════════════════════════════════════════════════════════════
-- SAMPLE DATA
-- ═══════════════════════════════════════════════════════════════════════════════

-- Insert sample companies
INSERT INTO companies (name, domain, country, linkedin_url, industry, classification)
VALUES 
    ('TechCorp Inc', 'techcorp.com', 'United States', 'https://linkedin.com/company/techcorp', 'Technology', 'Enterprise'),
    ('StartupXYZ', 'startupxyz.io', 'Canada', 'https://linkedin.com/company/startupxyz', 'Software', 'Startup'),
    ('GlobalServices Ltd', 'globalservices.co.uk', 'United Kingdom', 'https://linkedin.com/company/globalservices', 'Consulting', 'Enterprise'),
    ('FinanceFlow', 'financeflow.de', 'Germany', 'https://linkedin.com/company/financeflow', 'Finance', 'SMB'),
    ('CloudSolutions', 'cloudsolutions.fr', 'France', 'https://linkedin.com/company/cloudsolutions', 'Cloud Computing', 'Enterprise')
ON CONFLICT (domain) DO NOTHING;


-- ═══════════════════════════════════════════════════════════════════════════════
-- VERIFICATION QUERIES
-- ═══════════════════════════════════════════════════════════════════════════════

-- Check companies table
SELECT 'Companies table created' as status, COUNT(*) as company_count FROM companies;

-- Check campaign_companies association table
SELECT 'Campaign-Companies association table created' as status, 
       COALESCE(COUNT(*), 0) as association_count FROM campaign_companies;

-- Sample query: Get campaigns for a company
-- SELECT c.* FROM campaigns c
-- INNER JOIN campaign_companies cc ON c.id_campaign = cc.id_campaign
-- WHERE cc.id_company = 1;

-- Sample query: Get companies in a campaign
-- SELECT comp.* FROM companies comp
-- INNER JOIN campaign_companies cc ON comp.id_company = cc.id_company
-- WHERE cc.id_campaign = 'camp_xxxxx';
