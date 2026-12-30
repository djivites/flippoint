"""Fast tests of the web backend. Containers and AI are replaced."""

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_capture_and_storage import FAIL, PASS, FakeRunner, demo_case, example

from backend import server as api
from backend.investigation import investigate, save
from backend.models import Verdict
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
    assert [d["id"] for d in demos] == ["invoice", "totals", "sessions"]
    assert demos[0]["expected"] == "2026" and demos[0]["reporter"]["tz"] == "Asia/Kolkata"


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
