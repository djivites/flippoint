"""Download headers."""
from werkzeug.urls import url_quote


def header(name: str) -> str:
    return url_quote(name)
