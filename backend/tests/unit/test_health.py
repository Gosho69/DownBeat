from fastapi.testclient import TestClient

from downbeat import __version__
from downbeat.api.main import app


def test_health_returns_ok_and_version():
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}
