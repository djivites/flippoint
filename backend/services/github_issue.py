"""Load a public GitHub issue by its link."""

import json
import re
from dataclasses import dataclass
import urllib.error
import urllib.request

MAX_CHARS = 20_000


class IssueError(Exception):
    """The issue could not be loaded. The message is safe to show."""


def api_url(link: str) -> str:
    match = re.fullmatch(
        r"(?:https?://)?(?:www\.)?github\.com/([\w.-]+)/([\w.-]+)/issues/(\d+)(?:[/?#].*)?", link.strip())
    if not match:
        raise IssueError("Use a link such as https://github.com/owner/project/issues/123")
    return "https://api.github.com/repos/{}/{}/issues/{}".format(*match.groups())


@dataclass
class Issue:
    title: str
    body: str
    created: str  # Such as 2023-10-02T03:39:35Z.
    link: str
    name: str  # Such as pallets/werkzeug issue 2789.

    @property
    def text(self) -> str:
        return f"{self.title}\n\n{self.body}".strip()[:MAX_CHARS]


def load_issue(link: str) -> str:
    """Return the title and text."""
    return fetch_issue(link).text


def fetch_issue(link: str) -> Issue:
    """Only api.github.com is ever contacted."""
    request = urllib.request.Request(api_url(link), headers={
        "Accept": "application/vnd.github+json", "User-Agent": "flippoint"})
    try:
        with urllib.request.urlopen(request, timeout=15) as reply:
            issue = json.load(reply)
    except urllib.error.HTTPError as error:
        messages = {404: "GitHub has no public issue at that link.", 410: "That issue was deleted."}
        message = messages.get(error.code, f"GitHub refused the request (error {error.code}). "
                                           "Paste the issue text instead.")
        if error.headers.get("x-ratelimit-remaining") == "0":
            message = "GitHub's hourly limit is reached. Paste the issue text instead."
        raise IssueError(message) from error
    except (OSError, ValueError) as error:
        raise IssueError("GitHub could not be reached. Paste the issue text instead.") from error
    if "pull_request" in issue:
        raise IssueError("That link is a pull request, not an issue.")
    owner, project, number = api_url(link).split("/repos/")[1].replace("/issues/", "/").split("/")
    return Issue(title=issue.get("title") or "", body=(issue.get("body") or "")[:MAX_CHARS],
                 created=issue.get("created_at") or "", link=f"https://github.com/{owner}/{project}/issues/{number}",
                 name=f"{owner}/{project} issue {number}")
