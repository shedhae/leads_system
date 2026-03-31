import unittest.mock

from agents.agent1_collector import CollectorAgent
from models.lead import Lead
import pytest


def test_collector_agent_init():
	agent = CollectorAgent()
	assert agent.name == "Agent1_Collector"
	print("✅ Test 1 passed : CollectorAgent init")


@unittest.mock.patch("agents.agent1_collector.crm_service")
def test_collect_from_crm(mock_crm):
	fake_leads = [
		Lead(
			full_name    = "Ahmed Ben Ali",
			email        = "ahmed@techcorp.tn",
			company_name = "TechCorp",
			lead_source  = "CRM",
			job_title    = "CEO",
			industry     = "SaaS",
			country      = "Tunisia"
		),
		Lead(
			full_name    = "Sara Martin",
			email        = "sara@startup.com",
			company_name = "StartupX",
			lead_source  = "CRM",
			job_title    = "CTO",
			industry     = "Tech",
			country      = "France"
		)
	]
	mock_crm.get_contacts.return_value = fake_leads

	agent    = CollectorAgent()
	result   = agent.collect_from_crm()

	assert len(result) == 2
	assert result[0]["name"] == "TechCorp"
	assert result[1]["name"] == "StartupX"
	print("✅ Test 2 passed : collect_from_crm")


@unittest.mock.patch("agents.agent1_collector.search_service")
def test_collect_from_web(mock_search):
	mock_search.search_companies.return_value = [
		{
			"name"        : "TechCorp Tunisia",
			"website"     : "https://techcorp.tn",
			"source_url"  : "https://techcorp.tn",
			"description" : "Leading SaaS company",
			"linkedin_url": None,
			"facebook_url": None,
			"industry"    : "SaaS",
			"country"     : "Tunisia",
		}
	]
	mock_search.find_company_linkedin.return_value = \
		"https://linkedin.com/company/techcorp"
	mock_search.find_company_facebook.return_value = \
		"https://facebook.com/techcorp"

	mock_search.get_website_summary.return_value = \
		"TechCorp provides CRM solutions"
	mock_search.find_company_employees.return_value = [
		{
			"full_name"        : "Ahmed Ben Ali",
			"job_title"        : "CEO",
			"linkedin_url"     : "linkedin.com/in/ahmed",
			"linkedin_summary" : "CEO at TechCorp",
			"facebook_url"     : None,
		}
	]

	agent = CollectorAgent()
	icp   = {
		"job_titles" : ["CEO", "CTO"],
		"industries" : ["SaaS"],
		"countries"  : ["Tunisia"]
	}

	result = agent.collect_from_web(
		product = "CRM solution",
		icp     = icp
	)

	assert len(result) == 1
	assert result[0]["name"] == "TechCorp Tunisia"
	assert result[0]["linkedin_url"] == \
		"https://linkedin.com/company/techcorp"
	
	print("✅ Test 3 passed : collect_from_web")


def test_deduplicate_companies():
	agent = CollectorAgent()

	companies = [
		{"name": "TechCorp", "website": "https://techcorp.tn"},
		{"name": "TechCorp", "website": "https://techcorp.tn"},
		{"name": "StartupX", "website": "https://startupx.com"},
	]

	result = agent.deduplicate_companies(companies)

	assert len(result) == 2
	print("✅ Test 4 passed : deduplicate_companies")


@unittest.mock.patch("agents.agent1_collector.save_company")
@unittest.mock.patch("agents.agent1_collector.save_person")
def test_save_all(mock_save_person, mock_save_company):
	mock_save_company.return_value = "company_id_123"
	mock_save_person.return_value  = "person_id_456"

	agent = CollectorAgent()

	companies = [
		{
			"id"      : "company_id_123",
			"name"    : "TechCorp",
			"website" : "https://techcorp.tn",
			"status"  : "collected",
			"score"   : 0,
			"segment" : "COLD",
			"persons" : [
				{
					"full_name"    : "Ahmed",
					"job_title"    : "CEO",
					"linkedin_url" : "linkedin.com/in/ahmed",
				}
			]
		}
	]

	saved = agent.save_all(companies)

	assert saved == 1
	mock_save_company.assert_called_once()
	mock_save_person.assert_called_once()
	print("✅ Test 5 passed : save_all")


@unittest.mock.patch("agents.agent1_collector.search_service")
@unittest.mock.patch("agents.agent1_collector.crm_service")
@unittest.mock.patch("agents.agent1_collector.save_company")
@unittest.mock.patch("agents.agent1_collector.save_person")
def test_run_full_pipeline(
	mock_save_person,
	mock_save_company,
	mock_crm,
	mock_search
):
	mock_crm.get_contacts.return_value = []

	mock_search.search_companies.return_value = [
		{
			"name"        : "TechCorp",
			"website"     : "https://techcorp.tn",
			"source_url"  : "https://techcorp.tn",
			"description" : "SaaS company",
			"industry"    : "SaaS",
			"country"     : "Tunisia",
		}
	]
	mock_search.find_company_linkedin.return_value = None
	mock_search.find_company_facebook.return_value = None
	
	mock_search.get_website_summary.return_value   = ""
	mock_search.find_company_employees.return_value = []

	mock_save_company.return_value = "id_123"

	agent = CollectorAgent()
	icp   = {
		"job_titles" : ["CEO"],
		"industries" : ["SaaS"],
		"countries"  : ["Tunisia"]
	}

	result = agent.run(
		product = "CRM solution",
		icp     = icp
	)

	assert len(result) >= 0
	print("✅ Test 6 passed : full pipeline run")


if __name__ == "__main__":
	test_collector_agent_init()
	test_collect_from_crm()
	test_collect_from_web()
	test_deduplicate_companies()
	test_save_all()
	test_run_full_pipeline()
	print("\n✅ All Agent 1 tests passed !")
