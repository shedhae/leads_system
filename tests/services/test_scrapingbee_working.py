"""
test_scrapingbee_working.py

Test script for ScrapingBee using requests (working approach).
This is reliable and gets results.

SETUP:
1. Install: pip install requests beautifulsoup4
2. Get API key from: https://www.scrapingbee.com/
3. Set in .env: SCRAPINGBEE_API_KEY = "your-key"

API ENDPOINT: https://app.scrapingbee.com/api/v1
"""

import os
import json
import re
from datetime import datetime
from typing import Optional, TypedDict
from urllib.parse import urljoin

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import requests
from bs4 import BeautifulSoup


class ContactInfo(TypedDict):
    """Structure of extracted contact information"""
    emails: list[str]
    phones: list[str]
    social_links: dict


def test_scrapingbee_working(
    website_url: str,
    company_name: str = None,
    api_key: Optional[str] = None,
    target_pages: list[str] = None,
) -> dict:
    """
    Test ScrapingBee using the working requests method.
    
    Args:
        website_url: Company website URL (e.g., "https://stripe.com")
        company_name: Company name (for reference)
        api_key: ScrapingBee API key (uses env var if not provided)
        target_pages: Pages to scrape
    
    Returns:
        dict with extracted contacts
    """
    
    if target_pages is None:
        target_pages = [
            "",  # Homepage
            "/contact",
            "/about",
            "/team",
            "/careers",
            "/contact-us",
        ]
    
    # Get API key
    token = api_key or os.getenv("SCRAPINGBEE_API_KEY")
    if not token:
        raise ValueError(
            "SCRAPINGBEE_API_KEY not found. Set it in .env:\n"
            "SCRAPINGBEE_API_KEY = 'your-key'"
        )
    
    if not website_url.startswith("http"):
        website_url = f"https://{website_url}"
    
    if company_name is None:
        company_name = website_url.replace("https://", "").replace("http://", "")
    
    results = {
        "company_name": company_name,
        "website_url": website_url,
        "timestamp": datetime.now().isoformat(),
        "pages_scraped": [],
        "contacts_found": {
            "emails": [],
            "phones": [],
            "social_links": {},
        },
        "api_calls": 0,
        "errors": [],
    }
    
    print(f"\n{'='*70}")
    print(f"Testing ScrapingBee Contact Extractor")
    print(f"{'='*70}")
    print(f"Company: {company_name}")
    print(f"Website: {website_url}")
    print(f"Target Pages: {target_pages}")
    print(f"{'='*70}\n")
    
    # Track unique contacts
    all_emails = set()
    all_phones = set()
    all_social = {}
    
    # Scrape each page
    for page_path in target_pages:
        if page_path:
            page_url = urljoin(website_url, page_path)
        else:
            page_url = website_url
        
        try:
            print(f"Scraping: {page_url}...")
            
            # Use ScrapingBee API endpoint (simplified parameters)
            response = requests.get(
                "https://app.scrapingbee.com/api/v1",
                params={
                    "api_key": token,
                    "url": page_url,
                    "render_js": "true",
                },
                timeout=60,
            )
            
            results["api_calls"] += 1
            
            if response.status_code == 200:
                html = response.text
                
                # Parse with BeautifulSoup
                soup = BeautifulSoup(html, 'html.parser')
                
                # Extract emails using regex
                page_emails = set(re.findall(r'[\w\.-]+@[\w\.-]+\.\w+', html))
                
                # Extract phones using regex
                page_phones = set(re.findall(
                    r'\+?1?[-.\s]?\(?[0-9]{3}\)?[-.\s]?[0-9]{3}[-.\s]?[0-9]{4}',
                    html
                ))
                
                # Filter false positives: keep only if at least 10 digits
                page_phones = {p for p in page_phones if len(re.sub(r'\D', '', p)) >= 10}
                
                if page_emails:
                    all_emails.update(page_emails)
                    print(f"  ✓ Found {len(page_emails)} email(s)")
                
                if page_phones:
                    all_phones.update(page_phones)
                    print(f"  ✓ Found {len(page_phones)} phone(s)")
                
                # Extract social media links
                social_patterns = {
                    "linkedin": "linkedin.com",
                    "twitter": "twitter.com",
                    "facebook": "facebook.com",
                    "github": "github.com",
                    "instagram": "instagram.com",
                }
                
                for link_tag in soup.find_all('a', href=True):
                    href = link_tag.get('href', '')
                    for social_name, domain in social_patterns.items():
                        if domain in href:
                            if social_name not in all_social:
                                all_social[social_name] = []
                            if href not in all_social[social_name]:
                                all_social[social_name].append(href)
                
                if not page_emails and not page_phones:
                    print(f"  ℹ Page scraped but no contacts found")
                else:
                    print(f"  ✓ Page processed successfully")
                
                results["pages_scraped"].append(page_url)
                
            else:
                error = f"Failed: HTTP {response.status_code}"
                try:
                    error_data = response.json()
                    error += f" - {error_data.get('message', error_data)}"
                except:
                    if response.text:
                        error += f" - {response.text[:200]}"
                
                print(f"  ✗ {error}")
                results["errors"].append(error)
        
        except Exception as e:
            error = f"Error: {str(e)}"
            print(f"  ✗ {error}")
            results["errors"].append(error)
    
    # Combine results
    results["contacts_found"]["emails"] = sorted(list(all_emails))
    results["contacts_found"]["phones"] = sorted(list(all_phones))
    results["contacts_found"]["social_links"] = all_social
    
    print(f"\n{'─'*70}")
    print(f"Summary:")
    print(f"  API Calls: {results['api_calls']}")
    print(f"  Pages Scraped: {len(results['pages_scraped'])}")
    print(f"  Emails Found: {len(all_emails)}")
    print(f"  Phones Found: {len(all_phones)}")
    print(f"  Social Links: {sum(len(v) for v in all_social.values())}")
    print(f"{'─'*70}\n")
    
    # Display results
    if all_emails or all_phones or all_social:
        print("📊 EXTRACTED CONTACTS:")
        print("─"*70)
        
        if all_emails:
            print(f"\n📧 Emails ({len(all_emails)}):")
            for email in sorted(all_emails)[:10]:
                print(f"  • {email}")
            if len(all_emails) > 10:
                print(f"  ... and {len(all_emails) - 10} more")
        
        if all_phones:
            print(f"\n📞 Phone Numbers ({len(all_phones)}):")
            for phone in sorted(all_phones)[:10]:
                print(f"  • {phone}")
            if len(all_phones) > 10:
                print(f"  ... and {len(all_phones) - 10} more")
        
        if all_social:
            print(f"\n🔗 Social Media Links:")
            for social_name, links in sorted(all_social.items()):
                print(f"  {social_name.upper()}: {len(links)} link(s)")
                for link in links[:2]:
                    print(f"    • {link}")
    else:
        print("⚠ No contacts found on scraped pages.")
    
    print("\n" + "─"*70 + "\n")
    
    return results


