"""Create a test campaign and mark it launched."""

from db.Crud.campaign import create_campaign, update_campaign


def main() -> None:
    service = (
        "System integration and deployment services: "
        "we help software vendors deploy and integrate "
        "their platforms at enterprise clients."
    )

    industries = [
        "Software Vendors",
        "SaaS Providers",
        
    ]

    countries = ["Tunisia"]

    keywords = [
        "software platform",
        "SaaS platform",
       
    ]

    company_sizes = []

    campaign = create_campaign(
        industries=industries,
        countries=countries,
        keywords=keywords,
        company_sizes=company_sizes,
        service=service,
        description="Test campaign for pipeline",
    )

    update_campaign(campaign_id=campaign.id, status="launched")

    print("Created + launched campaign:", campaign.id)


if __name__ == "__main__":
    main()
