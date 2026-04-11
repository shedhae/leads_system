"""
Test script for new Apify LinkedIn Company Scraper
Actor ID: HO0w8yNyOAgiknAUX

Simple test that calls the Apify API and saves results to file.

Installation:
    pip install apify-client

Configuration:
    1. Get your API token from https://console.apify.com/account/integrations
    2. Add to .env: APIFY_API_TOKEN=<your-token>
"""

from apify_client import ApifyClient
from config.config import settings
import json
from datetime import datetime

# Initialize the ApifyClient with your API token
client = ApifyClient(settings.APIFY_API_TOKEN)

# Output file
timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
output_file = f"apify_company_scraper_results_{timestamp}.json"

# Prepare the Actor input
run_input = {
    "urls": ["https://www.linkedin.com/company/vermeg/"],
    "limitPerSource": 20,  # Fetch up to 20 posts per company
    "scrapeUntil": None,
    "deepScrape": True,
    "rawData": False,
    "proxyConfiguration": None,
}

print("\n" + "="*75)
print("🔗 Apify LinkedIn Company Scraper Test")
print("="*75 + "\n")

print(f"📊 Testing with Vermeg company page...")
print(f"URL: {run_input['urls'][0]}")
print(f"Actor ID: HO0w8yNyOAgiknAUX")
print(f"Output file: {output_file}\n")

results = {
    "metadata": {
        "test_date": datetime.now().isoformat(),
        "actor_id": "HO0w8yNyOAgiknAUX",
        "urls": run_input["urls"],
    },
    "items": [],
    "summary": {
        "total_items": 0,
        "status": "pending"
    }
}

try:
    # Run the Actor and wait for it to finish
    print("⏳ Running Apify actor...")
    run = client.actor("HO0w8yNyOAgiknAUX").call(run_input=run_input)
    print("✅ Actor completed\n")

    # Fetch and save Actor results from the run's dataset
    print("📋 Processing results...\n")

    for i, item in enumerate(client.dataset(run["defaultDatasetId"]).iterate_items(), 1):
        results["items"].append(item)
        print(f"   [{i}] Item saved")

    results["summary"]["total_items"] = len(results["items"])
    results["summary"]["status"] = "success"
    
    # Save to file
    print(f"\n💾 Saving results to: {output_file}")
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"✅ Saved successfully!\n")

    print("─" * 75)
    print(f"✅ Test completed!")
    print(f"   Total items: {len(results['items'])}")
    print(f"   Output file: {output_file}\n")

except Exception as e:
    results["summary"]["status"] = "error"
    results["summary"]["error"] = str(e)
    
    print(f"\n❌ Error: {str(e)}\n")
    
    # Still save the error output
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"📄 Error details saved to: {output_file}\n")
    
    import traceback
    traceback.print_exc()

