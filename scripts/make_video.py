"""Record the demo video: the real page, performed live, with a spoken explanation and captions.

python scripts/make_video.py            # voice, recording and results/video/flippoint-demo.mp4
python scripts/make_video.py --voice    # only make the voice, to check the words
python scripts/make_video.py --join     # only put the last recording and voice together again

Needs Google Chrome, ffmpeg, and: pip install kokoro-onnx soundfile websockets
Put kokoro-v1.0.onnx and voices-v1.0.bin from the kokoro-onnx releases in results/video/models.
The voice is made on this computer. Nothing is sent anywhere.
"""

import argparse
import asyncio
import base64
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

import numpy as np
import soundfile
import websockets
from rehearse import PAGE, Browser, Problem, find_chrome

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "video"
FRAMES, WORDS = OUT / "frames", OUT / "words"
PYTHON = next(p for p in (ROOT / ".venv/Scripts/python.exe", ROOT / ".venv/bin/python") if p.is_file())
VOICE, SPEED, RATE = "af_heart", 1.06, 24000
WIDTH, HEIGHT, SCALE, BAR = 1600, 824, 1.2, 92  # The bar under the page holds the captions.

# What the voice should say when the written word misleads it.
SOUNDS = {"FlipPoint": "Flip Point", "Werkzeug": "Verk-tsoyg", "2789": "twenty-seven eighty-nine",
          "UTC+4": "U T C plus four", "UTC+3:30": "U T C plus three thirty", "35": "thirty-five", "32": "thirty-two",
          "26": "twenty-six"}

LINES = {
    "title": "FlipPoint finds the setting that turns a bug on, and proves it.",
    "issue": "Dates are wrong, please fix. That is the whole bug report.",
    "differ": "The app works for the maintainer, but not for the reporter. "
              "Their computers differ in three ways: Python, a package, and the timezone.",
    "guess": "Most people would guess Python. So let's pull that lever, and investigate.",
    "live": "The tests are running live. AI read the report, and wrote one test. "
            "It must fail the same way as the report, three times.",
    "locked": "Every lever that moves is a real run, in a locked container with no network and no keys.",
    "offsets": "The timezone looks guilty. So FlipPoint also searches for the exact offset where the bug starts.",
    "found": "Switch found. It was the timezone, not Python. Here is the proof.",
    "p1": "Working setup: pass.",
    "p2": "Add only the timezone: fail.",
    "p3": "The reporter's full setup: fail.",
    "p4": "Take only the timezone away: pass.",
    "plain": "Each proof is repeated three times. And plain code decides the answer, not AI.",
    "city": "You can flip the switch yourself. Choose a city, and the test runs again, right now.",
    "dubai": "Dubai: fail. It is already next year there.",
    "london": "London: pass. Same code, same moment. Only the timezone changed.",
    "trust": "But AI wrote that test. Why trust it? By default, we don't.",
    "gate": "This second test looks fine, but the way it freezes the clock would hide the bug. "
            "FlipPoint rejects it, and says why.",
    "card": "The proof card shows where the bug starts. UTC+4 fails, and UTC+3:30 passes.",
    "fix": "It gives a workaround that was tested. The maintainer approves the test, "
           "and downloads it for the project.",
    "real": "Now a real GitHub issue: Werkzeug 2789.",
    "small": "We wrote a small app with the versions it names. Seven packages changed at once.",
    "search": "Tavily searches the release notes, and AI picks what to try first. "
              "That changes only the order, never the verdict.",
    "werkzeug": "The new Werkzeug breaks the app, and the old one fixes it.",
    "order": "The search put it first. Without the search, it would have been last. And here is the source.",
    "score": "We tested 35 cases with known answers. FlipPoint got 32 right, and never named a wrong switch.",
    "alone": "The same AI on its own got 26 right, and named two wrong ones.",
    "limits": "FlipPoint covers Python versions, packages and timezones, with at most two causes together.",
    "end": "Other tools give you an opinion about a bug. FlipPoint gives you its switch.",
}

