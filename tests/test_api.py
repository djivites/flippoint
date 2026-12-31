"""Fast tests of the web backend. Containers and AI are replaced."""

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_capture_and_storage import FAIL, PASS, FakeRunner, demo_case, example

from backend import server as api
from backend.investigation import investigate, save
from backend.models import Difference, Flip, FlipResult, Suspect, Verdict
from backend.proof.cities import offset_at
from backend.storage.store import Store

ROOT = Path(__file__).parent.parent
FOLDER = ROOT / "demo" / "invoice"
GOOD = (FOLDER / "test_invoice.py").read_text(encoding="utf-8")


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "a.db")


@pytest.fixture
def client(tmp_path, store, monkeypatch):
    monkeypatch.setattr(api, "RESULTS", tmp_path)
    monkeypatch.setattr(api, "optional_ai", lambda: None)
    monkeypatch.setattr(api, "Runner", FakeRunner)
    for function in (api.approve, api.retest, api.investigate):
        monkeypatch.setattr(api, function.__name__, with_fake_runner(function))
    return TestClient(api.create_app(store), headers={"X-FlipPoint": "1"})


def with_fake_runner(function):
    return lambda *args, **options: function(*args, make_runner=FakeRunner, **options)


def finish(client, reply):
    assert reply.status_code == 202, reply.text
    for _ in range(200):
        job = client.get(f"/api/jobs/{reply.json()['id']}").json()
        if job["state"] in ("done", "failed"):
            return job
        time.sleep(0.02)
    raise AssertionError("the job did not finish")


def add(store, tmp_path, result, **changes):
    return save(demo_case(**changes), FOLDER, tmp_path / "out", result, store)


def test_other_websites_are_refused(client):
    assert client.post("/api/issue", json={"link": "x"}, headers={"X-FlipPoint": ""}).status_code == 400
    plain = TestClient(client.app)
    assert plain.post("/api/investigations", json={"demo": "invoice"}).status_code == 403
    assert plain.get("/api/demos", headers={"Host": "evil.example"}).status_code == 400


def test_demos_hide_nothing_the_form_needs(client):
    demos = client.get("/api/demos").json()
    assert [d["id"] for d in demos] == ["invoice", "flask_site", "totals", "sessions"]
    assert demos[0]["expected"] == "2026" and demos[0]["reporter"]["tz"] == "Asia/Kolkata"
    assert demos[1]["link"] == "https://github.com/pallets/werkzeug/issues/2789" and "written for this demo" in demos[1]["note"]
    assert demos[1]["crash"] == "ImportError: cannot import name 'url_quote' from 'werkzeug.urls'"


def test_a_case_link_must_be_a_github_issue():
    for link in ("javascript:alert(1)", "https://evil.example/a/b/issues/1", "https://github.com/a/b/issues/1\nx"):
        with pytest.raises(ValueError):
            demo_case().model_validate({**demo_case().model_dump(), "link": link})


@pytest.mark.parametrize("verdict", list(Verdict))
def test_every_verdict_can_be_shown(client, store, tmp_path, verdict):
    view = client.get(f"/api/investigations/{add(store, tmp_path, example(verdict))}").json()
    assert view["verdict"] == verdict.value and view["meaning"]
    assert view["flips"]["cause"] == "timezone: UTC -> Asia/Kolkata"
    assert "flippoint.py" in view["rerun"] and "invoice_year" in view["test"]


def test_pair_view(client, store, tmp_path):
    class Both(FakeRunner):
        def repeat(self, setup, times=3):
            return [FAIL if setup.tz != "UTC" and setup.python == "3.13" else PASS] * times

    result = investigate(demo_case(), FOLDER, tmp_path / "x", make_runner=Both)
    view = client.get(f"/api/investigations/{add(store, tmp_path, result)}").json()
    assert view["found"] and view["flips"]["pair"]["kind"] == "together"
    assert [row["outcome"] for row in view["flips"]["pair"]["table"]] == ["PASS", "PASS", "PASS", "FAIL"]
    assert json.dumps(view)


