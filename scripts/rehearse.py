"""Perform docs/DEMO.md in a real browser and time it.

python scripts/rehearse.py                 # rehearse once
python scripts/rehearse.py --times 3       # several times in a row
python scripts/rehearse.py --save          # also update docs/measurements.json, used by the README charts
python scripts/rehearse.py --record        # also save the frames of the page in results/frames

Needs Google Chrome and: pip install websockets
"""

import argparse
import asyncio
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parent.parent
PAGE, PORT = "http://127.0.0.1:8000", 8000
SCRIPT = ROOT / "docs" / "DEMO.md"
MEASUREMENTS = ROOT / "docs" / "measurements.json"
FRAMES = ROOT / "results" / "frames"
WORDS_PER_SECOND = 2.6  # about 155 words a minute


class Problem(Exception):
    pass


def check(condition: object, text: str) -> None:
    if not condition:
        raise Problem(text)
    print(f"    ok  {text}")


def find_chrome() -> str:
    places = [os.environ.get("CHROME", ""), r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    found = next((p for p in places if p and Path(p).is_file()), None) or shutil.which("google-chrome") \
        or shutil.which("chromium")
    if not found:
        raise Problem("Google Chrome was not found. Set CHROME to its path.")
    return found


class Browser:
    """One tab, driven over the Chrome DevTools protocol."""

    def __init__(self, socket_) -> None:
        self.socket, self.number, self.replies, self.frames = socket_, 0, {}, []
        self.errors: list[str] = []
        self.reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        async for text in self.socket:
            data = json.loads(text)
            if "id" in data:
                waiting = self.replies.pop(data["id"], None)
                if waiting:
                    waiting.set_result(data.get("result", {}))
            elif data["method"] == "Page.screencastFrame":
                params = data["params"]
                self.frames.append((params["metadata"]["timestamp"], params["data"]))
                await self.send("Page.screencastFrameAck", sessionId=params["sessionId"])
            elif data["method"] == "Runtime.exceptionThrown":
                self.errors.append(data["params"]["exceptionDetails"].get("text", "script error"))

    async def send(self, method: str, **params) -> int:
        self.number += 1
        await self.socket.send(json.dumps({"id": self.number, "method": method, "params": params}))
        return self.number

    async def call(self, method: str, **params) -> dict:
        reply = asyncio.get_running_loop().create_future()
        self.replies[self.number + 1] = reply
        await self.send(method, **params)
        return await asyncio.wait_for(reply, 30)

    async def js(self, code: str):
        result = await self.call("Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True)
        return result.get("result", {}).get("value")

    async def wait(self, text: str, seconds: float = 20) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if await self.js(f"document.body.innerText.includes({json.dumps(text)})"):
                return
            await asyncio.sleep(0.1)
        shown = str(await self.js("document.querySelector('main')?.innerText"))[:400]
        raise Problem(f"The page never showed {text!r}. It shows: {shown}")

    async def click(self, text: str) -> None:
        clicked = await self.js(
            "(() => { const e = [...document.querySelectorAll('button, label.choice, summary, a')]"
            f".find(e => e.innerText.trim().startsWith({json.dumps(text)}) && !e.disabled);"
            " e?.click(); return !!e })()")
        if not clicked:
            raise Problem(f"There is nothing to press named {text!r}")

    async def point(self, x: float, y: float, press: bool = False) -> None:
        await self.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
        if press:
            for kind in ("mousePressed", "mouseReleased"):
                await self.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)

    async def scroll_to(self, selector: str) -> None:
        await self.js(f"document.querySelector({json.dumps(selector)}).scrollIntoView({{behavior:'smooth',block:'center'}})")
        await asyncio.sleep(1)


def sections() -> list[tuple[str, int, int]]:
    """Each part's title, its length in seconds and its number of spoken words."""
    text = SCRIPT.read_text(encoding="utf-8")
    found = []
    for title, body in re.findall(r"^## (\d:\d\d to \d:\d\d.*?)\n(.*?)(?=^## |\Z)", text, re.M | re.S):
        a, b, c, d = map(int, re.findall(r"\d+", title)[:4])
        spoken = " ".join(re.findall(r"\*\*Say:\*\* (.+)", body))
        spoken = re.sub(r"\*\[.*?\]\*", "", spoken)
        found.append((title, (c * 60 + d) - (a * 60 + b), len(spoken.split())))
    return found


def check_script() -> None:
    print("The script")
    parts = sections()
    check(len(parts) == 7 and sum(p[1] for p in parts) == 180, "seven parts, three minutes")
    for title, seconds, words in parts:
        check(words / WORDS_PER_SECOND <= seconds,
              f"{title}: {words} words, about {words / WORDS_PER_SECOND:.0f} of {seconds} s")


def run(*command: str, **environment: str) -> tuple[str, float]:
    start = time.monotonic()
    done = subprocess.run([sys.executable, *command], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=300,
                          env={**os.environ, "PYTHONIOENCODING": "utf-8", **environment})
    return done.stdout + done.stderr, time.monotonic() - start


async def investigate(tab: Browser, seconds: float) -> tuple[float, list[str]]:
    """Press Investigate and return how long it took and the messages the page showed."""
    messages: list[str] = []
    start = time.monotonic()
    await tab.click("Investigate")
    while True:
        lines = await tab.js("[...document.querySelectorAll('[role=log] li')].map(e => e.innerText)") or []
        messages = lines if len(lines) >= len(messages) else messages
        if await tab.js("!!document.getElementById('part-4')"):
            return time.monotonic() - start, messages
        if await tab.js("document.querySelector('main')?.innerText.includes('Stopped, no verdict')"):
            raise Problem(await tab.js("document.querySelector('main').innerText"))
        if time.monotonic() - start > seconds:
            raise Problem(f"The investigation took more than {seconds} seconds")
        await asyncio.sleep(0.15)


async def perform(tab: Browser) -> dict:
    times = {}
    print("0:00 a vague bug, already running")
    await tab.call("Page.navigate", url=PAGE)
    await tab.wait("Dates are wrong, please fix")
    await asyncio.sleep(2)
    levers = "[...document.querySelectorAll('.levers button')].map(e => [e.innerText.trim(), e.ariaPressed])"
    check(len(await tab.js(levers)) == 3, "three levers")
    area = await tab.js("(() => { const r = document.querySelector('.console').getBoundingClientRect();"
                        " return [r.x, r.y, r.width, r.height] })()")
    began = time.monotonic()
    if await tab.js("!!document.querySelector('.console canvas')"):
        x, y, width, height = area
        await tab.point(x + width * 0.31, y + height * 0.66, press=True)
        await asyncio.sleep(1)
    else:
        await tab.click("Python 3.12")
    check((await tab.js(levers))[0][1] == "true", "the Python lever can be pulled")
    times["invoice"], messages = await investigate(tab, 200)
    check(any("accepted" in m for m in messages), "the page showed the test being accepted")
    check(await tab.js("document.querySelector('.stage h2').innerText") == "Switch found",
          f"switch found in {times['invoice']:.0f} s")
    check("You guessed Python" in await tab.js("document.querySelector('.stage').innerText"),
          "the page answers the guess")

    print("0:25 the switch")
    seen: list[str] = []
    while len(seen) < 4 and time.monotonic() - began < 100:
        now = await tab.js("document.querySelector('.caption').innerText")
        if now not in seen:
            seen.append(now)
        await asyncio.sleep(0.1)
    times["shown"] = time.monotonic() - began
    check([re.search("PASS|FAIL", text)[0] for text in seen] == ["PASS", "FAIL", "FAIL", "PASS"],
          f"pass, fail, fail, pass, all shown {times['shown']:.0f} s after the start")
    await asyncio.sleep(1.5)

    print("0:45 the judge flips it")
    await tab.scroll_to(".cities")
    for city, outcome in (("Dubai", "FAIL"), ("London", "PASS")):
        start = time.monotonic()
        await tab.click(city)
        result = ""
        while not result.startswith(f"{city}, ") and time.monotonic() - start < 30:
            await asyncio.sleep(0.1)
            result = await tab.js("document.querySelector('.city-result').innerText")
        times[city.lower()] = time.monotonic() - start
        check(f": {outcome}, 3 live runs" in result, f"{city}: {outcome} in {times[city.lower()]:.1f} s")
        await asyncio.sleep(2)

    print("1:10 can we trust the test?")
    output, times["gate"] = await asyncio.to_thread(
        run, "flippoint.py", "demo/invoice/case.json", "--check-test", "demo/invoice/bad_test.py")
    check("NOT ACCEPTED" in output and "hides the bug" in output, f"rejected in {times['gate']:.1f} s")

    print("1:35 the proof card")
    await tab.click("Go to the proof card")
    await asyncio.sleep(1)
    await tab.scroll_to(".flip-point")
    check("UTC+4:00, passes at UTC+3:30" in await tab.js("document.querySelector('.flip-point').innerText"),
          "the flip point is UTC+4:00, and UTC+3:30 passes")
    await tab.js("document.querySelector('[aria-label$=\"workaround\"]').click()")
    await tab.wait("Copied", 3)
    check(await tab.js("navigator.clipboard.readText()") == "TZ=UTC", "the workaround was copied")
    await tab.click("Approve test")
    await tab.wait("Download the test", 30)
    text = await tab.js("fetch(document.querySelector('a.button').href).then(r => r.text())")
    check(text.startswith("# Regression test for: Dates are wrong") and "def test_" in text,
          "after approval the test can be downloaded")

    print("1:55 a real GitHub issue")
    await tab.js("scrollTo({top: 0, behavior: 'smooth'})")
    await tab.click("Real issue")
    await tab.wait("pallets/werkzeug issue 2789")
    await asyncio.sleep(1.5)
    times["real"], messages = await investigate(tab, 200)
    tested = [m for m in messages if m.startswith("Testing ")]
    check(len(tested) <= 1 and "werkzeug: 2.3.8" in await tab.js("document.querySelector('.stage .cause').innerText"),
          f"Werkzeug was tested first and found in {times['real']:.0f} s")
    card = await tab.js("document.querySelector('.card').innerText")
    check("Without the search, it would have been number 7 of 7" in card, "the page shows what the search changed")
    check(await tab.js("[...document.querySelectorAll('.card a')].some(e => e.innerText.startsWith('werkzeug'))"),
          "Werkzeug has a source link")
    await tab.scroll_to(".order")
    await asyncio.sleep(1)

    print("2:30 the maintainer's list")
    await tab.js("scrollTo({top: 0})")
    await tab.click("All issues")
    await tab.wait("What to do with each issue")
    await tab.wait("issues investigated.")
    check(await tab.js("document.querySelectorAll('.issues tbody tr').length") > 2, "the list shows the issues")
    await asyncio.sleep(2)

    print("The package demo, not in the script but on the page")
    await tab.click("FlipPoint")
    await tab.click("Package")
    await tab.wait("Large totals lose 1")
    await asyncio.sleep(1)
    times["totals"], messages = await investigate(tab, 200)
    check("numpy: 1.26.4" in await tab.js("document.querySelector('.stage .cause').innerText"),
          f"NumPy found in {times['totals']:.0f} s")

    print("The link box, not in the script but on the page")
    await tab.js("scrollTo({top: 0})")
    await tab.click("FlipPoint")
    await tab.wait("Every environment bug has a switch")
    await asyncio.sleep(1)
    start = time.monotonic()
    await tab.js("document.getElementById('issue-link').focus()")
    await tab.call("Input.insertText", text="https://github.com/pallets/werkzeug/issues/2789")
    await asyncio.sleep(1)
    await tab.click("Read the issue")
    await tab.wait("Is this the bug?", 120)
    check("cannot import name 'url_quote'" in await tab.js("document.querySelector('.printed .bad').innerText"),
          f"the link alone repeats the bug in {time.monotonic() - start:.0f} s")
    await asyncio.sleep(2)
    await tab.click("Yes, find the cause")
    await tab.wait("Switch found", 120)
    await tab.wait("Replay the proof", 20)
    check("werkzeug: 2.2.3" in await tab.js("document.querySelector('.stage .cause').innerText"),
          "Werkzeug is found from the link")
    await asyncio.sleep(9)  # The proof plays by itself.

    print("If something goes wrong")
    await tab.js("scrollTo({top: 0})")
    await tab.js("[...document.querySelectorAll('.past button')].find(e => e.innerText.includes('Dates')).click()")
    await tab.wait("Replay the proof")
    check(True, "a past investigation opens")
    check(not tab.errors, f"no script errors {tab.errors or ''}")
    return times


async def rehearse(times: int, record: bool) -> list[dict]:
    if socket.socket().connect_ex(("127.0.0.1", PORT)) == 0:
        raise Problem("Stop python api.py first. The rehearsal starts its own.")
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    server = subprocess.Popen([sys.executable, "api.py"], cwd=ROOT, **quiet)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        chrome = subprocess.Popen([find_chrome(), "--headless=new", "--remote-debugging-port=9444",
                                   "--window-size=1440,900", f"--user-data-dir={profile}", "about:blank"], **quiet)
        try:
            tab_info = None
            for _ in range(100):
                try:
                    urllib.request.urlopen(f"{PAGE}/api/demos", timeout=2)
                    ask = urllib.request.Request("http://127.0.0.1:9444/json/new?about:blank", method="PUT")
                    tab_info = json.load(urllib.request.urlopen(ask, timeout=2))
                    break
                except OSError:
                    await asyncio.sleep(0.3)
            if tab_info is None:
                raise Problem("The page or Chrome did not start")
            async with websockets.connect(tab_info["webSocketDebuggerUrl"], max_size=None) as connection:
                tab = Browser(connection)
                for part in ("Runtime.enable", "Page.enable", "Page.bringToFront"):
                    await tab.call(part)
                await tab.call("Emulation.setDeviceMetricsOverride", width=1440, height=900,
                               deviceScaleFactor=1, mobile=False)
                await tab.call("Browser.grantPermissions", origin=PAGE,
                               permissions=["clipboardReadWrite", "clipboardSanitizedWrite"])
                if record:
                    await tab.call("Page.startScreencast", format="jpeg", quality=90, everyNthFrame=2)
                results = []
                for number in range(times):
                    if times > 1:
                        print(f"\nRehearsal {number + 1} of {times}")
                    results.append(await perform(tab))
                if record:
                    await tab.call("Page.stopScreencast")
                    shutil.rmtree(FRAMES, ignore_errors=True)
                    FRAMES.mkdir(parents=True)
                    for stamp, data in tab.frames:
                        (FRAMES / f"{stamp:.3f}.jpg").write_bytes(base64.b64decode(data))
                    print(f"{len(tab.frames)} frames are in {FRAMES}")
                return results
        finally:
            for process in (chrome, server):
                process.terminate()
                process.wait(10)


def without_ai_or_internet() -> dict:
    """The two fallbacks that need no services."""
    print("Without the AI service or the internet")
    blocked = {"HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9"}
    output, hand = run("flippoint.py", "demo/invoice/case_hand_test.json", AI_API_KEY="", TAVILY_API_KEY="", **blocked)
    check("Switch found" in output, f"the hand-written test finds the switch in {hand:.0f} s")
    output, seconds = run("flippoint.py", "demo/invoice/case.json", **blocked)
    check("Switch found" in output, f"saved replies are enough in {seconds:.0f} s")
    return {"hand": hand, "offline": seconds}


def save(results: list[dict], fallback: dict) -> None:
    """Keep what the README charts show. Everything here comes from runs on this computer."""
    sys.path.insert(0, str(ROOT))
    from backend.server import record_view
    from backend.storage.store import Store

    print("The two-cause demo, for the charts")
    for result in results:
        output, result["sessions"] = run("flippoint.py", "demo/sessions/case.json")
        check("Switch found" in output, f"both causes found in {result['sessions']:.0f} s")
    views = [record_view(record) for record in Store().recent()]
    zone = next(v for v in views if v["found"] and v["flip_point"] and v["case"]["issue"].startswith("Dates are wrong"))
    two = next(v for v in views if v["found"] and v["flips"]["pair"] and v["case"]["issue"].startswith("Session"))
    pair = two["flips"]["pair"]
    names = [text.split(":")[0] for text in (pair["first"], pair["second"])]
    saved = json.loads(MEASUREMENTS.read_text(encoding="utf-8")) if MEASUREMENTS.is_file() else {}
    saved["rehearsal_seconds"] = [{k: round(v, 1) for k, v in {**r, **fallback}.items()} for r in results]
    saved["invoice_offsets"] = [{k: o[k] for k in ("minutes", "label", "outcome")} for o in zone["flip_point"]["offsets"]]
    saved["sessions_pair"] = [{names[0]: row["first_on"], names[1]: row["second_on"], "outcome": row["outcome"]}
                              for row in pair["table"]]
    MEASUREMENTS.write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--times", type=int, default=1)
    parser.add_argument("--save", action="store_true")
    parser.add_argument("--record", action="store_true")
    options = parser.parse_args()
    try:
        check_script()
        fallback = without_ai_or_internet()
        results = asyncio.run(rehearse(options.times, options.record))
        slow = [f"{name} took {result[name]:.0f} s" for result in results for name, most in
                (("invoice", 34), ("shown", 45), ("dubai", 5), ("london", 5), ("gate", 8), ("real", 30)) if result[name] > most]
        if slow:
            raise Problem(f"Everything worked, but too slowly for the script: {', '.join(slow)}. "
                          "New containers are slow the first time, so rehearse again.")
    except Problem as problem:
        raise SystemExit(f"\nNOT READY. {problem}") from None
    if options.save:
        save(results, fallback)
    print("\nReady to present")


if __name__ == "__main__":
    main()
