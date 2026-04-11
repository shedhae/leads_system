"""
test_context_extraction.py

Test the personalization signal extraction tool using Apify LinkedIn post data.
"""

import json
import sys
import os
from pathlib import Path

# Add project root to sys.path for imports
sys.path.insert(0, str(Path(__file__).parent))

from agents.agent3_contact_enricher import _extract_personalization


def load_apify_posts(json_file: str) -> list[str]:
    """Load and extract post texts from Apify JSON results."""
    with open(json_file, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    posts = []
    for item in data.get('items', []):
        text = item.get('text', '').strip()
        if text:
            posts.append(text)
    
    return posts


def test_context_extraction():
    """Test personalization signal extraction with real Apify data."""
    
    # Load the Apify results
    apify_file = "apify_company_scraper_results_20260409_194332.json"
    
    if not os.path.exists(apify_file):
        print(f"❌ File not found: {apify_file}")
        return
    
    print(f"📂 Loading posts from: {apify_file}")
    posts = load_apify_posts(apify_file)
    print(f"✅ Loaded {len(posts)} posts\n")
    
    # Test company
    company = {
        "name": "Vermeg",
        "domain": "vermeg.com",
        "country": "Tunisia",
    }
    
    print("=" * 80)
    print(f"🔍 Testing Context Extraction for: {company['name']}")
    print("=" * 80)
    print(f"\nCompany Info:")
    print(f"  Name: {company['name']}")
    print(f"  Domain: {company['domain']}")
    print(f"  Country: {company['country']}")
    print(f"\n📝 Posts to analyze: {len(posts)}")
    
    # Print post snippets
    print("\nPost Snippets:")
    for i, post in enumerate(posts[:3], 1):
        snippet = post[:150] + "..." if len(post) > 150 else post
        print(f"  [{i}] {snippet}")
    
    if len(posts) > 3:
        print(f"  ... and {len(posts) - 3} more posts")
    
    print("\n" + "=" * 80)
    print("🚀 Extracting personalization signals...")
    print("=" * 80)
    
    # Extract personalization signals
    signals = _extract_personalization(company, posts)
    
    # Display results
    print("\n📊 EXTRACTION RESULTS:")
    print("-" * 80)
    
    print(f"\n🎯 Best Hook for Cold Email:")
    print(f"   {signals.get('best_hook', 'N/A')}")
    
    print(f"\n📰 Recent Signals ({len(signals.get('recent_signals', []))}):")
    for sig in signals.get('recent_signals', [])[:5]:
        print(f"   • {sig}")
    
    print(f"\n🎯 Strategic Focus ({len(signals.get('strategic_focus', []))}):")
    for focus in signals.get('strategic_focus', [])[:5]:
        print(f"   • {focus}")
    
    print(f"\n💡 Use Cases ({len(signals.get('use_cases', []))}):")
    for use_case in signals.get('use_cases', [])[:5]:
        print(f"   • {use_case}")
    
    print(f"\n🤝 Partners Mentioned ({len(signals.get('partners_mentioned', []))}):")
    for partner in signals.get('partners_mentioned', [])[:5]:
        print(f"   • {partner}")
    
    print(f"\n👥 Hiring Signals ({len(signals.get('hiring_signals', []))}):")
    for hiring in signals.get('hiring_signals', [])[:5]:
        print(f"   • {hiring}")
    
    print(f"\n⚠️  Pain Points ({len(signals.get('pain_points', []))}):")
    for pain in signals.get('pain_points', [])[:5]:
        print(f"   • {pain}")
    
    print(f"\n✉️  Email Angles ({len(signals.get('email_angles', []))}):")
    for angle in signals.get('email_angles', [])[:5]:
        print(f"   • {angle}")
    
    # Save detailed results
    output_file = "test_context_extraction_results.json"
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump({
            "company": company,
            "posts_count": len(posts),
            "signals": signals
        }, f, indent=2, ensure_ascii=False)
    
    print(f"\n✅ Detailed results saved to: {output_file}")
    print("\n" + "=" * 80)


if __name__ == "__main__":
    test_context_extraction()