CARD = """<!doctype html><meta charset=utf-8><style>
body{margin:0;height:100vh;display:grid;place-content:center;justify-items:center;background:#2236e8;color:#fff;
font-family:"Hanken Grotesk Variable","Segoe UI",sans-serif;text-align:center}
i{display:block;width:210px;height:112px;border-radius:60px;background:#fff;position:relative;margin-bottom:34px}
i:after{content:"";position:absolute;top:14px;left:14px;width:84px;height:84px;border-radius:50%;background:#99a4c0;
animation:on .7s 1s forwards cubic-bezier(.3,1.6,.5,1)}@keyframes on{to{transform:translateX(98px);background:#2236e8}}
h1{font-size:104px;letter-spacing:-.04em;margin:0}p{font-size:34px;color:#dfe4ff;margin:14px 0 0}</style>
<i></i><h1>FlipPoint</h1><p>SUB</p>"""
TERMINAL = """<!doctype html><meta charset=utf-8><style>body{margin:0;height:100vh;background:#2236e8;display:grid;place-items:center}
div{width:1340px;background:#10183a;border-radius:16px;padding:30px 38px;box-shadow:0 30px 60px #0006}
pre{margin:0;color:#dfe4ff;font:23px/1.6 Consolas,monospace;white-space:pre-wrap}b{color:#ff8a76}u{color:#ffc94d;text-decoration:none}
</style><div><pre>TEXT</pre></div>"""
CURSOR = """(() => { if (document.getElementById('demo-cursor')) return;
const c = document.createElement('div'); c.id = 'demo-cursor';
c.style.cssText = 'position:fixed;left:0;top:0;z-index:99999;pointer-events:none;transition:transform .55s cubic-bezier(.4,0,.2,1);transform:translate(900px,560px)';
c.innerHTML = '<svg width="34" height="40" viewBox="0 0 24 28"><path d="M3 2v20l5.5-5 3.6 8.2 3.6-1.6L12.1 15.6H20z" fill="#10183a" stroke="#fff" stroke-width="1.8"/></svg>';
document.documentElement.append(c);
window.demoMove = (x, y) => { c.style.transform = `translate(${x - 4}px,${y - 3}px)` };
window.demoPress = (x, y) => { const r = document.createElement('div');
r.style.cssText = `position:fixed;left:${x - 22}px;top:${y - 22}px;width:44px;height:44px;border-radius:50%;border:4px solid #ffc94d;z-index:99998;pointer-events:none`;
document.documentElement.append(r); r.animate([{transform:'scale(.3)',opacity:1},{transform:'scale(1.3)',opacity:0}],500).onfinish = () => r.remove() } })()"""


def spoken(text: str) -> str:
    for written, sound in sorted(SOUNDS.items(), key=lambda item: -len(item[0])):
        text = text.replace(written, sound)
    return text


def make_voice() -> dict[str, tuple[Path, float]]:
    """One sound file per line. Unchanged lines are reused."""
    WORDS.mkdir(parents=True, exist_ok=True)
    engine, made = None, {}
    for name, text in LINES.items():
        path = WORDS / f"{name}-{hashlib.sha256((f"{VOICE} {SPEED} " + spoken(text)).encode()).hexdigest()[:8]}.wav"
        if not path.is_file():
            if engine is None:
                from kokoro_onnx import Kokoro
                engine = Kokoro(str(OUT / "models/kokoro-v1.0.onnx"), str(OUT / "models/voices-v1.0.bin"))
            sound, rate = engine.create(spoken(text), voice=VOICE, speed=SPEED, lang="en-us")
            assert rate == RATE
            soundfile.write(path, sound, rate)
        made[name] = path, soundfile.info(path).duration
    return made


class ToDisk(list):
    """Frames go straight to disk, because three minutes of them do not fit in memory."""

    def append(self, item) -> None:
        stamp, data = item
        (FRAMES / f"{stamp:.4f}.jpg").write_bytes(base64.b64decode(data))


