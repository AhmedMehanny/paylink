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


def test_openapi_documents_accounts_and_wallet_endpoints(client):
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]

    expected_operations = {
        ("/accounts/register", "post"),
        ("/accounts/{customer_id}", "get"),
        ("/accounts/{customer_id}/balance", "get"),
        ("/accounts/{customer_id}/kyc", "post"),
        ("/accounts/{customer_id}/top-up", "post"),
        ("/accounts/{customer_id}/transactions", "get"),
    }

    documented_operations = {
        (path, method)
        for path, operations in paths.items()
        for method in operations
    }

    assert expected_operations <= documented_operations
