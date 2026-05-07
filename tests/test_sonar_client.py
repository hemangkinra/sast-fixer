import json
import pytest
import respx
import httpx

from orchestrator.sonar_client import SonarClient


SONAR_URL = "http://sonar.local"
TOKEN = "test-token"


def _make_raw_issue(key: str, rule: str = "java:S3649", project: str = "myapp") -> dict:
    return {
        "key": key,
        "rule": rule,
        "component": f"{project}:src/main/java/Dao.java",
        "line": 42,
        "message": "SQL injection possible here",
        "severity": "CRITICAL",
        "effort": "5min",
        "status": "OPEN",
    }


@respx.mock
def test_fetch_issues_returns_all_on_single_page() -> None:
    respx.get(f"{SONAR_URL}/api/issues/search").mock(
        return_value=httpx.Response(
            200,
            json={
                "total": 2,
                "p": 1,
                "ps": 500,
                "issues": [
                    _make_raw_issue("k1"),
                    _make_raw_issue("k2"),
                ],
            },
        )
    )
    client = SonarClient(SONAR_URL, TOKEN)
    issues = client.fetch_issues("myapp")
    assert len(issues) == 2
    assert issues[0].key == "k1"
    assert issues[1].key == "k2"


@respx.mock
def test_fetch_issues_paginates_across_pages() -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        page = int(request.url.params.get("p", "1"))
        if page == 1:
            issues = [_make_raw_issue(f"k{i}") for i in range(500)]
            return httpx.Response(200, json={"total": 501, "p": 1, "ps": 500, "issues": issues})
        else:
            return httpx.Response(200, json={"total": 501, "p": 2, "ps": 500, "issues": [_make_raw_issue("k500")]})

    respx.get(f"{SONAR_URL}/api/issues/search").mock(side_effect=handler)
    client = SonarClient(SONAR_URL, TOKEN)
    issues = client.fetch_issues("myapp")
    assert len(issues) == 501
    assert call_count == 2


@respx.mock
def test_fetch_issues_strips_project_key_from_component() -> None:
    respx.get(f"{SONAR_URL}/api/issues/search").mock(
        return_value=httpx.Response(
            200,
            json={
                "total": 1,
                "p": 1,
                "ps": 500,
                "issues": [_make_raw_issue("k1", project="myapp")],
            },
        )
    )
    client = SonarClient(SONAR_URL, TOKEN)
    issues = client.fetch_issues("myapp")
    assert issues[0].file_path == "src/main/java/Dao.java"
    assert issues[0].component == "myapp:src/main/java/Dao.java"


@respx.mock
def test_fetch_issues_filters_by_severity() -> None:
    captured_params = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured_params.update(dict(request.url.params))
        return httpx.Response(200, json={"total": 0, "p": 1, "ps": 500, "issues": []})

    respx.get(f"{SONAR_URL}/api/issues/search").mock(side_effect=handler)
    client = SonarClient(SONAR_URL, TOKEN)
    client.fetch_issues("myapp", severities=["BLOCKER", "CRITICAL"])
    assert captured_params.get("severities") == "BLOCKER,CRITICAL"


@respx.mock
def test_fetch_issues_retries_on_server_error() -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count < 3:
            return httpx.Response(503, json={"errors": [{"msg": "Service Unavailable"}]})
        return httpx.Response(200, json={"total": 1, "p": 1, "ps": 500, "issues": [_make_raw_issue("k1")]})

    respx.get(f"{SONAR_URL}/api/issues/search").mock(side_effect=handler)
    client = SonarClient(SONAR_URL, TOKEN)
    issues = client.fetch_issues("myapp")
    assert len(issues) == 1
    assert call_count == 3


@respx.mock
def test_fetch_issues_empty_project() -> None:
    respx.get(f"{SONAR_URL}/api/issues/search").mock(
        return_value=httpx.Response(200, json={"total": 0, "p": 1, "ps": 500, "issues": []})
    )
    client = SonarClient(SONAR_URL, TOKEN)
    issues = client.fetch_issues("empty-project")
    assert issues == []


@respx.mock
def test_fetch_issues_sets_status_queued() -> None:
    respx.get(f"{SONAR_URL}/api/issues/search").mock(
        return_value=httpx.Response(
            200,
            json={"total": 1, "p": 1, "ps": 500, "issues": [_make_raw_issue("k1")]},
        )
    )
    client = SonarClient(SONAR_URL, TOKEN)
    issues = client.fetch_issues("myapp")
    assert issues[0].status == "queued"
