#!/usr/bin/env python3
"""
Quick diagnostic script to check if the campaign and companies exist in the database.
Run this in the backend venv:
  python debug_campaign.py <campaign_id>
Example:
  python debug_campaign.py camp_cea64341f06a
"""

import sys
from db.database import SessionLocal
from db.models.campaign import Campaign as CampaignModel
from db.models.company import Company as CompanyModel

def check_campaign(campaign_id: str):
    db = SessionLocal()
    
    print(f"\n🔍 Checking campaign: {campaign_id}\n")
    
    # Check if campaign exists
    campaign = db.query(CampaignModel).filter(
        CampaignModel.id_campaign == campaign_id
    ).first()
    
    if not campaign:
        print(f"❌ Campaign NOT found in database")
        print(f"   Try listing all campaigns:")
        all_campaigns = db.query(CampaignModel).all()
        if all_campaigns:
            print(f"   Available campaigns:")
            for c in all_campaigns[:10]:
                print(f"     - {c.id_campaign} (status: {c.status})")
        else:
            print(f"   No campaigns exist at all!")
        db.close()
        return False
    
    print(f"✓ Campaign found:")
    print(f"   ID: {campaign.id_campaign}")
    print(f"   Status: {campaign.status}")
    print(f"   Service: {campaign.service}")
    
    # Check companies for this campaign
    companies = list(campaign.companies)
    print(f"\n  Companies linked to campaign: {len(companies)}")
    
    if not companies:
        print(f"   ⚠️  NO COMPANIES for this campaign!")
        print(f"   → The campaign might not have been launched yet, or the pipeline failed")
        db.close()
        return False
    
    for i, company in enumerate(companies[:5], 1):
        contacts_count = len(company.contacts) if company.contacts else 0
        print(f"   {i}. {company.name} (ID: {company.id_company}, contacts: {contacts_count})")
    
    if len(companies) > 5:
        print(f"   ... and {len(companies) - 5} more")
    
    db.close()
    return True

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python debug_campaign.py <campaign_id>")
        print("Example: python debug_campaign.py camp_cea64341f06a")
        sys.exit(1)
    
    campaign_id = sys.argv[1]
    success = check_campaign(campaign_id)
    sys.exit(0 if success else 1)
