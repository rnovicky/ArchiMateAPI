def test_health_check_returns_ok(unauthenticated_client):
    """/health must not require auth and must report ok."""
    resp = unauthenticated_client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