class Show:
    def __init__(self, tab: Browser, voice: dict) -> None:
        self.tab, self.voice, self.said = tab, voice, []

    async def say(self, name: str, pause: float = 0.35) -> None:
        self.said.append((time.time(), name))
        await asyncio.sleep(self.voice[name][1] + pause)

    async def html(self, text: str) -> None:
        frame = (await self.tab.call("Page.getFrameTree"))["frameTree"]["frame"]["id"]
        await self.tab.call("Page.setDocumentContent", frameId=frame, html=text)

    async def go(self, path: str, text: str) -> None:
        await self.tab.call("Page.navigate", url=PAGE + path)
        await self.tab.wait(text)
        await self.tab.js(CURSOR)

    async def press(self, x: float, y: float) -> None:
        await self.tab.js(f"demoMove({x},{y})")
        await asyncio.sleep(0.6)
        await self.tab.js(f"demoPress({x},{y})")
        await self.tab.point(x, y, press=True)

    async def place(self, find: str) -> tuple[float, float]:
        found = await self.tab.js(f"(() => {{ const r = ({find}).getBoundingClientRect();"
                                  " return [r.x + r.width / 2, r.y + r.height / 2] })()")
        if not found:
            raise Problem(f"Not on the page: {find}")
        return found

    async def click(self, selector: str, text: str = "") -> None:
        await self.press(*await self.place(f"[...document.querySelectorAll({json.dumps(selector)})]"
                                           f".find(e => e.innerText.trim().startsWith({json.dumps(text)}))"))

    async def finished(self, seconds: float = 60) -> None:
        end = time.monotonic() + seconds
        while not await self.tab.js("!!document.getElementById('part-4')"):
            if time.monotonic() > end:
                raise Problem("The investigation took too long")
            await asyncio.sleep(0.1)
        await self.tab.js(CURSOR)

    async def scroll(self, selector: str, block: str = "center") -> None:
        await self.tab.js(f"document.querySelector({json.dumps(selector)})"
                          f".scrollIntoView({{behavior:'smooth',block:'{block}'}})")
        await asyncio.sleep(0.9)


