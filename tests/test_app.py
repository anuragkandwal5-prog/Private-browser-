import pytest
from app import app, is_safe_public_url


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def test_health_endpoint(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.get_json()["status"] == "ok"


def test_index_renders(client):
    res = client.get("/")
    assert res.status_code == 200
    assert b"Aura Personal Browser" in res.data


def test_ssrf_protection():
    assert is_safe_public_url("http://127.0.0.1:5000")[0] is False
    assert is_safe_public_url("http://192.168.1.1")[0] is False
    assert is_safe_public_url("file:///etc/passwd")[0] is False


def test_detect_media_rejects_invalid_url(client):
    res = client.post("/api/detect-media", json={"url": "http://localhost:8080/secret.mp4"})
    assert res.status_code == 400
    assert res.get_json()["ok"] is False


def test_reader_mode_rejects_invalid_scheme(client):
    res = client.post("/api/reader", json={"url": "ftp://example.com/file"})
    assert res.status_code == 400
