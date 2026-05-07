from __future__ import annotations

from typing import Optional

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from orchestrator.triage import Issue


class SonarClient:
    BASE_PAGE_SIZE = 500
    MAX_PAGES = 20

    def __init__(self, base_url: str, token: str) -> None:
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            auth=(token, ""),
            timeout=30.0,
        )

    def fetch_issues(
        self,
        project_key: str,
        *,
        severities: Optional[list[str]] = None,
        rules: Optional[list[str]] = None,
        statuses: Optional[list[str]] = None,
    ) -> list[Issue]:
        if statuses is None:
            statuses = ["OPEN", "REOPENED", "CONFIRMED"]

        params: dict[str, str] = {
            "projectKeys": project_key,
            "ps": str(self.BASE_PAGE_SIZE),
            "statuses": ",".join(statuses),
        }
        if severities:
            params["severities"] = ",".join(severities)
        if rules:
            params["rules"] = ",".join(rules)

        all_issues: list[Issue] = []
        for page in range(1, self.MAX_PAGES + 1):
            params["p"] = str(page)
            data = self._fetch_page(params)
            raw_issues = data.get("issues", [])
            all_issues.extend(
                self._parse_issue(r, project_key) for r in raw_issues
            )
            total = data.get("total", 0)
            if len(all_issues) >= total or len(raw_issues) < self.BASE_PAGE_SIZE:
                break

        return all_issues

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10))
    def _fetch_page(self, params: dict[str, str]) -> dict:
        response = self._client.get("/api/issues/search", params=params)
        response.raise_for_status()
        return response.json()

    def _parse_issue(self, raw: dict, project_key: str) -> Issue:
        component = raw.get("component", "")
        # Strip "projectKey:path/..." → "path/..."
        if ":" in component:
            file_path = component.split(":", 1)[1]
        else:
            file_path = component

        return Issue(
            key=raw["key"],
            rule=raw.get("rule", ""),
            component=component,
            file_path=file_path,
            line=raw.get("line"),
            message=raw.get("message", ""),
            severity=raw.get("severity", "MAJOR"),
            effort=raw.get("effort"),
            status="queued",
            project_key=project_key,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "SonarClient":
        return self

    def __exit__(self, *_) -> None:
        self.close()