def gate_output() -> str:
    command = "python flippoint.py demo/invoice/case.json --check-test demo/invoice/bad_test.py"
    done = subprocess.run([str(PYTHON), *command.split()[1:]], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    code = (ROOT / "demo/invoice/bad_test.py").read_text(encoding="utf-8")
    code = code.split('"""')[-1].strip()
    if "NOT ACCEPTED" not in done.stdout:
        raise Problem("The gate did not reject the bad test")
    answer = html.escape(done.stdout.strip()).replace("NOT ACCEPTED", "<b>NOT ACCEPTED</b>")
    return TERMINAL.replace("TEXT", f"{html.escape(code)}\n\n<u>&gt; {html.escape(command)}</u>\n\n{answer}")


async def perform(show: Show) -> None:
    tab = show.tab
    terminal = await asyncio.to_thread(gate_output)
    await show.html(CARD.replace("SUB", "Find the setting that turns a bug on, and prove it"))
    await tab.call("Page.startScreencast", format="jpeg", quality=92)
    await asyncio.sleep(1)
    await show.say("title", 0.8)

    await show.go("/", "Dates are wrong, please fix")
    await asyncio.sleep(1.2)
    x, y = await show.place("document.querySelector('.issue')")
    await tab.js(f"demoMove({x},{y + 14})")
    await show.say("issue")
    x, y, width, height = await tab.js("(() => { const r = document.querySelector('.console').getBoundingClientRect();"
                                       " return [r.x, r.y, r.width, r.height] })()")
    talk = asyncio.create_task(show.say("differ"))
    await asyncio.sleep(show.voice["differ"][1] - 3)
    for part in (0.36, 0.5, 0.64):
        await tab.js(f"demoMove({x + width * part},{y + height * 0.8})")
        await asyncio.sleep(0.9)
    await talk
    talk = asyncio.create_task(show.say("guess"))
    await asyncio.sleep(2)
    for part in (0.36, 0.33, 0.31, 0.39):  # The lever's place depends on the window.
        await show.press(x + width * part, y + height * 0.66)
        await asyncio.sleep(0.4)
        if await tab.js("document.querySelector('.levers button').ariaPressed") == "true":
            break
    else:
        raise Problem("The Python lever could not be pulled")
    await talk
    await show.click("form button.primary", "Investigate")
    await asyncio.sleep(0.5)
    for name in ("live", "locked", "offsets", "plain"):
        await show.say(name)
    await show.finished()
    await show.click(".steps button", "Working setup")
    await show.say("found")
    for name, step in (("p1", "Working setup"), ("p2", "Working, plus"), ("p3", "Reporter's setup"),
                       ("p4", "Reporter's, without")):
        await show.click(".steps button", step)
        await show.say(name, 0.5)

    await show.scroll(".cities")
    await show.say("city")
    for city in ("Dubai", "London"):
        await show.click(".city-buttons button", city)
        for _ in range(200):
            if (await tab.js("document.querySelector('.city-result').innerText")).startswith(f"{city}, "):
                break
            await asyncio.sleep(0.1)
        await show.say(city.lower(), 0.6)
    record = await tab.js("location.search")

    await show.html(terminal)
    await show.say("trust")
    await show.say("gate", 1)

    await show.go(f"/{record}", "Proof card")
    await tab.js("document.querySelector('.flip-point').scrollIntoView({block:'center'})")
    await asyncio.sleep(1)
    await show.say("card")
    talk = asyncio.create_task(show.say("fix"))
    await show.scroll("[aria-label$='workaround']")
    await show.click("[aria-label$='workaround']")
    await asyncio.sleep(1)
    await show.scroll(".card button.primary")
    await show.click(".card button.primary", "Approve test")
    await talk
    await tab.wait("Download the test", 30)
    await tab.js(CURSOR)
    await show.scroll("a.button")
    await tab.js("demoMove(...(r => [r.x + r.width / 2, r.y + r.height / 2])(document.querySelector('a.button').getBoundingClientRect()))")
    await asyncio.sleep(1.4)

    await show.go("/", "Dates are wrong, please fix")
    await asyncio.sleep(0.6)
    await show.click("label.choice", "Real issue")
    await show.say("real")
    await show.click("form button.primary", "Investigate")
    await asyncio.sleep(0.4)
    await show.say("small")
    await show.say("search")
    await show.finished()
    await show.click(".steps button", "Working, plus")
    talk = asyncio.create_task(show.say("werkzeug", 0.6))
    await asyncio.sleep(1.4)
    await show.click(".steps button", "Reporter's, without")
    await talk
    await show.scroll(".order")
    await show.say("order", 0.6)

    await tab.js("scrollTo({top:0})")
    await show.click("header .to-list", "All issues")
    await tab.wait("issues investigated.")
    await show.say("score")
    talk = asyncio.create_task(show.say("alone"))
    await show.scroll(".issues .miss")
    await talk
    await show.say("limits", 0.5)
    await show.html(CARD.replace("SUB", "Other tools give an opinion about a bug. FlipPoint gives you its switch."))
    await show.say("end", 2.2)
    await tab.call("Page.stopScreencast")


async def record(voice: dict) -> list[tuple[float, str]]:
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    shutil.rmtree(FRAMES, ignore_errors=True)
    FRAMES.mkdir(parents=True)
    server = subprocess.Popen([str(PYTHON), "api.py"], cwd=ROOT, **quiet)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        chrome = subprocess.Popen([find_chrome(), "--headless=new", "--remote-debugging-port=9445", "--hide-scrollbars",
                                   f"--window-size={WIDTH},{HEIGHT}", f"--user-data-dir={profile}", "about:blank"], **quiet)
        try:
            info = None
            for _ in range(100):
                try:
                    urllib.request.urlopen(f"{PAGE}/api/demos", timeout=2)
                    ask = urllib.request.Request("http://127.0.0.1:9445/json/new?about:blank", method="PUT")
                    info = json.load(urllib.request.urlopen(ask, timeout=2))
                    break
                except OSError:
                    await asyncio.sleep(0.3)
            if info is None:
                raise Problem("The page or Chrome did not start")
            async with websockets.connect(info["webSocketDebuggerUrl"], max_size=None) as connection:
                tab = Browser(connection)
                tab.frames = ToDisk()
                for part in ("Runtime.enable", "Page.enable", "Page.bringToFront"):
                    await tab.call(part)
                await tab.call("Emulation.setDeviceMetricsOverride", width=WIDTH, height=HEIGHT,
                               deviceScaleFactor=SCALE, mobile=False)
                await tab.call("Browser.grantPermissions", origin=PAGE,
                               permissions=["clipboardReadWrite", "clipboardSanitizedWrite"])
                show = Show(tab, voice)
                await perform(show)
                if tab.errors:
                    raise Problem(f"Script errors: {tab.errors}")
                return show.said
        finally:
            for process in (chrome, server):
                process.terminate()
                process.wait(10)


def clock(seconds: float) -> str:
    return time.strftime("%H:%M:%S", time.gmtime(seconds)) + f",{int(seconds % 1 * 1000):03d}"


def join(voice: dict, said: list[tuple[float, str]]) -> Path:
    """Frames, voice and captions into one film. The real speed is kept."""
    files = sorted(FRAMES.glob("*.jpg"), key=lambda p: float(p.stem))
    stamps = [float(p.stem) for p in files]
    start, end = stamps[0], said[-1][0] + voice[said[-1][1]][1] + 2
    listing = []
    for file, now, later in zip(files, stamps, [*stamps[1:], end]):
        listing += [f"file 'frames/{file.name}'", f"duration {max(later - now, 0.001):.4f}"]
    (OUT / "frames.txt").write_text("\n".join([*listing, f"file 'frames/{files[-1].name}'"]), encoding="utf-8")

    sound = np.zeros(int((end - start + 1) * RATE), dtype=np.float32)
    captions = []
    for when, name in said:
        path, long = voice[name]
        data, _ = soundfile.read(path, dtype="float32")
        at = int((when - start) * RATE)
        sound[at:at + len(data)] += data
        # Long lines become several captions, each shown for its share of the line.
        parts = [p for p in re.split(r"(?<=[.?]) ", LINES[name]) if p]
        begin, letters = when - start, sum(map(len, parts))
        for part in parts:
            share = long * len(part) / letters
            captions.append((begin, begin + share, part))
            begin += share
    soundfile.write(OUT / "voice.wav", sound, RATE)
    (OUT / "captions.srt").write_text("\n".join(
        f"{n}\n{clock(a)} --> {clock(b)}\n{text}\n" for n, (a, b, text) in enumerate(captions, 1)), encoding="utf-8")
    page = int(HEIGHT * SCALE) // 2 * 2
    style = ("FontName=Segoe UI Semibold,FontSize=11,PrimaryColour=&HFFFFFF,Outline=0,Shadow=0,Alignment=2,MarginV=7,"
             "MarginL=10,MarginR=10")
    film = OUT / "flippoint-demo.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "frames.txt", "-i", "voice.wav",
                    "-vf", f"scale=1920:{page}:flags=lanczos:out_range=tv,setsar=1,pad=1920:{page + BAR}:0:0:color=0x10183a,"
                           f"subtitles=captions.srt:force_style='{style}',fps=30,format=yuv420p",
                    "-af", "loudnorm=I=-16:TP=-1.5", "-ar", "48000", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-color_range", "tv",
                    "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-t", f"{end - start:.2f}", film.name],
                   cwd=OUT, check=True)
    return film


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--voice", action="store_true")
    parser.add_argument("--join", action="store_true")
    options = parser.parse_args()
    voice = make_voice()
    print(f"Voice: {sum(long for _, long in voice.values()):.0f} s in {len(voice)} lines")
    if options.voice:
        return
    saved = OUT / "said.json"
    try:
        if not options.join:
            saved.write_text(json.dumps(asyncio.run(record(voice))), encoding="utf-8")
        film = join(voice, json.loads(saved.read_text(encoding="utf-8")))
    except Problem as problem:
        raise SystemExit(f"NO VIDEO. {problem}") from None
    print(f"{film} {film.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
