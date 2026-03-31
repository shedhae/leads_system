#!/usr/bin/env python
"""Quick test of Tavily API and search_companies function."""

from tavily import TavilyClient
from config.config import settings
from services.search5_service import search_companies

# Test 1: Direct Tavily API
print("=" * 70)
print("TEST 1: Direct Tavily API")
print("=" * 70)
client = TavilyClient(api_key=settings.TAVILY_API_KEY)
resp = client.search(
    query='core banking platform vendors France',
    search_depth='advanced',
    max_results=5,
    include_answer=True,
    include_raw_content=True
)

print(f'Response keys: {list(resp.keys())}')
print(f'Results count: {len(resp.get("results", []))}')
for i, r in enumerate(resp.get('results', [])[:2]):
    print(f'\nResult {i+1}: {r.get("url")}')
    print(f'  Title: {r.get("title")[:80] if r.get("title") else "N/A"}')

# Test 2: Via search_companies tool (vendor mode)
print("\n" + "=" * 70)
print("TEST 2: search_companies (VENDOR mode)")
print("=" * 70)
result = search_companies(query='core banking platform vendors France', max_results=10, target_type='vendor')
print(f'Direct results: {len(result.get("direct_results", []))}')
print(f'Directory hits: {len(result.get("directory_hits", []))}')
if result.get('error'):
    print(f'Error: {result["error"]}')
    
# Test 3: Via search_companies tool (end_client mode)
print("\n" + "=" * 70)
print("TEST 3: search_companies (END_CLIENT mode)")
print("=" * 70)
result = search_companies(query='retail banking companies France', max_results=10, target_type='end_client')
print(f'Direct results: {len(result.get("direct_results", []))}')
print(f'Directory hits: {len(result.get("directory_hits", []))}')
if result.get('error'):
    print(f'Error: {result["error"]}')
