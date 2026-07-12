import pytest

from agents import agent1_collector as a1


@pytest.mark.parametrize(
    "product, icp, expected",
    [
        ("We help banks migrate to cloud", {"industries": []}, "end_client"),
        ("Our SaaS platform enables analytics", {"industries": []}, "vendor"),
        ("We build solutions", {"industries": ["banks"]}, "mixed"),
        ("We provide services", {"industries": ["SaaS Providers"]}, "vendor"),
        ("We help teams and our platform scales", {"industries": []}, "mixed"),
        ("", {}, "vendor"),
    ],
)
def test_detect_target_type_fallback(product, icp, expected):
    assert a1._detect_target_type_fallback(product, icp) == expected


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Acme SA", "Acme"),
        ("BNP Paribas SAS", "BNP Paribas"),
        ("OpenAI Inc", "OpenAI"),
        ("Plain Name", "Plain Name"),
    ],
)
def test_norm(name, expected):
    assert a1._norm(name) == expected


def test_dedupe_domain_and_name():
    companies = [
        {"name": "Acme SA", "domain": "acme.com"},
        {"name": "Acme", "domain": "acme.com"},
        {"name": "Acme", "domain": "acme.fr"},
        {"name": "Beta LLC", "domain": ""},
        {"name": "Beta", "domain": ""},
        {"name": "Gamma", "domain": "gamma.com"},
    ]
    deduped = a1._dedupe(companies)

    assert len(deduped) == 3
    assert deduped[0]["domain"] == "acme.com"
    assert deduped[1]["name"] == "Beta LLC"
    assert deduped[2]["domain"] == "gamma.com"


def test_pre_filter_rejects_noise_and_keeps_valid():
    candidates = [
        {"name": "Assoc", "domain": "assoc.org", "is_association": True},
        {
            "name": "LowSig",
            "domain": "low.com",
            "is_likely_company": False,
            "company_score": 0.05,
        },
        {
            "name": "News",
            "domain": "news.example.com",
            "is_likely_company": True,
            "company_score": 1.0,
        },
        {
            "name": "Good",
            "domain": "good.com",
            "is_likely_company": True,
            "company_score": 0.5,
        },
    ]

    passed, rejected = a1._pre_filter(candidates)

    assert [c["name"] for c in passed] == ["Good"]
    assert len(rejected) == 3


def test_build_fallback_intel_has_queries():
    icp = {
        "countries": ["France", "UK"],
        "industries": ["fintech"],
        "keywords": ["payments"],
    }
    result = a1._build_fallback_intel(icp, "end_client")

    assert result["target_type"] == "end_client"
    assert result["queries"]["track_a"]
    assert result["queries"]["track_b"]
    assert any("France" in q for q in result["queries"]["track_a"])
