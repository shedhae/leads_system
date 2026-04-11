"""
Test Agent 4 with real Vermeg company data
"""

import json
from agents.agent4_copywriter import generate_email_sequence

# Example product description
PRODUCT_DESCRIPTION = """
CloudCollab is an AI-powered cloud collaboration platform that helps financial services firms:
- Streamline collateral management and optimization across multiple trading desks
- Reduce manual allocation processes and unlock trapped liquidity
- Make faster, data-driven decisions with real-time collateral analytics
- Integrate seamlessly with existing trading systems and settlement infrastructure
- Ensure compliance with evolving regulatory requirements (EMIR, margin requirements, etc.)

Key benefits: 15% average reduction in funding costs, 40% faster decision-making, 99.9% uptime for critical operations.
"""

# Input data
company = {
    "name": "Vermeg",
    "domain": "Vermeg.com",
    "country": "France",
    "linkedin_url": "https://www.linkedin.com/company/vermeg/",
    "classification": "lead"
}

personalization = {
    "recent_signals": [
        "Vermeg is shortlisted for the FTF News Technology Innovation Awards 2026 for their Colline solution in the Best Collateral Management Solution category.",
        "Vermeg is attending GITEX AFRICA 2026 in Marrakech, a key event for financial services in Africa.",
        "Vermeg has launched the Club by Vermeg workshops, including user groups for Soliam and Solife clients.",
        "Vermeg is attending the 15th Japan Securities Summit 2026 in London, co-hosted by ICMA, JSDA, and Japan Exchange Group."
    ],
    "strategic_focus": [
        "Collateral management and optimization, particularly in capital markets.",
        "Expanding presence and influence in the African and Japanese financial markets.",
        "Enhancing client engagement through user groups and workshops.",
        "Addressing liquidity and regulatory challenges in the financial sector."
    ],
    "use_cases": [
        "Collateral optimization solutions for capital markets.",
        "Collateral management solutions to improve liquidity and reduce funding costs.",
        "Workshops and user groups to enhance client engagement and product feedback."
    ],
    "partners_mentioned": [
        "FTF News",
        "GITEX AFRICA",
        "ICMA - International Capital Market Association",
        "JSDA - Japan Securities Dealers Association",
        "Japan Exchange Group"
    ],
    "hiring_signals": [],
    "pain_points": [
        "Rising margin requirements and fragmented inventories leading to inefficiencies in collateral management.",
        "Manual allocation processes that lock liquidity and increase funding costs.",
        "The need for faster, smarter decisions in collateral management due to market volatility and tightening regulations."
    ],
    "email_angles": [
        "Congratulations on being shortlisted for the FTF News Technology Innovation Awards 2026 for your Colline solution.",
        "I noticed Vermeg's strong presence at GITEX AFRICA 2026 and the 15th Japan Securities Summit 2026. Your focus on expanding in these regions is impressive.",
        "Your recent launch of the Club by Vermeg workshops shows a commitment to client engagement and product development. I believe our solution can complement your efforts in this area."
    ],
    "best_hook": "Congratulations on being shortlisted for the FTF News Technology Innovation Awards 2026 for your Colline solution in the Best Collateral Management Solution category!"
}

contacts = [
    {
        "name": "Jay Mistry",
        "title": "CTO",
        "email": "jay.mistry@Vermeg.com",
        "email_status": "generated",
        "linkedin_url": "https://www.linkedin.com/in/mistryjay",
        "source": "tavily_search"
    },
    {
        "name": "Michael Cheung",
        "title": "Chief Technology Officer",
        "email": "michael.cheung@Vermeg.com",
        "email_status": "generated",
        "linkedin_url": "https://www.linkedin.com/in/michaelcheung79",
        "source": "tavily_search"
    },
    {
        "name": "Adem Jerbi",
        "title": "Head of Engineering",
        "email": "adem.jerbi@Vermeg.com",
        "email_status": "generated",
        "linkedin_url": "https://www.linkedin.com/in/adem-jerbi-b4b2a1294",
        "source": "tavily_search"
    }
]

# Test Agent 4 for each contact
if __name__ == "__main__":
    results = []
    
    for contact in contacts:
        print(f"\n{'='*80}")
        print(f"Generating email sequence for: {contact['name']} ({contact['title']})")
        print(f"{'='*80}\n")
        
        result = generate_email_sequence(
            company=company,
            contact=contact,
            personalization=personalization,
            product_description=PRODUCT_DESCRIPTION
        )
        
        results.append(result)
        
        # Print result
        print(json.dumps(result, indent=2))
    
    # Save all results
    output_file = "test_agent4_vermeg_results.json"
    with open(output_file, "w") as f:
        json.dump(results, f, indent=2)
    
    print(f"\n{'='*80}")
    print(f"Results saved to: {output_file}")
    print(f"{'='*80}")
