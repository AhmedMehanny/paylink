import json
import subprocess


def test_app_compose_service_has_python_http_healthcheck():
    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        check=True,
        capture_output=True,
        text=True,
    )
    compose = json.loads(result.stdout)

    app = compose["services"]["app"]
    healthcheck = app["healthcheck"]

    assert app["ports"][0]["target"] == 8000
    assert app["ports"][0]["published"] == "8000"
    assert healthcheck["test"][:3] == ["CMD", "python", "-c"]
    assert "http://localhost:8000/health" in healthcheck["test"][3]
