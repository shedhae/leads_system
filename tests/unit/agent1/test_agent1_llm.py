from unittest.mock import MagicMock

from agents import agent1_collector as a1


class DummyResp:
    def __init__(self, content: str) -> None:
        self.content = content


def test_phase0_translate_parses_llm_json():
    llm = MagicMock()
    payload = (
        '{"target_type": "vendor", "search_intelligence": {"known_players": []}, '
        '"queries": {"track_a": ["a"], "track_b": ["b"]}}'
    )
    llm.invoke.return_value = DummyResp(f"prefix {payload} suffix")

    icp = {"industries": ["software"], "countries": ["France"], "keywords": []}
    result = a1._phase0_translate(llm, "Our platform", icp)

    assert result["target_type"] == "vendor"
    assert result["queries"]["track_a"] == ["a"]


def test_phase0_translate_invalid_target_type_falls_back():
    llm = MagicMock()
    payload = (
        '{"target_type": "unknown", "search_intelligence": {"known_players": []}, '
        '"queries": {"track_a": [], "track_b": []}}'
    )
    llm.invoke.return_value = DummyResp(payload)

    icp = {"industries": [], "countries": ["France"], "keywords": []}
    result = a1._phase0_translate(llm, "We help banks migrate", icp)

    assert result["target_type"] == "end_client"


def test_phase0_translate_exception_falls_back():
    llm = MagicMock()
    llm.invoke.side_effect = RuntimeError("boom")

    icp = {"industries": [], "countries": ["France"], "keywords": []}
    result = a1._phase0_translate(llm, "Our platform enables analytics", icp)

    assert result["target_type"] == "vendor"
    assert result["queries"]["track_a"]
