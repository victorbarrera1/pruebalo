"""Post the review as one sticky pull request comment that is updated on every push."""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx

from pruebalo.report import COMMENT_MARKER


class GitHubError(RuntimeError):
    """Raised when the pull request or the API can't be reached."""


def pr_number(event_path: str | None = None) -> int:
    """Read the pull request number from the Actions event payload."""
    path = event_path or os.environ.get("GITHUB_EVENT_PATH")
    if not path:
        raise GitHubError("GITHUB_EVENT_PATH is not set; pass --pr")
    event = json.loads(Path(path).read_text("utf-8"))
    number = (event.get("pull_request") or {}).get("number") or event.get("number")
    if not number:
        raise GitHubError("this event is not a pull request; pass --pr")
    return int(number)


def upsert_comment(
    repository: str,
    number: int,
    body: str,
    token: str,
    api_url: str = "https://api.github.com",
    client: httpx.Client | None = None,
) -> str:
    """Create the pruebalo comment, or edit it in place if it already exists.

    Returns ``"created"`` or ``"updated"``.
    """
    if COMMENT_MARKER not in body:
        body = f"{COMMENT_MARKER}\n{body}"
    http = client or httpx.Client(timeout=30)
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    base = f"{api_url.rstrip('/')}/repos/{repository}"
    try:
        existing = None
        page = 1
        while existing is None:
            response = http.get(
                f"{base}/issues/{number}/comments",
                params={"per_page": 100, "page": page},
                headers=headers,
            )
            response.raise_for_status()
            comments = response.json()
            existing = next((c for c in comments if COMMENT_MARKER in c.get("body", "")), None)
            if len(comments) < 100:
                break
            page += 1
        if existing:
            response = http.patch(
                f"{base}/issues/comments/{existing['id']}", json={"body": body}, headers=headers
            )
            response.raise_for_status()
            return "updated"
        response = http.post(
            f"{base}/issues/{number}/comments", json={"body": body}, headers=headers
        )
        response.raise_for_status()
        return "created"
    except httpx.HTTPStatusError as exc:
        hint = ""
        if exc.response.status_code in (403, 404):
            hint = " (does the workflow grant `pull-requests: write`?)"
        raise GitHubError(f"GitHub answered {exc.response.status_code}{hint}") from exc
    except httpx.HTTPError as exc:
        raise GitHubError(f"could not reach GitHub: {exc}") from exc
    finally:
        if client is None:
            http.close()
