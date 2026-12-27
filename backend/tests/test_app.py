from fastapi.testclient import TestClient

from app.main import app

def test_live_pages(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/a.db")
    with TestClient(app) as c:
        assert c.get("/health").json()["database"] == "ok"
