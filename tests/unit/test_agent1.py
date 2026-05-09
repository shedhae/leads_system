"""
TEST AGENT 1 - SIMPLE VERSION
No external dependencies, direct pipeline test
"""

from agents.agent1_collector import collector_agent


def test_agent1_simple():
    """Test Agent 1 directly without DB or external imports"""
    
    print("\n" + "=" * 100)
    print("AGENT 1 PIPELINE TEST — Simple Version (No DB Required)")
    print("=" * 100 + "\n")
    
    # Define test input
    campaign_id = "test-001"
    
    service = (
        "System integration and deployment services: "
        "we help core banking software vendors deploy their platforms "
        "at enterprise client banks."
    )
    
    icp = {
        "industries": ["Core Banking Software", "Digital Banking Platform", "Fintech"],
        "countries": ["France", "Tunisia"],
        "company_sizes": ["50-500"],
        "keywords": ["core banking", "SaaS banking", "payment platform", "fintech"]
    }
    
    print(f"Input Parameters:")
    print(f"  Campaign ID  : {campaign_id}")
    print(f"  Service      : {service[:75]}...")
    print(f"  Industries   : {', '.join(icp['industries'])}")
    print(f"  Countries    : {', '.join(icp['countries'])}")
    print(f"  Keywords     : {', '.join(icp['keywords'][:2])}...")
    print("\n" + "─" * 100)
    print("Running Agent 1 discovery pipeline...")
    print("─" * 100 + "\n")
    
    try:
        # Call the discovery pipeline directly
        raw_companies = collector_agent._process_campaign(
            campaign_id=campaign_id,
            service=service,
            icp=icp,
            notes=""
        )
        
        print("\n" + "=" * 100)
        print(f"✅ AGENT 1 PIPELINE COMPLETE")
        print("=" * 100 + "\n")
        
        if raw_companies:
            print(f"📊 DISCOVERED: {len(raw_companies)} companies\n")
            
            # Display results table
            print(f"{'#':<3} {'Name':<30} {'Domain':<35} {'Country':<12} {'Scores':<15}")
            print(f"{'─'*100}")
            
            for i, company in enumerate(raw_companies[:20], 1):
                name = (company.get('name') or '?')[:29]
                domain = (company.get('domain') or '?')[:34]
                country = (company.get('headquarters_country') or '—')[:11]
                cs = company.get('company_score', 0)
                vc = company.get('vendor_confidence', 0)
                scores = f"CS:{cs:.2f} VC:{vc:.2f}"
                
                print(f"{i:<3} {name:<30} {domain:<35} {country:<12} {scores:<15}")
            
            if len(raw_companies) > 20:
                print(f"{'─'*100}")
                print(f"    ... +{len(raw_companies) - 20} more companies\n")
            
            # Show data structure for first company
            if raw_companies:
                print("\n📋 DATA STRUCTURE — First Company Raw Fields:")
                print("─" * 100)
                first = raw_companies[0]
                for key in sorted(first.keys()):
                    value = first[key]
                    if isinstance(value, str):
                        value_display = value[:60] + "..." if len(value) > 60 else value
                    else:
                        value_display = str(value)[:60]
                    print(f"  {key:<30} : {value_display}")
                print("─" * 100)
            
            return raw_companies
        else:
            print("⚠️  No companies discovered\n")
            return []
    
    except Exception as e:
        print(f"\n❌ ERROR: {e}\n")
        import traceback
        traceback.print_exc()
        return []


def test_agent1_endclient():
    """Test Agent 1 with end-client targeting"""
    
    print("\n" + "=" * 100)
    print("AGENT 1 TEST 2 — End-Client Targeting (Digital Transformation Services)")
    print("=" * 100 + "\n")
    
    campaign_id = "test-002"
    
    service = (
        "Digital transformation consulting: "
        "we help enterprises modernize their legacy systems, "
        "migrate to cloud, and optimize business processes."
    )
    
    icp = {
        "industries": ["Banks", "Insurance", "Manufacturing", "Telecom"],
        "countries": ["France", "Germany"],
        "company_sizes": ["2000+"],
        "keywords": ["digital transformation", "cloud migration", "legacy modernization"]
    }
    
    print(f"Service      : {service[:75]}...")
    print(f"Industries   : {', '.join(icp['industries'])}")
    print(f"Countries    : {', '.join(icp['countries'])}")
    print("\n" + "─" * 100)
    print("Running discovery...")
    print("─" * 100 + "\n")
    
    try:
        raw_companies = collector_agent._process_campaign(
            campaign_id=campaign_id,
            service=service,
            icp=icp,
            notes=""
        )
        
        print(f"\n✅ Discovered {len(raw_companies)} companies (End-Client targeting)\n")
        
        if raw_companies:
            print(f"{'#':<3} {'Name':<30} {'Domain':<35} {'Country':<12}")
            print(f"{'─'*80}")
            
            for i, company in enumerate(raw_companies[:10], 1):
                name = (company.get('name') or '?')[:29]
                domain = (company.get('domain') or '?')[:34]
                country = (company.get('headquarters_country') or '—')[:11]
                print(f"{i:<3} {name:<30} {domain:<35} {country:<12}")
            
            if len(raw_companies) > 10:
                print(f"    ... +{len(raw_companies) - 10} more")
        
        return raw_companies
    
    except Exception as e:
        print(f"❌ ERROR: {e}\n")
        return []


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1 and sys.argv[1] == "2":
        results = test_agent1_endclient()
    else:
        results = test_agent1_simple()
    
    print("\n" + "=" * 100)
    print(f"Final: {len(results)} companies ready for Agent 2")
    print("=" * 100 + "\n")
