"""Search for known package changes and put the likeliest suspects first."""

import os
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

from tavily import TavilyClient

from backend.models import Difference, Suspect
from backend.services.ai import AI, AIError
from backend.storage.cache import Cache
from backend.storage.project import imported

MAX_SEARCHES = 5
NO_EVIDENCE = "no evidence found"
# Packages whose import name differs from the package name.
IMPORT_NAMES = {"pyyaml": "yaml", "pillow": "PIL", "scikit-learn": "sklearn", "opencv-python": "cv2",
                "beautifulsoup4": "bs4", "python-dateutil": "dateutil", "attrs": "attr",
                "pyjwt": "jwt", "python-dotenv": "dotenv", "protobuf": "google"}


def imports_first(differences: list[Difference], files: dict[str, str]) -> list[Difference]:
    used = {name.lower() for name in imported(files)}

    def is_direct(difference: Difference) -> bool:
        name = IMPORT_NAMES.get(difference.name, difference.name.replace("-", "_"))
        return name.lower() in used

    return sorted(differences, key=lambda d: not is_direct(d))


def without_search(differences: list[Difference], files: dict[str, str]) -> list[Difference]:
    """The test order when no search is made."""
    # A timezone needs no new image, so it is the cheapest check. A new Python is the slowest.
    return ([d for d in differences if d.kind == "timezone"]
            + imports_first([d for d in differences if d.kind == "package"], files)
            + [d for d in differences if d.kind == "python"])


def tavily_search(query: str) -> list[dict]:
    client = TavilyClient(os.environ.get("TAVILY_API_KEY", ""))
    found = client.search(query, max_results=4, timeout=20)["results"]
    return [{"title": r["title"], "url": r["url"], "content": r["content"][:400]} for r in found]


def search_query(difference: Difference, symptom: str) -> str:
    """Ask for release notes first. Leading with the symptom finds unrelated forum posts."""
    since = f" since {difference.working}" if difference.working else ""
    return (f"{difference.name} {difference.reporter or difference.working} release notes changelog "
            f"breaking changes{since}. {symptom}")[:380]


class Research:
    def __init__(self, cache: Cache, search=tavily_search, hidden: str = ""):
        """`hidden` is an address whose pages are left out, such as the issue under test."""
        self.cache, self.search, self.hidden = cache, search, hidden.lower()

    def rank(self, differences: list[Difference], symptom: str, files: dict[str, str],
             ai: AI) -> tuple[list[Suspect], list[str]]:
        """Return every difference in test order, and notes about anything that went wrong."""
        plain = without_search(differences, files)
        packages = [d for d in plain if d.kind == "package"]
        first = [Suspect(difference=d, reason="cheapest to test")
                 for d in differences if d.kind == "timezone"]
        last = [Suspect(difference=d, reason="slowest to test")
                for d in differences if d.kind == "python"]
        if len(packages) < 2:
            # Nothing to rank, so do not spend credits.
            return first + [Suspect(difference=d) for d in packages] + last, []

        notes, results = [], {}

        def look_up(difference: Difference) -> list[dict] | Exception:
            query = search_query(difference, symptom)
            try:
                found = self.cache.get({"service": "tavily", "query": query}, lambda: self.search(query))
                return [r for r in found if not self.hidden or self.hidden not in r["url"].lower()]
            except Exception as error:  # The Tavily client raises many unrelated types.
                return error

        searched = packages
        if len(packages) > MAX_SEARCHES:
            # Do not miss a package that the error names. Only the searches change, not the test order.
            words = set(re.findall(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", symptom.lower()))
            searched = sorted(packages, key=lambda d: d.name not in words)[:MAX_SEARCHES]
        with ThreadPoolExecutor(MAX_SEARCHES) as pool:
            for difference, found in zip(searched, pool.map(look_up, searched)):
                if not isinstance(found, Exception):
                    results[difference.name] = found
                elif not notes:
                    notes.append(f"Tavily search failed ({type(found).__name__}), "
                                 "so some packages have no evidence.")
        if not any(results.values()):
            notes.append("No search evidence, so packages are tested in their original order.")
            return first + [Suspect(difference=d, reason=NO_EVIDENCE) for d in packages] + last, notes

        try:
            ranking = ai.rank(symptom, packages, results, files).packages
        except AIError as error:
            notes.append(f"Ranking failed, so packages are tested in their original order. {error}")
            ranking = []
        left = {d.name: d for d in packages}
        ranked = []
        for item in ranking:
            difference = left.pop(item.name, None)
            if difference is None:
                continue  # Invented or repeated name.
            # Keep a link only if the search really returned it for this package.
            urls = {r["url"] for r in results.get(item.name, [])}
            link = item.link if item.link in urls and urlparse(item.link).scheme in ("http", "https") else None
            ranked.append(Suspect(difference=difference, link=link,
                                  reason=item.reason if link else NO_EVIDENCE))
        ranked += [Suspect(difference=d, reason=NO_EVIDENCE) for d in left.values()]
        return first + ranked + last, notes