def test_missing_records(client):
    assert client.get("/api/investigations/99").status_code == 404
    assert client.get("/api/jobs/nothing").status_code == 404
    assert client.post("/api/investigations/99/approve").status_code == 404


def test_approve(client, store, tmp_path):
    first = investigate(demo_case(test_confirmed=False), FOLDER, tmp_path / "out", make_runner=FakeRunner)
    number = add(store, tmp_path, first, test_confirmed=False)
    assert client.get(f"/api/investigations/{number}").json()["can_approve"]
    job = finish(client, client.post(f"/api/investigations/{number}/approve"))
    assert job["state"] == "done" and job["messages"]
    view = client.get(f"/api/investigations/{number}").json()
    assert view["approved"] and view["found"] and not view["can_approve"]


def test_edited_test_is_checked_and_saved_as_a_new_result(client, store, tmp_path):
    number = add(store, tmp_path, example())
    job = finish(client, client.post(f"/api/investigations/{number}/test", json={"code": GOOD + "\n# edited\n"}))
    assert job["state"] == "done" and job["record"] != number
    view = client.get(f"/api/investigations/{job['record']}").json()
    assert view["approved"] and view["found"] and "# edited" in view["test"]
    assert "maintainer" in view["attempts"][-1]["reason"]
    assert "# edited" not in client.get(f"/api/investigations/{number}").json()["test"]


@pytest.mark.parametrize("code, reason", [
    ("def test_a(): pass", "no assertion"),
    (GOOD.replace("MOMENT.timestamp()", "MOMENT"), "timestamp"),
])
def test_bad_edit_is_rejected_with_the_reason(client, store, tmp_path, code, reason):
    number = add(store, tmp_path, example())
    job = finish(client, client.post(f"/api/investigations/{number}/test", json={"code": code}))
    assert job["state"] == "failed" and reason in job["error"]
    assert len(client.get("/api/investigations").json()) == 1


def own(**changes):
    report = json.loads((FOLDER / "case.json").read_text(encoding="utf-8"))["report"]
    return {"own": {"issue": "Wrong year", "report": report, "project": str(FOLDER / "app"),
                    "python": "3.12", "tz": "UTC", "packages": "packaging==24.2", **changes}}


@pytest.mark.parametrize("changes, message", [
    ({"issue": " "}, "issue text"), ({"report": {"a": 1}}, "not a FlipPoint report"),
    ({"project": "Z:/nowhere"}, "does not exist"), ({"project": ""}, "does not exist"),
    ({"packages": "numpy>=1"}, "name==version"), ({"python": "2.7"}, "3.12"), ({"tz": "$(x)"}, "bad timezone"),
])
def test_form_problems_are_explained(client, changes, message):
    reply = client.post("/api/investigations", json=own(**changes))
    assert reply.status_code == 400 and message in reply.json()["detail"]


def test_ai_failure_is_reported(client, monkeypatch):
    def broken(cache):
        raise api.AIError("Fill in AI_API_KEY")
    monkeypatch.setattr(api, "AI", broken)
    job = finish(client, client.post("/api/investigations", json=own()))
    assert job["state"] == "failed" and "AI_API_KEY" in job["error"]


def test_unexpected_errors_do_not_leak_details(client, monkeypatch):
    def broken(cache):
        raise RuntimeError("secret path")
    monkeypatch.setattr(api, "AI", broken)
    job = finish(client, client.post("/api/investigations", json=own()))
    assert job["state"] == "failed" and "secret" not in job["error"]


def test_capture_script_download(client):
    reply = client.get("/api/capture-script")
    assert reply.content == (ROOT / "capture" / "flippoint_capture.py").read_bytes()


def test_issue_errors(client):
    reply = client.post("/api/issue", json={"link": "https://example.com"})
    assert reply.status_code == 400 and "github.com" in reply.json()["detail"]


def test_page_can_draw_the_switches(client):
    switches = {d["id"]: d["switches"] for d in client.get("/api/demos").json()}
    assert [s["name"] for s in switches["invoice"]] == ["Python", "packaging", "timezone"]
    assert switches["totals"][5]["text"] == "numpy: 1.26.4 -> 2.0.0"
    assert switches["totals"][5]["working"] == "1.26.4" and len(switches["totals"]) == 12


