"""Fast tests of the cache, proof gate, research and AI handling. Nothing here uses the network."""

import json
from pathlib import Path

import pytest

from backend import investigation
from backend.investigation import investigate
from backend.models import Case, Difference, IssueFacts, Report, Run, Setup, Verdict, WrittenTest
from backend.proof.gate import check_code, check_failure, check_sides, compared_values, crash_in
from backend.services.ai import AI, AIError, Ranking, describe
from backend.services.research import NO_EVIDENCE, Research
from backend.storage.cache import Cache
from backend.storage.project import find_quote, read_files

DEMO = Path(__file__).parent.parent / "demo"
FILES = read_files(DEMO / "invoice" / "app")
QUOTE = "All invoice dates use UTC, so every office gets the same year."
GOOD = (DEMO / "invoice" / "test_invoice.py").read_text(encoding="utf-8")
SETUP = Setup(python="3.12")
BODY = "from invoice import invoice_year\n{top}\ndef test_a({args}):\n    {line}\n    assert invoice_year() == 2026\n"


def body(line="pass", top="", args=""):
    return BODY.format(line=line, top=top, args=args)


def test_good_test_passes_the_gate():
    assert check_code(GOOD, QUOTE, FILES) == ""


@pytest.mark.parametrize("code, reason", [
    ((DEMO / "invoice" / "bad_test.py").read_text(encoding="utf-8"), "timestamp"),
    ("def test_a(:", "not valid"),
    ("from invoice import invoice_year\ndef test_a(): invoice_year()", "no assertion"),
    ("from invoice import invoice_year\ndef test_a():\n    invoice_year()\n    assert 1 == 2", "fixed values"),
    ("def test_a():\n    x = 2027\n    assert x == 2026", "never calls"),
    (body() + "def test_b(): assert 1", "exactly one"),
    (body("pytest.skip('x')", "import pytest"), "skips"),
    (body(top="import pytest\n@pytest.mark.skipif(True, reason='x')"), "skips"),
    (body(top="from pytest import skip"), "skip"),
    (body("os.environ['A'] = '1'", "import os"), "environment"),
    (body("time.tzset()", "import time"), "timezone"),
    (body(top="from time import tzset"), "timezone"),
    (body("x = 'TZ'"), "TZ"),
    (body("monkeypatch.setenv('A', '1')", args="monkeypatch"), "monkeypatch"),
    (body(top="import requests"), "network"),
    (body(top="import urllib.request"), "network"),
    (body(top="import subprocess"), "programs"),
    (body("os.system('x')", "import os"), "programs"),
    (body(top="from unittest import mock"), "mocks"),
    (body("eval('1')"), "hidden code"),
])
def test_gate_rejects(code, reason):
    assert reason in check_code(code, QUOTE, FILES)


def test_gate_rejects_an_invented_quote():
    assert "source_quote" in check_code(GOOD, "All dates use the local time.", FILES)


def test_quote_from_code_is_not_a_source_for_expected_behaviour():
    assert find_quote(QUOTE, FILES) == "documentation"
    assert find_quote("return datetime.now().year", FILES) == "code"
    assert find_quote("UTC", FILES) == ""


def test_ai_does_not_see_tests_or_the_answer():
    assert set(FILES) == {"README.md", "invoice.py"}
    assert "bug" not in "".join(FILES.values()).lower()


@pytest.mark.parametrize("line, good", [
    ("assert total([2, 3]) == 5", True), ("x = total([2, 3])\n    assert x == 5", True),
    ("want = 5\n    assert total([2, 3]) == want", True), ("assert total(1) == -5", True),
    ("assert 6 == total([2, 3])", False), ("x = 6\n    assert x == total([2, 3])", False),
    ("assert total([2, 3]) != 6", False), ("assert total(1) == total(2)", False),
])
def test_result_is_left_and_expected_is_right(line, good):
    assert (check_sides(f"def test_a():\n    {line}") == "") is good


def fail(message, kind="AssertionError"):
    return [Run(outcome="FAIL", error_type=kind, message=message)]


@pytest.mark.parametrize("message, report, matches", [
    ("assert 2027 == 2026\n +  where 2027 = f()", {"actual": "2027", "expected": "2026"}, True),
    ("assert 2026 == 2027", {"actual": "2027", "expected": "2026"}, False),
    ("assert 2025 == 2026", {"actual": "2027", "expected": "2026"}, False),
    ("assert 2027 == 2028", {"actual": "2027", "expected": "2026"}, False),
    ("assert 16777216.0 == 16777217", {"actual": "16777216", "expected": "16777217.0"}, True),
    ("assert np.float32(2.0) == 3", {"actual": "2", "expected": "3"}, True),
    ("assert 'a' == 'b'", {"actual": "a", "expected": "b"}, True),
    ("assert False", {"actual": "2027"}, False),
    ("assert 1 == 2", {}, False),
])
def test_wrong_value_must_match_the_report(message, report, matches):
    assert check_failure(fail(message), Report(setup=SETUP, **report))[0] is matches


