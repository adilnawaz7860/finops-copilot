from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_copilot_default_tenant_returns_sources():
    resp = client.post(
        "/copilot",
        json={"query": "What does the resume say about Tally?", "tenant_id": "default"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["answer"]
    assert len(data["sources"]) > 0
    assert data["sources"][0]["source"] == "Adil_Nawaz_Resume_AI_FullStack.pdf"


def test_copilot_tenant_b_has_zero_leak():
    resp = client.post(
        "/copilot",
        json={"query": "What does the resume say about Tally?", "tenant_id": "tenant_b"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["sources"] == []


def test_copilot_unmatched_query_fallback():
    resp = client.post(
        "/copilot",
        json={"query": "Explain quantum entanglement in 2 lines", "tenant_id": "default"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "answer" in data
    assert isinstance(data["sources"], list)