def test_running_job_says_what_it_tests(client, store, tmp_path):
    """web/lib/board.ts reads these messages to move the switches, so their wording is fixed."""
    number = add(store, tmp_path, example(Verdict.NEED_INFO))
    job = finish(client, client.post(f"/api/investigations/{number}/approve"))
    assert [s["name"] for s in job["case"]["switches"]] == ["Python", "packaging", "timezone"]
    assert "Working setup: PASS. Reporter's setup: FAIL" in job["messages"]
    zone = "timezone: UTC -> Asia/Kolkata"
    assert job["messages"].index(f"Testing {zone}") + 1 == job["messages"].index(f"{zone}: switch")


def test_group_messages(tmp_path):
    class Both(FakeRunner):
        def repeat(self, setup, times=3):
            return [FAIL if setup.tz != "UTC" and setup.python == "3.13" else PASS] * times

    said = []
    investigate(demo_case(), FOLDER, tmp_path / "x", make_runner=Both, tell=said.append)
    assert "No single switch. Testing groups of differences" in said
    assert any(text.startswith("Added ") and text.endswith((": FAIL", ": not FAIL")) for text in said)
    assert "Pair proven: Python and timezone" in said


def test_a_city_runs_the_accepted_test_with_only_the_timezone_changed(client, store, tmp_path, monkeypatch):
    seen = []

    class Watched(FakeRunner):
        def repeat(self, setup, times=3):
            seen.append((setup, times))
            return super().repeat(setup, times)

    monkeypatch.setattr(api, "Runner", Watched)
    number = add(store, tmp_path, example())
    view = client.get(f"/api/investigations/{number}").json()
    assert {"London", "Dubai", "Delhi"} <= {c["name"] for c in view["cities"]}

    delhi = client.post(f"/api/investigations/{number}/city", json={"city": "Delhi"}).json()
    assert (delhi["outcome"], delhi["runs"], delhi["offset"]) == ("FAIL", 3, "UTC+5:30")
    london = client.post(f"/api/investigations/{number}/city", json={"city": "London"}).json()
    assert (london["outcome"], london["tz"], london["offset"]) == ("PASS", "Europe/London", "UTC+0:00")
    reporter = demo_case().report.setup
    assert seen == [(reporter, 3), (reporter.model_copy(update={"tz": "Europe/London"}), 3)]
    assert store.get(number).result == example()  # A live run never changes the saved proof.


def test_a_city_must_be_on_the_list_and_the_timezone_must_be_the_switch(client, store, tmp_path):
    number = add(store, tmp_path, example())
    for city in ("Atlantis", "Asia/Dubai", "$(id)"):
        assert client.post(f"/api/investigations/{number}/city", json={"city": city}).status_code == 400
    result = example()
    result.flips.flips[0].status = "no effect"
    other = add(store, tmp_path, result)
    assert client.get(f"/api/investigations/{other}").json()["cities"] == []
    assert client.post(f"/api/investigations/{other}/city", json={"city": "London"}).status_code == 400


def test_every_city_has_a_real_timezone():
    for city in api.city_list():
        assert offset_at(city["tz"], "2026-12-31T20:00:00+00:00").startswith("UTC")


def test_the_test_can_be_downloaded_only_after_approval(client, store, tmp_path):
    issue = "Dates are wrong\nimport os; os.system('x')\r\x0cimport sys\u2028import re"
    number = add(store, tmp_path, example(), issue=issue)
    path = f"/api/investigations/{number}/test-file"
    assert client.get(path).status_code == 400
    assert finish(client, client.post(f"/api/investigations/{number}/approve", json={}))["state"] == "done"
    reply = client.get(path)
    assert 'filename="test_issue.py"' in reply.headers["content-disposition"]
    head, _, code = reply.text.partition("\n\n")
    assert all(line.startswith("#") for line in head.splitlines())  # The issue cannot add code.
    assert "timezone: UTC -> Asia/Kolkata" in head and "TZ=UTC" in head and "time-machine" in head
    assert code.strip() == GOOD.strip()
    compile(reply.text, "test_issue.py", "exec")


