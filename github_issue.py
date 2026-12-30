"""Load a public GitHub issue by its link."""

import json
import re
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


def load_issue(link: str) -> str:
    """Return the title and text. Only api.github.com is ever contacted."""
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
    return f"{issue.get('title') or ''}\n\n{issue.get('body') or ''}".strip()[:MAX_CHARS]
