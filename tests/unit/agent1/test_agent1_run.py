from unittest.mock import MagicMock

import agents.agent1_collector as a1


def _make_agent(monkeypatch):
    monkeypatch.setattr(a1, "_build_llm", lambda: MagicMock())
    monkeypatch.setattr(a1.search_service, "get_tools", lambda: [])
    return a1.CollectorAgent()


def test_run_no_campaign(monkeypatch):
    agent = _make_agent(monkeypatch)
    monkeypatch.setattr(a1, "_load_one_campaign_from_db", lambda state: None)

    result = agent.run({})

    assert result["error"] == "no_launched_campaigns"
    assert result["next_agent"] == "end"
    assert result["total_companies_collected"] == 0


def test_run_with_campaign(monkeypatch):
    agent = _make_agent(monkeypatch)
    campaign = {
        "id": "camp1",
        "service": "Test Service",
        "description": "Notes",
        "status": "launched",
        "icp": {
            "industries": ["banks"],
            "countries": ["France"],
            "keywords": ["cloud"],
            "company_sizes": ["Enterprise"],
        },
    }

    monkeypatch.setattr(a1, "_load_one_campaign_from_db", lambda state: campaign)
    monkeypatch.setattr(
        agent,
        "_process_campaign",
        lambda **kwargs: [
            {
                "name": "Acme SA",
                "domain": "acme.com",
                "industry": "Tech",
                "description": "Desc",
                "linkedin_url": "https://linkedin.com/acme",
                "headquarters_country": "France",
            }
        ],
    )

    result = agent.run({})

    assert result["total_campaigns"] == 1
    assert result["total_companies_collected"] == 1
    assert result["next_agent"] == "agent2_scraper"
    assert result["companies"][0]["campaign_id"] == "camp1"
    assert result["companies"][0]["domain"] == "acme.com"


def test_agent1_node_uses_collector_agent(monkeypatch):
    agent = _make_agent(monkeypatch)
    monkeypatch.setattr(a1, "collector_agent", agent)
    monkeypatch.setattr(a1, "_load_one_campaign_from_db", lambda state: None)

    result = a1.agent1_node({})

    assert result["error"] == "no_launched_campaigns"