def test_the_page_says_where_the_search_put_the_switch(client, store, tmp_path):
    def package(name):
        return Difference(kind="package", name=name, working="1", reporter="2")

    flips = FlipResult(working_runs=[PASS] * 3, reporter_runs=[FAIL] * 3, flips=[
        Flip(difference=package("b"), status="switch", added=[FAIL] * 3, removed=[PASS] * 3)])
    result = example().model_copy(update={
        "flips": flips, "plain_order": ["a", "b"],
        "suspects": [Suspect(difference=package("b"), link="https://example.org/b"), Suspect(difference=package("a"))]})
    view = client.get(f"/api/investigations/{add(store, tmp_path, result)}").json()
    assert view["search_order"] == {"name": "b", "place": 1, "without_search": 2, "of": 2}
    assert client.get(f"/api/investigations/{add(store, tmp_path, example())}").json()["search_order"] is None


@pytest.mark.parametrize("verdict", list(Verdict))
def test_every_verdict_has_a_next_step(client, store, tmp_path, verdict):
    add(store, tmp_path, example(verdict))
    row = client.get("/api/list").json()[0]
    assert row["verdict"] == verdict.value and row["next"] and row["correct"] is None
    assert bool(row["cause"]) is (verdict is Verdict.SWITCH_FOUND)


def test_the_list_shows_each_issue_once_and_keeps_wrong_evaluation_cases(client, store, tmp_path):
    def put(name, issue, verdict, right=None):
        folder = tmp_path / name
        folder.mkdir()
        if right is not None:
            (folder / "score.json").write_text(json.dumps({"right": right}), encoding="utf-8")
        return save(demo_case(), FOLDER, folder, example(verdict).model_copy(update={"issue": issue}), store)

    put("a", "Same issue", Verdict.FLAKY)
    wrong = put("b", "Known case", Verdict.NEED_INFO, right=False)
    newest = put("c", "Same issue", Verdict.SWITCH_FOUND)
    rows = client.get("/api/list").json()
    assert [(r["id"], r["correct"]) for r in rows] == [(newest, None), (wrong, False)]
    # Evaluation cases would push the presenter's own investigations out of the short list.
    assert wrong not in [r["id"] for r in client.get("/api/investigations").json()]


def test_a_github_link_becomes_an_investigation_only_after_a_person_agrees(client, tmp_path, monkeypatch):
    case = demo_case(link="https://github.com/a/b/issues/1", project=str(FOLDER / "app"), test=str(FOLDER / "test_invoice.py"),
                     test_confirmed=False)
    draft = api.Draft(case=case, folder=str(tmp_path), title="t", name="a/b issue 1", code="x", facts=[], reporter_date="1 May 2024",
                      working_date="1 May 2023", reporter_printed="2025", working_printed="2026", seen_in_issue=True)
    monkeypatch.setattr(api, "AI", lambda cache: None)
    monkeypatch.setattr(api, "Research", lambda cache: None)
    monkeypatch.setattr(api, "draft_from_link", lambda link, folder, ai, tell: draft)
    job = finish(client, client.post("/api/read-issue", json={"link": "https://github.com/a/b/issues/1"}))
    assert job["state"] == "done" and job["record"] is None and job["draft"]["working_printed"] == "2026"
    assert "folder" not in job["draft"] and client.get("/api/investigations").json() == []
    done = finish(client, client.post("/api/investigations", json={"read": job["id"]}))
    assert client.get(f"/api/investigations/{done['record']}").json()["verdict"] == "Switch found"
    assert client.post("/api/investigations", json={"read": "gone"}).status_code == 404


def test_a_link_problem_is_shown(client, monkeypatch):
    def broken(*args):
        raise api.LinkError("This issue has no Python code")
    monkeypatch.setattr(api, "AI", lambda cache: None)
    monkeypatch.setattr(api, "draft_from_link", broken)
    job = finish(client, client.post("/api/read-issue", json={"link": "https://github.com/a/b/issues/1"}))
    assert (job["state"], job["error"]) == ("failed", "This issue has no Python code")
    assert client.post("/api/read-issue", json={"link": "https://evil.example/a/b/issues/1"}).status_code == 400
