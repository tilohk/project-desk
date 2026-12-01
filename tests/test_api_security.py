import pytest
from fastapi.testclient import TestClient

from project_desk.api.security import allowed_origins_for


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765", "[::1]:8765", "localhost"])
def test_loopback_host_headers_are_accepted(client: TestClient, host: str) -> None:
    assert client.get("/health", headers={"host": host}).status_code == 200


@pytest.mark.parametrize("host", ["evil.example:8765", "evil.example", "192.168.1.5:8765", ""])
def test_other_host_headers_are_refused(client: TestClient, host: str) -> None:
    # DNS rebinding: a malicious domain resolving to 127.0.0.1 still sends its own name.
    response = client.get("/api/projects", headers={"host": host})

    assert response.status_code == 403
    assert response.json() == {"detail": "host not allowed"}


def test_cross_site_writes_are_refused(client: TestClient) -> None:
    response = client.post(
        "/api/tags", json={"name": "dub"}, headers={"origin": "https://evil.example"}
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "cross-site request refused"}
    assert client.get("/api/tags").json() == []


@pytest.mark.parametrize("origin", ["http://127.0.0.1:8765", "http://localhost:5173"])
def test_writes_from_the_app_and_dev_ui_are_allowed(client: TestClient, origin: str) -> None:
    response = client.post("/api/tags", json={"name": "dub"}, headers={"origin": origin})

    assert response.status_code == 201


def test_cross_site_reads_get_no_cors_headers(client: TestClient) -> None:
    response = client.get("/api/projects", headers={"origin": "https://evil.example"})

    assert "access-control-allow-origin" not in response.headers


def test_form_posts_are_refused(client: TestClient) -> None:
    # A plain HTML form on any website can send this without a CORS preflight.
    response = client.post("/api/tags", data={"name": "dub"})

    assert response.status_code == 415
    assert client.get("/api/tags").json() == []


def test_writes_without_a_body_need_no_content_type(client: TestClient) -> None:
    assert client.post("/api/scan").status_code == 200


def test_extra_origins_must_be_loopback() -> None:
    assert "http://localhost:5173" in allowed_origins_for(8765, ("http://localhost:5173",))
    with pytest.raises(ValueError, match="must be on loopback"):
        allowed_origins_for(8765, ("https://evil.example",))