def test_crash_must_match_the_report():
    output = "Traceback (most recent call last):\n  File \"a.py\", line 1\nTypeError: bad thing"
    report = Report(setup=SETUP, output=output)
    assert crash_in(output) == ("TypeError", "bad thing")
    assert check_failure(fail("TypeError: bad thing", "TypeError"), report)[0]
    assert not check_failure(fail("TypeError: other", "TypeError"), report)[0]
    assert not check_failure(fail("ValueError: bad thing", "ValueError"), report)[0]


def test_install_paths_do_not_have_to_match():
    error = "ImportError: cannot import name 'x' from 'lib' ({})"
    output = "Traceback (most recent call last):\n" + error.format("C:\\Users\\me\\lib\\__init__.py")
    report = Report(setup=SETUP, output=output)
    assert check_failure(fail(error.format("/usr/local/lib/python3.12/lib/__init__.py"), "ImportError"), report)[0]
    assert not check_failure(fail(error.format("/a").replace("'x'", "'y'"), "ImportError"), report)[0]


def test_compared_values_ignores_other_shapes():
    assert compared_values("assert 1 < 2") is None
    assert compared_values("assert 'a == b' < 'c'") is None


def test_compared_values_reads_text_and_lists():
    """pytest adds 'AssertionError: ' and a comparison when the values are text or lists."""
    text = "AssertionError: assert '2027-01-01' == '2026-12-31'\n  \n  - 2026-12-31\n  + 2027-01-01"
    assert compared_values(text) == ("2027-01-01", "2026-12-31")
    assert compared_values("AssertionError: assert 'a == b' == 'c'") == ("a == b", "c")
    assert compared_values("AssertionError: assert [1, 2] == [2, 1]\n  At index 0") == ("[1, 2]", "[2, 1]")
    assert compared_values("assert 2027 == 2026") == (2027, 2026)


def test_a_text_failure_matches_the_report():
    message = "AssertionError: assert '01:30' == '20:00'\n  \n  - 20:00\n  + 01:30"
    runs = [Run(outcome="FAIL", error_type="AssertionError", message=message)] * 3
    assert check_failure(runs, Report(setup=SETUP, expected="20:00", actual="01:30"))[0]
    assert not check_failure(runs, Report(setup=SETUP, expected="20:00", actual="02:30"))[0]


def test_cache_sends_once_and_never_saves_failures(tmp_path):
    cache = Cache(tmp_path)
    with pytest.raises(OSError):
        cache.get({"q": 1}, lambda: (_ for _ in ()).throw(OSError()))
    assert cache.get({"q": 1}, lambda: "a") == "a"
    assert cache.get({"q": 1}, lambda: "b") == "a"
    assert cache.get({"q": 2}, lambda: "b") == "b"
    assert cache.calls == 3


class Client:
    """Stands in for the OpenAI client."""

    def __init__(self, *replies):
        self.replies, self.sent = list(replies), []
        self.chat = self.completions = self

    def create(self, **request):
        self.sent.append(request)
        message = type("M", (), {"content": self.replies.pop(0)})
        return type("R", (), {"choices": [type("C", (), {"message": message})]})


def test_broken_json_is_retried_once(tmp_path):
    client = Client("not json", '{"symptom": "wrong year"}')
    facts = AI(Cache(tmp_path), client, "m").read_issue("x", Report(setup=SETUP))
    assert facts.symptom == "wrong year" and len(client.sent) == 2
    with pytest.raises(AIError):
        AI(Cache(tmp_path), Client("no", "no"), "m").read_issue("y", Report(setup=SETUP))


def test_the_ai_is_not_told_the_setup(tmp_path):
    client = Client('{"symptom": "s"}')
    AI(Cache(tmp_path), client, "m").read_issue(
        "x", Report(setup=Setup(python="3.12", tz="Asia/Kolkata")))
    assert "Kolkata" not in json.dumps(client.sent)


A, B, C = (Difference(kind="package", name=n, working="1", reporter="2") for n in ("aa", "bb", "cc"))
TZ = Difference(kind="timezone", name="timezone", working="UTC", reporter="Asia/Tokyo")


class RankAI:
    def __init__(self, *packages):
        self.packages = packages

    def rank(self, *_):
        return Ranking(packages=[dict(zip(("name", "reason", "link"), p)) for p in self.packages])


def results_for(query):
    name = query.split()[0]
    return [{"title": name, "url": f"https://x/{name}", "content": "changed"}]


def test_ranking_drops_invented_names_and_links(tmp_path):
    ai = RankAI(("cc", "real", "https://x/cc"), ("zz", "invented", None), ("bb", "fake", "https://x/cc"))
    suspects, notes = Research(Cache(tmp_path), results_for).rank([A, B, C, TZ], "s", {}, ai)
    assert [s.difference.name for s in suspects] == ["timezone", "cc", "bb", "aa"]
    assert [s.link for s in suspects] == [None, "https://x/cc", None, None]
    assert [s.reason for s in suspects[1:]] == ["real", NO_EVIDENCE, NO_EVIDENCE]
    assert notes == []


