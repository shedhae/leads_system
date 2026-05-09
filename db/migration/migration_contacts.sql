-- ═══════════════════════════════════════════════════════════════════════════════
-- Contact Table Migration
-- ═══════════════════════════════════════════════════════════════════════════════
-- Creates the contacts table for storing decision-maker contacts at companies.
-- ═══════════════════════════════════════════════════════════════════════════════


-- ═══════════════════════════════════════════════════════════════════════════════
-- CREATE CONTACTS TABLE
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS contacts (
    id_contact SERIAL PRIMARY KEY,
    id_company INTEGER NOT NULL REFERENCES companies(id_company) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    title VARCHAR(255) NOT NULL,
    linkedin_url VARCHAR(500) UNIQUE,
    mail_address VARCHAR(255) NOT NULL UNIQUE,
    company_name VARCHAR(255) NOT NULL,
    status VARCHAR(20) DEFAULT 'pending' NOT NULL CHECK (status IN ('pending', 'contacted')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL
);

-- Create indexes for common queries
CREATE INDEX IF NOT EXISTS idx_contacts_id_company ON contacts(id_company);
CREATE INDEX IF NOT EXISTS idx_contacts_mail_address ON contacts(mail_address);
CREATE INDEX IF NOT EXISTS idx_contacts_status ON contacts(status);
CREATE INDEX IF NOT EXISTS idx_contacts_name ON contacts(name);
CREATE INDEX IF NOT EXISTS idx_contacts_title ON contacts(title);
CREATE INDEX IF NOT EXISTS idx_contacts_company_name ON contacts(company_name);
CREATE INDEX IF NOT EXISTS idx_contacts_created_at ON contacts(created_at);


-- ═══════════════════════════════════════════════════════════════════════════════
-- SAMPLE DATA
-- ═══════════════════════════════════════════════════════════════════════════════

-- Insert sample contacts for existing companies
-- Note: First, create some companies if they don't exist
INSERT INTO contacts (id_company, name, title, mail_address, company_name, linkedin_url, status)
SELECT 
    c.id_company,
    'John Smith',
    'Chief Technology Officer',
    'john.smith@' || c.domain,
    c.name,
    'https://linkedin.com/in/johnsmith',
    'pending'
FROM companies c
WHERE c.name = 'TechCorp Inc'
ON CONFLICT (mail_address) DO NOTHING;

INSERT INTO contacts (id_company, name, title, mail_address, company_name, linkedin_url, status)
SELECT 
    c.id_company,
    'Sarah Johnson',
    'Head of Engineering',
    'sarah.johnson@' || c.domain,
    c.name,
    'https://linkedin.com/in/sarahjohnson',
    'pending'
FROM companies c
WHERE c.name = 'StartupXYZ'
ON CONFLICT (mail_address) DO NOTHING;

INSERT INTO contacts (id_company, name, title, mail_address, company_name, linkedin_url, status)
SELECT 
    c.id_company,
    'Michael Brown',
    'VP Sales',
    'michael.brown@' || c.domain,
    c.name,
    'https://linkedin.com/in/michaelbrown',
    'contacted'
FROM companies c
WHERE c.name = 'GlobalServices Ltd'
ON CONFLICT (mail_address) DO NOTHING;


-- ═══════════════════════════════════════════════════════════════════════════════
-- VERIFICATION QUERIES
-- ═══════════════════════════════════════════════════════════════════════════════

-- Check contacts table
SELECT 'Contacts table created' as status, COUNT(*) as contact_count FROM contacts;

-- Sample query: Get all contacts for a company
-- SELECT c.id_contact, c.name, c.title, c.mail_address, c.status
-- FROM contacts c
-- WHERE c.id_company = 1
-- ORDER BY c.created_at DESC;

-- Sample query: Get pending contacts
-- SELECT id_contact, name, title, company_name, mail_address
-- FROM contacts
-- WHERE status = 'pending'
-- ORDER BY created_at DESC;

-- Sample query: Get contacts by title
-- SELECT id_contact, name, company_name, mail_address
-- FROM contacts
-- WHERE title ILIKE '%CEO%' OR title ILIKE '%CTO%'
-- ORDER BY created_at DESC;

-- Sample query: Get contacted contacts count per company
-- SELECT 
--     c.company_name,
--     COUNT(*) as total_contacts,
--     SUM(CASE WHEN status = 'contacted' THEN 1 ELSE 0 END) as contacted_count
-- FROM contacts c
-- GROUP BY c.company_name
-- ORDER BY contacted_count DESC;
