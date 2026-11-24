def test_missing_api_key_returns_401(unauthenticated_client):
    resp = unauthenticated_client.get("/api/v2/models")
    assert resp.status_code == 401


def test_wrong_api_key_returns_401(unauthenticated_client):
    resp = unauthenticated_client.get(
        "/api/v2/models", headers={"X-API-Key": "not-the-right-key"}
    )
    assert resp.status_code == 401


def test_correct_api_key_passes(client):
    resp = client.get("/api/v2/models")
    assert resp.status_code == 200


def test_docs_and_openapi_do_not_require_auth(unauthenticated_client):
    assert unauthenticated_client.get("/openapi.json").status_code == 200
    assert unauthenticated_client.get("/docs").status_code == 200