def test_search_failure_keeps_the_order_and_says_so(tmp_path):
    def broken(query):
        raise ConnectionError
    suspects, notes = Research(Cache(tmp_path), broken).rank([A, B], "s", {}, RankAI())
    assert [s.difference.name for s in suspects] == ["aa", "bb"]
    assert "ConnectionError" in notes[0] and "original order" in notes[1]


def test_hidden_pages_are_left_out(tmp_path):
    ai = RankAI(("aa", "from the thread", "https://x/aa"), ("bb", "real", "https://x/bb"))
    suspects, _ = Research(Cache(tmp_path), results_for, hidden="https://x/AA").rank([A, B], "s", {}, ai)
    assert [s.link for s in suspects] == [None, "https://x/bb"]


def test_direct_imports_come_first_and_searches_are_limited(tmp_path):
    many = [Difference(kind="package", name=f"p{i}", working="1", reporter="2") for i in range(12)]
    queries = []
    def search(query):
        queries.append(query)
        return []
    suspects, _ = Research(Cache(tmp_path), search).rank(many, "s", {"a.py": "import p7"}, RankAI())
    assert suspects[0].difference.name == "p7"
    assert len(queries) == 5 and any(q.startswith("p7 ") for q in queries)
    queries.clear()
    Research(Cache(tmp_path), search).rank(many, "cannot import 'x' from 'p11.urls'", {}, RankAI())
    assert len(queries) == 5 and any(q.startswith("p11 ") for q in queries)


class WriterAI:
    def __init__(self, *codes, quote=QUOTE):
        self.codes, self.quote, self.reasons = list(codes), quote, []

    def read_issue(self, issue, report):
        return IssueFacts(symptom="wrong year", missing=["the date"])

    def write_test(self, *_):
        return WrittenTest(code=self.codes.pop(0), expected_behaviour="x", source_quote=self.quote)

    def where_to_look(self, *_):
        raise AIError("not needed here")

    def rewrite_test(self, facts, report, files, rejected, reason):
        self.reasons.append(reason)
        return self.write_test()


def run_case(tmp_path, ai, rule, **changes):
    text = (DEMO / "invoice" / "case.json").read_text(encoding="utf-8")
    case = Case.model_validate_json(text).model_copy(update=changes)

    class Fake:
        def __init__(self, project, test):
            pass

        def repeat(self, setup, times=3):
            bad = fail("assert 2027 == 2026")[0]
            answer = rule(setup)
            return [answer if isinstance(answer, Run) else bad if answer else Run(outcome="PASS")] * times

    return investigate(case, DEMO / "invoice", tmp_path / "out", ai, None, Fake)


india = lambda s: s.tz == "Asia/Kolkata"


def test_rejected_test_is_rewritten_with_the_reason(tmp_path):
    ai = WriterAI("def test_a(): pass", GOOD)
    result = run_case(tmp_path, ai, india)
    assert result.verdict is Verdict.SWITCH_FOUND
    assert [a.accepted for a in result.attempts] == [False, True]
    assert ai.reasons == ["The test has no assertion."]


def test_three_attempts_then_stop(tmp_path):
    ai = WriterAI(*["def test_a(): pass"] * 5)
    result = run_case(tmp_path, ai, india)
    assert len(result.attempts) == 3 and result.verdict is Verdict.NEED_INFO


@pytest.mark.parametrize("rule, verdict", [
    (lambda s: False, Verdict.NOT_REPRODUCED),
    (lambda s: Run(outcome="ERROR", error_type="BuildError"), Verdict.COULD_NOT_TEST),
    (lambda s: True, Verdict.FAILS_EVERYWHERE),
])
def test_verdicts_with_an_ai_test(tmp_path, rule, verdict):
    result = run_case(tmp_path, WriterAI(*[GOOD] * 3), rule)
    assert result.verdict is verdict
    assert result.needs_human_check is (verdict is Verdict.FAILS_EVERYWHERE)


def test_unsourced_expectation_needs_the_maintainer(tmp_path):
    ai = lambda: WriterAI(GOOD, quote="return datetime.now().year")
    assert run_case(tmp_path, ai(), india).verdict is Verdict.NEED_INFO
    assert run_case(tmp_path, ai(), india, test_confirmed=True).verdict is Verdict.SWITCH_FOUND


def test_attempt_limit_matches_the_prd():
    assert investigation.MAX_ATTEMPTS == 3


def test_service_errors_do_not_show_account_details():
    class RateLimitError(Exception):
        pass

    text = ("Error code: 429 - Rate limit reached for model `m` in organization `org_abc123` on requests per day (RPD): "
            "Limit 100, Used 100. Please try again in 14m24s. Need more tokens?")
    assert describe(RateLimitError(text)) == "RateLimitError: the limit of requests per day is used up. Try again in 14m24s."
    assert "org_abc123" not in describe(ValueError(text))
