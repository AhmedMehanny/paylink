from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from src.main import app
from src.shared.database import get_db

client = TestClient(app)


def test_root():
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {
        "message": "Welcome to PayLink API"
    }


def test_health_reports_database_up(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "up", "database": "up"}


def test_health_reports_database_down_when_query_fails(client):
    class FailingSession:
        def execute(self, statement):
            raise OperationalError("SELECT 1", {}, RuntimeError("database down"))

    def override_get_db():
        yield FailingSession()

    app.dependency_overrides[get_db] = override_get_db

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "down"}
