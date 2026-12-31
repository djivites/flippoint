"""A one-page website."""
from flask import Flask

site = Flask(__name__)


@site.get("/")
def home() -> str:
    return "Hello, world!"


def home_page() -> str:
    return site.test_client().get("/").text


if __name__ == "__main__":
    print(home_page())
