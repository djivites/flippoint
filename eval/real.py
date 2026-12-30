"""Real, solved GitHub issues, each reduced to a tiny project with the same fault.

The issue texts are shortened. Versions, errors and results come from the issues. Each issue's own
page is hidden from the search.
"""

from planted import FEW, FOUND, MANY, Planted, crash, module


def real(number: str, link: str, issue: str, files: dict[str, str], command: str, hand_test: str, cause: str,
         **options) -> Planted:
    return Planted(number, "real issue", issue, files, command, hand_test, verdicts=(FOUND,),
                   causes=frozenset({cause}), link=link, **options)


CASES = [
    real("real-werkzeug", "https://github.com/pallets/werkzeug/issues/2789",
         "werkzeug 3.0.0 Import issue with url_quote. Not getting this issue with versions before 3.0.0.",
         module("download", "# Download\n\nheader(name) returns the file name for a download header, with special characters escaped. "
                "For example, header('a b.txt') returns a%20b.txt.",
                '"""Download headers."""\nfrom werkzeug.urls import url_quote\n\n\ndef header(name: str) -> str:\n    return url_quote(name)'),
         "python download.py 'a b.txt'",
         "from download import header\ndef test_a(): assert header('a b.txt') == 'a%20b.txt'", "werkzeug",
         expected="a%20b.txt", packages={**MANY, "werkzeug": ("2.3.8", "3.0.0")},
         output=crash("download", 2, "<module>", "from werkzeug.urls import url_quote",
                      "ImportError: cannot import name 'url_quote' from 'werkzeug.urls' "
                      "(/usr/local/lib/python3.11/site-packages/werkzeug/urls.py)")),
    real("real-jinja", "https://github.com/pallets/jinja/issues/1632",
         "new in 3.1.0: ImportError: cannot import name 'Markup' from 'jinja2'",
         module("pagehtml", "# Html\n\nsafe(text) escapes text so that it can be shown on a page. For example, safe('<b>') returns &lt;b&gt;.",
                '"""Html helpers."""\nfrom jinja2 import Markup, escape\n\n\ndef safe(text: str) -> str:\n    return str(Markup(escape(text)))'),
         "python pagehtml.py '<b>'",
         "from pagehtml import safe\ndef test_a(): assert safe('<b>') == '&lt;b&gt;'", "jinja2",
         expected="&lt;b&gt;", packages={**MANY, "jinja2": ("3.0.3", "3.1.0")},
         output=crash("pagehtml", 2, "<module>", "from jinja2 import Markup, escape",
                      "ImportError: cannot import name 'Markup' from 'jinja2' "
                      "(/home/user/env/lib/python3.7/site-packages/jinja2/__init__.py)")),
    real("real-urllib3", "https://github.com/urllib3/urllib3/issues/2092",
         "Using deprecated method_whitelist breaks upon actual retry",
         module("policy", "# Policy\n\nremaining(total) returns how many retries are left after the first failed request. "
                "For example, remaining(5) returns 4.",
                '"""Retry policy."""\nfrom urllib3.util.retry import Retry\n\n\nclass CustomRetry(Retry):\n'
                '    METHODS = frozenset({"HEAD", "GET", "TRACE"})\n\n    def __init__(self, *args, **kwargs):\n'
                '        kwargs["method_whitelist"] = self.METHODS\n        super().__init__(*args, **kwargs)\n\n\n'
                "def remaining(total: int) -> int:\n    return CustomRetry(total=total).increment(\"GET\", \"/\").total"),
         "python policy.py 5", "from policy import remaining\ndef test_a(): assert remaining(5) == 4", "urllib3",
         expected="4", python=("3.11", "3.11"), packages={**MANY, "urllib3": ("1.25.10", "1.26.2")},
         output=crash("policy", 10, "__init__", "super().__init__(*args, **kwargs)",
                      "ValueError: Using both 'allowed_methods' and 'method_whitelist' together is not allowed. "
                      "Instead only use 'allowed_methods'")),
    real("real-click", "https://github.com/pallets/click/issues/2926",
         "`Result.output` is missing stderr when a command exits with `sys.exit(1)` in click 8.2",
         module("tool", "# Tool\n\nrun_check() runs the check command and returns everything it printed, including error messages. "
                "It returns the text test.",
                '"""Runs the check command."""\nimport sys\n\nimport click\nfrom click.testing import CliRunner\n\n\n'
                '@click.command()\ndef check() -> None:\n    print("test", file=sys.stderr)\n    sys.exit(1)\n\n\n'
                "def run_check() -> str:\n    return CliRunner().invoke(check).output.strip()"),
         "python tool.py", "from tool import run_check\ndef test_a(): assert run_check() == 'test'", "click",
         expected="test", actual="''", output="''",
         packages={**FEW, "certifi": ("2024.2.2", "2024.8.30"), "click": ("8.1.7", "8.2.0")}),
    real("real-humanize", "https://github.com/python-humanize/humanize/issues/152",
         "naturaldate() gives the wrong answer for tz-aware datetimes",
         {**module("reminder", "# Reminder\n\nwhen(text) describes a date from the point of view of its own timezone. When it is "
                   "2023-10-15 23:00 UTC, it is already 16 October in Sydney, so when('2023-10-16T17:00:00+11:00') returns today.",
                   '"""Reminders."""\nfrom datetime import datetime\n\nimport humanize\n\n\ndef when(text: str) -> str:\n'
                   "    return humanize.naturaldate(datetime.fromisoformat(text))")},
         "python reminder.py 2023-10-16T17:00:00+11:00",
         "import time_machine\nfrom reminder import when\ndef test_a():\n    with time_machine.travel(1697410800, tick=False):\n"
         "        assert when('2023-10-16T17:00:00+11:00') == 'today'", "timezone",
         expected="today", actual="tomorrow", output="tomorrow", captured_at="2023-10-15T23:00:00+00:00",
         packages={**FEW, "humanize": ("4.8.0", "4.9.0")}, tz=("Australia/Sydney", "UTC")),
]
