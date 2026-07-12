#!/usr/bin/env python3
"""
Test Contact Service (v2) — Tavily Contact Discovery

Tests Tavily tool:
  - discover_contacts_tavily — Tavily fallback web search
"""

import json
from services.contact_service import ContactService

# ═══════════════════════════════════════════════════════════════════════════════
# TEST DATA
# ═══════════════════════════════════════════════════════════════════════════════

test_companies = [
   
    {
        "name": "vermeg",
        "domain": "vermeg.com",
        "country": "tunisie",
    },
]

print("\n" + "="*80)
print("  CONTACT SERVICE TEST (v2 — Tavily Discovery)")
print("="*80)
print(f"\n📋 Testing {len(test_companies)} companies\n")

# Initialize service
service = ContactService()

# Get tools
tools = service.get_tools()
tool_map = {getattr(t, "name", ""): t for t in tools}

print(f"Available tools: {list(tool_map.keys())}\n")

results = {
    "companies": [],
    "summary": {
        "total_companies": len(test_companies),
        "tavily_found": 0,
    }
}

# ═══════════════════════════════════════════════════════════════════════════════
# TEST EACH COMPANY
# ═══════════════════════════════════════════════════════════════════════════════

for company in test_companies:
    print(f"\n{'─'*80}")
    print(f"🏢 Company: {company['name']} ({company['domain']})")
    print(f"{'─'*80}")
    
    company_data = {
        "name": company["name"],
        "domain": company["domain"],
        "tavily_results": [],
    }
    
    # ─────────────────────────────────────────────────────────────────────────
    # TOOL: Tavily Discover Contacts
    # ─────────────────────────────────────────────────────────────────────────
    print("\n🔍 TAVILY CONTACT DISCOVERY")
    print("   " + "─"*76)
    
    if "discover_contacts_tavily" in tool_map:
        try:
            tavily_result = tool_map["discover_contacts_tavily"].invoke({
                "company_name": company["name"],
                "domain": company["domain"],
            })
            
            contacts = tavily_result.get("contacts", [])
            company_data["tavily_results"] = contacts
            results["summary"]["tavily_found"] += len(contacts)
            
            if contacts:
                print(f"   ✅ Found {len(contacts)} contacts\n")
                for i, contact in enumerate(contacts, 1):
                    print(f"   [{i}] {contact.get('name', 'N/A')}")
                    print(f"       Title: {contact.get('title', 'N/A')}")
                    print(f"       LinkedIn: {contact.get('linkedin_url', 'N/A')}")
                    print(f"       Email Status: {contact.get('email_status', 'none')}")
                    print(f"       Source: {contact.get('source', 'unknown')}")
                    print(f"       Score: {contact.get('title_score', 0)}\n")
            else:
                print(f"   ℹ️  No contacts found via Tavily\n")
                
        except Exception as e:
            print(f"   ❌ Error: {str(e)}\n")
    else:
        print(f"   ❌ Tool not found\n")
    
    results["companies"].append(company_data)

# ═══════════════════════════════════════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════════════════════════════════════

print("\n" + "="*80)
print("  SUMMARY")
print("="*80)
print(f"\n📊 Results:")
print(f"   • Companies tested: {results['summary']['total_companies']}")
print(f"   • Contacts from Tavily: {results['summary']['tavily_found']}")

# Save results
output_file = "test_results/contact_service_tavily_test_results.json"
with open(output_file, "w") as f:
    json.dump(results, f, indent=2)

print(f"\n✅ Results saved to: {output_file}\n")
