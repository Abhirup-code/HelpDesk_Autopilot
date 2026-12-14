"""A handler that raises is still a request, and a 500 is the one worth alerting on."""

from fastapi.testclient import TestClient


def series(client: TestClient, needle: str) -> list[str]:
    return [
        line
        for line in client.get("/metrics").text.splitlines()
        # _total only: prometheus_client also emits a _created line per series.
        if line.startswith("helpdesk_http_requests_total") and needle in line
    ]


def crashing(app):
    @app.get("/boom")
    async def boom():
        raise RuntimeError("a real bug, not an HTTPException")

    return TestClient(app, raise_server_exceptions=False)


def test_a_crashed_request_is_counted_as_a_500(app):
    client = crashing(app)
    assert client.get("/boom").status_code == 500
    assert any('status="500"' in line for line in series(client, "/boom"))


def test_a_crashed_request_is_timed_too(app):
    client = crashing(app)
    client.get("/boom")
    body = client.get("/metrics").text
    assert 'helpdesk_http_request_seconds_count{method="GET",route="/boom"} 1.0' in body


def test_the_exception_still_reaches_the_caller(app):
    import pytest

    @app.get("/boom")
    async def boom():
        raise RuntimeError("a real bug")

    with pytest.raises(RuntimeError, match="a real bug"):
        TestClient(app, raise_server_exceptions=True).get("/boom")


def test_an_ordinary_request_is_counted_once(client):
    client.get("/health")
    assert len(series(client, 'route="/health"')) == 1


def test_the_metrics_route_still_counts_itself_out(client):
    client.get("/metrics")
    assert series(client, 'route="/metrics"') == []
