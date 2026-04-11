"""
Test script for Apify LinkedIn Profile Scraper API

This actor scrapes LinkedIn profile data (experience, skills, edu, etc.)
Actor ID: TthkVR0ZjJt8gbtRy

Installation:
    pip install apify-client

Configuration:
    1. Get your API token from https://console.apify.com/account/integrations
    2. Add to .env: APIFY_API_TOKEN=<your-token>
"""

from apify_client import ApifyClient
from config.config import settings
import json

# Initialize the ApifyClient with your API token
client = ApifyClient(settings.APIFY_API_TOKEN)

# Actor ID for LinkedIn profile scraper
ACTOR_ID = "TthkVR0ZjJt8gbtRy"

# Test LinkedIn profiles
test_urls = [
    "https://fr.linkedin.com/in/brahim-halmaoui-65bb4b81",
        "https://www.linkedin.com/in/anis-loukil-64a8a04",
        "https://www.linkedin.com/in/sound%C3%A8s-mejdoub-84236911",
        "https://fr.linkedin.com/in/francisco-jarrega-b9b642",
        "https://sg.linkedin.com/in/joekubeyka",
        "https://www.linkedin.com/in/tarak-achich-78878893/",
        "https://www.linkedin.com/in/mousserjerbi",
        "https://www.linkedin.com/in/ericguilhou/",
        "https://www.linkedin.com/in/khaled-ben-abdeljelil-1508a5b",
        "https://www.linkedin.com/in/imed-ben-mimoun-0978601a"
]

print("\n" + "="*75)
print("🔗 Apify LinkedIn Profile Scraper Test")
print("="*75 + "\n")

print(f"📊 Testing with {len(test_urls)} LinkedIn profiles...")
print(f"URLs:")
for url in test_urls:
    print(f"  • {url}")
print()

# Test each profile
for i, profile_url in enumerate(test_urls, 1):
    print(f"\n[{i}/{len(test_urls)}] Scraping: {profile_url}")
    print("─" * 75)
    
    try:
        # Prepare the Actor input
        run_input = {
            "linkedin_profile_url": profile_url
        }
        
        # Run the Actor and wait for it to finish
        print("⏳ Running actor...")
        run = client.actor(ACTOR_ID).call(run_input=run_input)
        print("✅ Actor completed\n")
        
        # Fetch and print Actor results from the run's dataset
        results = []
        for j, item in enumerate(client.dataset(run["defaultDatasetId"]).iterate_items(), 1):
            results.append(item)
            
            # Display parsed data
            if item:
                print(f"📋 Result {j}:")
                
                # Key fields to display
                fields = ["name", "headline", "location", "about", "experience", "education", "skills"]
                
                for field in fields:
                    if field in item and item[field]:
                        if field == "experience" and isinstance(item[field], list):
                            print(f"  {field}: {len(item[field])} entries")
                        elif field == "education" and isinstance(item[field], list):
                            print(f"  {field}: {len(item[field])} entries")
                        elif field == "skills" and isinstance(item[field], list):
                            print(f"  {field}: {len(item[field])} entries")
                        else:
                            val = str(item[field])[:60]
                            print(f"  {field}: {val}")
                
                # Display raw JSON
                print(f"\n📄 Raw JSON:\n")
                print(json.dumps(item, indent=2))
        
        if not results:
            print("⚠ No results returned")
            
    except Exception as e:
        print(f"❌ Error: {str(e)}\n")

print("\n" + "="*75)
print("✅ Test completed!")
print("="*75 + "\n")
