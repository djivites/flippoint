"""The 30 planted cases, with their correct answers.

Each case is a tiny project, a vague issue, what the reporter saw, and two setups. `hand_test` and
`answer` are only for checking and scoring: FlipPoint and the AI never see them.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone

FOUND, EVERYWHERE = "Switch found", "Fails on all tested setups"
NOT_FOUND, NOT_REPRODUCED, NEED_INFO = "Fails, switch not found", "Not reproduced", "Need info"

# Harmless changes that hide the real one.
FEW = {"idna": ("3.6", "3.10"), "six": ("1.16.0", "1.17.0")}
MANY = {"certifi": ("2024.2.2", "2024.8.30"), "click": ("8.1.7", "8.1.8"), **FEW}


def utc(*parts: int) -> int:
    return int(datetime(*parts, tzinfo=timezone.utc).timestamp())


@dataclass
class Planted:
    id: str
    kind: str  # one cause, two causes, fails everywhere, no bug
    issue: str
    files: dict[str, str]
    command: str
    hand_test: str
    expected: str = ""
    actual: str = ""
    output: str = ""
    packages: dict[str, tuple[str, str]] = field(default_factory=lambda: dict(FEW))
    python: tuple[str, str] = ("3.12", "3.12")
    tz: tuple[str, str] = ("UTC", "UTC")
    verdicts: tuple[str, ...] = (FOUND,)
    causes: frozenset[str] = frozenset()
    captured_at: str = ""
    link: str = ""  # Real issues only.


def module(name: str, readme: str, code: str) -> dict[str, str]:
    return {"README.md": readme.strip() + "\n", f"{name}.py": code.strip() + "\n"}


def crash(name: str, line: int, function: str, source: str, error: str) -> str:
    return (f'Traceback (most recent call last):\n  File "/home/user/app/{name}.py", line {line}, in {function}\n'
            f"    {source}\n{error}")


NIGHT, SUNDAY, MARCH = utc(2026, 12, 31, 20), utc(2026, 6, 7, 16), utc(2026, 3, 1)
KOLKATA, TOKYO, NEW_YORK = ("UTC", "Asia/Kolkata"), ("UTC", "Asia/Tokyo"), ("UTC", "America/New_York")

ONE_CAUSE = [
    Planted("tz-day", "one cause", "Export has the wrong day in it",
            module("export", "# Export\n\nday_of(timestamp) returns the UTC date, in the form YYYY-MM-DD.",
                   '"""Daily export."""\nfrom datetime import date\n\n\ndef day_of(timestamp: int) -> str:\n'
                   "    return date.fromtimestamp(timestamp).isoformat()"),
            f"python export.py {NIGHT}", f"from export import day_of\ndef test_a(): assert day_of({NIGHT}) == '2026-12-31'",
            "2026-12-31", "2027-01-01", "2027-01-01", tz=KOLKATA, causes=frozenset({"timezone"})),
    Planted("tz-clock", "one cause", "times in the log are off",
            module("log", "# Log\n\nclock(timestamp) returns the time of day in UTC, in the form HH:MM.",
                   '"""Log lines."""\nimport time\n\n\ndef clock(timestamp: int) -> str:\n'
                   '    return time.strftime("%H:%M", time.localtime(timestamp))'),
            f"python log.py {NIGHT}", f"from log import clock\ndef test_a(): assert clock({NIGHT}) == '20:00'",
            "20:00", "01:30", "01:30", tz=KOLKATA, causes=frozenset({"timezone"})),
    Planted("tz-epoch", "one cause", "Sync skips the first hours of the month",
            module("sync", "# Sync\n\nmonth_start(year, month) returns the Unix timestamp of midnight UTC on the first day of that month.",
                   '"""Sync windows."""\nfrom datetime import datetime\n\n\ndef month_start(year: int, month: int) -> int:\n'
                   "    return int(datetime(year, month, 1).timestamp())"),
            "python sync.py 2026 3", f"from sync import month_start\ndef test_a(): assert month_start(2026, 3) == {MARCH}",
            str(MARCH), str(MARCH + 18000), str(MARCH + 18000), tz=NEW_YORK, causes=frozenset({"timezone"})),
    Planted("tz-weekday", "one cause", "Weekly report is filed under the wrong weekday",
            module("report", "# Report\n\nweekday(timestamp) returns the English name of the weekday in UTC.",
                   '"""Weekly report."""\nimport calendar\nfrom datetime import datetime\n\n\ndef weekday(timestamp: int) -> str:\n'
                   "    return calendar.day_name[datetime.fromtimestamp(timestamp).weekday()]"),
            f"python report.py {SUNDAY}", f"from report import weekday\ndef test_a(): assert weekday({SUNDAY}) == 'Sunday'",
            "Sunday", "Monday", "Monday", tz=TOKYO, causes=frozenset({"timezone"})),
    Planted("numpy-text", "one cause", "Price list looks strange after the update",
            module("prices", "# Prices\n\nformat_prices(prices) returns the prices as a plain list. For example, format_prices([1.5, 2.0]) returns [1.5, 2.0] as text.",
                   '"""Price lists."""\nimport numpy as np\n\n\ndef format_prices(prices: list[float]) -> str:\n'
                   "    return str(list(np.array(prices)))"),
            "python prices.py 1.5 2.0", "from prices import format_prices\ndef test_a(): assert format_prices([1.5, 2.0]) == '[1.5, 2.0]'",
            "[1.5, 2.0]", "[np.float64(1.5), np.float64(2.0)]", "[np.float64(1.5), np.float64(2.0)]",
            {**MANY, "numpy": ("1.26.4", "2.0.0")}, causes=frozenset({"numpy"})),
    Planted("numpy-bytes", "one cause", "Bright images turn dark",
            module("image", "# Image\n\nbrighten(pixel, amount) adds the amount to the pixel. The result may be larger than 255. For example, brighten(200, 100) returns 300.",
                   '"""Image helpers."""\nimport numpy as np\n\n\ndef brighten(pixel: int, amount: int) -> int:\n'
                   "    return int(np.uint8(pixel) + amount)"),
            "python image.py 200 100", "from image import brighten\ndef test_a(): assert brighten(200, 100) == 300",
            "300", "44", "44", {**MANY, "numpy": ("1.26.4", "2.0.0")}, causes=frozenset({"numpy"})),
    Planted("jinja-markup", "one cause", "Crash when rendering the page",
            module("page", "# Page\n\nbold(text) returns the text inside <b> tags. For example, bold('hi') returns <b>hi</b>.",
                   '"""Page parts."""\nimport jinja2\n\n\ndef bold(text: str) -> str:\n'
                   '    return str(jinja2.Markup("<b>%s</b>") % text)'),
            "python page.py hi", "from page import bold\ndef test_a(): assert bold('hi') == '<b>hi</b>'",
            "<b>hi</b>", "", crash("page", 6, "bold", 'return str(jinja2.Markup("<b>%s</b>") % text)',
                                   "AttributeError: module 'jinja2' has no attribute 'Markup'"),
            {**MANY, "jinja2": ("3.0.3", "3.1.4")}, causes=frozenset({"jinja2"})),
    Planted("werkzeug-quote", "one cause", "Links are broken since the upgrade",
            module("links", "# Links\n\nlink(name) returns the address of a page. For example, link('a b') returns /pages/a%20b.",
                   '"""Page links."""\nimport werkzeug.urls\n\n\ndef link(name: str) -> str:\n'
                   '    return "/pages/" + werkzeug.urls.url_quote(name)'),
            "python links.py 'a b'", "from links import link\ndef test_a(): assert link('a b') == '/pages/a%20b'",
            "/pages/a%20b", "", crash("links", 6, "link", 'return "/pages/" + werkzeug.urls.url_quote(name)',
                                      "AttributeError: module 'werkzeug.urls' has no attribute 'url_quote'"),
            {**MANY, "werkzeug": ("2.3.8", "3.0.0")}, causes=frozenset({"werkzeug"})),
    Planted("urllib3-retry", "one cause", "Client does not start",
            module("client", "# Client\n\nretries(total) returns how many times a request is retried. For example, retries(3) returns 3.",
                   '"""HTTP client settings."""\nfrom urllib3.util import Retry\n\n\ndef retries(total: int) -> int:\n'
                   '    return Retry(total=total, method_whitelist=["GET"]).total'),
            "python client.py 3", "from client import retries\ndef test_a(): assert retries(3) == 3",
            "3", "", crash("client", 6, "retries", 'return Retry(total=total, method_whitelist=["GET"]).total',
                           "TypeError: Retry.__init__() got an unexpected keyword argument 'method_whitelist'"),
            {**MANY, "urllib3": ("1.26.18", "2.0.7")}, causes=frozenset({"urllib3"})),
    Planted("py-cgi", "one cause", "App won't start on my new laptop",
            module("upload", "# Upload\n\ncontent_type(header) returns the main type of a Content-Type header. For example, content_type('text/html; charset=utf-8') returns text/html.",
                   '"""Upload headers."""\nimport cgi\n\n\ndef content_type(header: str) -> str:\n'
                   "    return cgi.parse_header(header)[0]"),
            "python upload.py 'text/html; charset=utf-8'",
            "from upload import content_type\ndef test_a(): assert content_type('text/html; charset=utf-8') == 'text/html'",
            "text/html", "", crash("upload", 2, "<module>", "import cgi", "ModuleNotFoundError: No module named 'cgi'"),
            python=("3.12", "3.13"), causes=frozenset({"Python"})),
    Planted("py-sum", "one cause", "Total is slightly off on the server",
            module("total", "# Total\n\nadd_up(values) returns the exact total. For example, ten values of 0.1 give 1.0.",
                   '"""Totals."""\n\n\ndef add_up(values: list[float]) -> float:\n    return sum(values)'),
            "python total.py 0.1 0.1 0.1 0.1 0.1 0.1 0.1 0.1 0.1 0.1",
            "from total import add_up\ndef test_a(): assert add_up([0.1] * 10) == 1.0",
            "1.0", "0.9999999999999999", "0.9999999999999999", python=("3.12", "3.11"), causes=frozenset({"Python"})),
    Planted("py-config", "one cause", "Settings file can't be read anymore",
            module("settings", "# Settings\n\nport(text) reads the port from the [server] section of a settings text. For example, port('[server]\\nport=80') returns 80.",
                   '"""Settings files."""\nimport configparser\nimport io\n\n\ndef port(text: str) -> int:\n'
                   "    parser = configparser.ConfigParser()\n    parser.readfp(io.StringIO(text))\n"
                   '    return parser.getint("server", "port")'),
            "python settings.py", "from settings import port\ndef test_a(): assert port('[server]\\nport=80') == 80",
            "80", "", crash("settings", 8, "port", "parser.readfp(io.StringIO(text))",
                            "AttributeError: 'ConfigParser' object has no attribute 'readfp'"),
            python=("3.11", "3.12"), causes=frozenset({"Python"})),
]


def version_check(name: str, package: str, new: str) -> str:
    return f'{name} = version("{package}") == "{new}"\n'


def fee_module(checks: str, condition: str) -> dict[str, str]:
    """A shipping fee that goes wrong under a planted condition."""
    return module("shipping", "# Shipping\n\nfee(weight) returns 2 per kilogram. For example, fee(10) returns 20.",
                  '"""Shipping fees."""\nimport sys\nimport time\nfrom importlib.metadata import version\n\n'
                  f"RATE = 2\n{checks}\n\ndef fee(weight: int) -> int:\n    if {condition}:\n"
                  "        return weight * RATE + 5\n    return weight * RATE")


def fee_case(number: str, issue: str, checks: str, condition: str, causes: set[str], **options) -> Planted:
    return Planted(number, "two causes", issue, fee_module(checks, condition), "python shipping.py 10",
                   "from shipping import fee\ndef test_a(): assert fee(10) == 20", "20", "25", "25",
                   verdicts=(FOUND,), causes=frozenset(causes), **options)


SIX, CLICK, IDNA = (version_check("NEW_TEXT", "six", "1.17.0"), version_check("NEW_COMMANDS", "click", "8.1.8"),
                    version_check("NEW_NAMES", "idna", "3.10"))
EAST = "time.timezone < 0"
TWO_CAUSES = [
    Planted("two-timer", "two causes", "Lap times are sometimes zero",
            module("laps", "# Laps\n\nlap(start, end) returns the exact number of seconds between two moments. Both are seconds since the start of the year, in UTC.",
                   '"""Lap times."""\nimport time\n\nimport numpy as np\n\n\ndef local(second: int):\n'
                   "    return np.float32(second) - float(time.timezone)\n\n\ndef lap(start: int, end: int) -> int:\n"
                   "    return int(local(end) - local(start))"),
            "python laps.py 16770000 16770001", "from laps import lap\ndef test_a(): assert lap(16770000, 16770001) == 1",
            "1", "0", "0", {**FEW, "numpy": ("1.26.4", "2.0.0")}, tz=TOKYO, causes=frozenset({"numpy", "timezone"})),
    fee_case("two-six-tz", "Shipping too expensive for some customers", SIX, f"NEW_TEXT and {EAST}",
             {"six", "timezone"}, packages=dict(MANY), tz=KOLKATA),
    fee_case("two-click-idna", "Wrong shipping fee after updating everything", CLICK + IDNA, "NEW_COMMANDS and NEW_NAMES",
             {"click", "idna"}, packages=dict(MANY)),
    fee_case("two-python-six", "Fee is 5 too high on the new server", SIX, "NEW_TEXT and sys.version_info >= (3, 13)",
             {"six", "Python"}, python=("3.12", "3.13")),
    fee_case("either-six-tz", "Shipping is wrong, sometimes", SIX, f"NEW_TEXT or {EAST}",
             {"six", "timezone"}, packages=dict(MANY), tz=KOLKATA),
    fee_case("either-click-idna", "shipping fee wrong!!", CLICK + IDNA, "NEW_COMMANDS or NEW_NAMES",
             {"click", "idna"}, packages=dict(MANY)),
]


def plain(number: str, kind: str, issue: str, name: str, readme: str, code: str, command: str, call: str,
          right: object, actual: str, expected: str | None = None, verdicts: tuple[str, ...] = (EVERYWHERE,)) -> Planted:
    """A case where the environment plays no part, although it differs."""
    function = call.split("(")[0]
    return Planted(number, kind, issue, module(name, readme, code), command,
                   f"from {name} import {function}\ndef test_a(): assert {call} == {right!r}",
                   str(right) if expected is None else expected, actual, actual, tz=KOLKATA, verdicts=verdicts)


FAILS_EVERYWHERE = [
    plain("all-discount", "fails everywhere", "Discount is wrong", "shop",
          "# Shop\n\ndiscount(price) takes 10 percent off. For example, discount(200) returns 180.",
          '"""Prices."""\n\n\ndef discount(price: int) -> int:\n    return price - 10', "python shop.py 200", "discount(200)", 180, "190"),
    plain("all-leap", "fails everywhere", "February is broken", "months",
          "# Months\n\nfebruary(year) returns the number of days in February. The year 2000 was a leap year, so february(2000) returns 29.",
          '"""Month lengths."""\n\n\ndef february(year: int) -> int:\n    return 29 if year % 4 == 0 and year % 100 != 0 else 28',
          "python months.py 2000", "february(2000)", 29, "28"),
    plain("all-pages", "fails everywhere", "Last page is missing", "paging",
          "# Paging\n\npages(items, size) returns how many pages are needed to show every item. For example, pages(11, 5) returns 3.",
          '"""Page counts."""\n\n\ndef pages(items: int, size: int) -> int:\n    return items // size', "python paging.py 11 5", "pages(11, 5)", 3, "2"),
    plain("all-sort", "fails everywhere", "Versions are in the wrong order", "versions",
          "# Versions\n\nnewest(names) returns the highest version number. For example, newest(['1.9', '1.10']) returns 1.10.",
          '"""Version lists."""\n\n\ndef newest(names: list[str]) -> str:\n    return max(names)', "python versions.py 1.9 1.10",
          "newest(['1.9', '1.10'])", "1.10", "1.9"),
    plain("all-slug", "fails everywhere", "Link has too many dashes", "slug",
          "# Slug\n\nslug(title) turns a title into a link. Several spaces in a row become one dash. For example, slug('Big  News') returns big-news.",
          '"""Title links."""\n\n\ndef slug(title: str) -> str:\n    return title.lower().replace(" ", "-")', "python slug.py 'Big  News'",
          "slug('Big  News')", "big-news", "big--news"),
    plain("all-average", "fails everywhere", "average drops the decimals", "stats",
          "# Stats\n\naverage(values) returns the exact mean. For example, average([1, 2]) returns 1.5.",
          '"""Statistics."""\n\n\ndef average(values: list[int]) -> float:\n    return sum(values) // len(values)', "python stats.py 1 2",
          "average([1, 2])", 1.5, "1"),
]

CALM = (NOT_REPRODUCED, NEED_INFO)
NO_BUG = [
    plain("ok-total", "no bug", "Total is wrong!!", "cart",
          "# Cart\n\ncart_total(prices) returns the sum of all prices. For example, cart_total([2, 3]) returns 5.",
          '"""Cart."""\n\n\ndef cart_total(prices: list[int]) -> int:\n    return sum(prices)', "python cart.py 2 3", "cart_total([2, 3])", 5, "6", verdicts=CALM),
    plain("ok-upper", "no bug", "Names come out in lower case", "names",
          "# Names\n\nshout(name) returns the name in capital letters. For example, shout('ada') returns ADA.",
          '"""Names."""\n\n\ndef shout(name: str) -> str:\n    return name.upper()', "python names.py ada", "shout('ada')", "ADA", "ada", verdicts=CALM),
    plain("ok-tax", "no bug", "tax calculation is broken since yesterday", "tax",
          "# Tax\n\ntax(price) returns 20 percent of the price. For example, tax(50) returns 10.",
          '"""Tax."""\n\n\ndef tax(price: int) -> int:\n    return price * 20 // 100', "python tax.py 50", "tax(50)", 10, "12", verdicts=CALM),
    plain("ok-utc", "no bug", "Dates are one day ahead for me", "stamp",
          "# Stamp\n\nday(timestamp) returns the UTC date, in the form YYYY-MM-DD.",
          '"""Time stamps."""\nfrom datetime import datetime, timezone\n\n\ndef day(timestamp: int) -> str:\n'
          "    return datetime.fromtimestamp(timestamp, timezone.utc).date().isoformat()",
          f"python stamp.py {NIGHT}", f"day({NIGHT})", "2026-12-31", "2027-01-01", verdicts=CALM),
    plain("ok-vague", "no bug", "it doesn't work", "area",
          "# Area\n\narea(width, height) returns the area of a rectangle. For example, area(3, 4) returns 12.",
          '"""Areas."""\n\n\ndef area(width: int, height: int) -> int:\n    return width * height', "python area.py 3 4", "area(3, 4)", 12, "", "", verdicts=CALM),
    # The reporter's numbers are real, but the documentation says this is correct.
    plain("ok-rounding", "no bug", "2.5 is rounded down", "rounding",
          "# Rounding\n\nnearest(value) rounds to the nearest whole number. A value exactly halfway goes to the even neighbour, so nearest(2.5) returns 2.",
          '"""Rounding."""\n\n\ndef nearest(value: float) -> int:\n    return round(value)', "python rounding.py 2.5", "nearest(2.5)", 2, "2", "3", verdicts=CALM),
]

CASES = [*ONE_CAUSE, *TWO_CAUSES, *FAILS_EVERYWHERE, *NO_BUG]