def save_results(results: dict, filename: Optional[str] = None) -> str:
    """Save results to JSON file."""
    if filename is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        company = results.get("company_name", "unknown").replace(".", "_")
        filename = f"scrapingbee_results_{company}_{timestamp}.json"
    
    filepath = os.path.join("test_results", filename)
    os.makedirs("test_results", exist_ok=True)
    
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    
    print(f"✓ Results saved to: {filepath}\n")
    return filepath


if __name__ == "__main__":
    # ════════════════════════════════════════════════════════════════════════════
    # CONFIGURATION
    # ════════════════════════════════════════════════════════════════════════════
    
    TEST_URL = "https://sofrecom.com/"
    TEST_COMPANY = "sofrecom"
    
    TARGET_PAGES = [
        
        # Team & People Pages
        "/team",
        "/about",
        "/about-us",
        "/our-team",
    
        "/sales-team",
       "notre-equipe",
       "a-propos-de-nous",
    ]
    
    # ════════════════════════════════════════════════════════════════════════════
    
    try:
        print("\n🎯 ScrapingBee Contact Extraction Test\n")
        
        results = test_scrapingbee_working(
            website_url=TEST_URL,
            company_name=TEST_COMPANY,
            target_pages=TARGET_PAGES,
        )
        
        # Save and report
        total_contacts = len(results['contacts_found']['emails']) + \
                        len(results['contacts_found']['phones'])
        
        if total_contacts > 0:
            save_results(results)
            print(f"✅ Success! Found {total_contacts} contacts")
        elif results.get("errors"):
            print(f"⚠ Errors encountered:")
            for error in results["errors"][:3]:
                print(f"  • {error}")
        else:
            print(f"ℹ No contacts found on this website")
    
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
