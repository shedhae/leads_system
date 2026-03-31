from services.search_service import SearchService


def main():
    service = SearchService()

    companies = service.search_companies(
        product="CRM solution",
        industries=["SaaS"],
        countries=["Tunisia"],
        keywords=["sales", "automation"],
        max_results=5
    )

    print("\n📊 Companies:")
    for c in companies:
        print(f"- {c['name']} | {c['website']} | {c['linkedin_url']}")

    if companies:
        insights = service.get_company_insights(companies[0]["name"])
        print("\n🧠 Insights:")
        print(insights["summary"])
        
if __name__ == "__main__":
    main()