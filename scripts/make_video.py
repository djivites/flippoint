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
SOUNDS = {"FlipPoint": "Flip Point", "Werkzeug": "Verk-tsoyg", "NumPy": "Num Pie", "2.0": "two point oh", "Werkzeug 3": "Verk-tsoyg three",
          "35": "thirty-five", "32": "thirty-two",
          "26": "twenty-six"}

LINES = {
    "github": "This is GitHub, live. A new version of Werkzeug came out, and someone's Flask app stopped starting.",
    "report": "The report has an error, a few versions, and one line of code. "
              "Now somebody has to rebuild that computer, and find the cause.",
    "copy": "FlipPoint does that. So I copy the link, and nothing else.",
    "paste": "I paste it, and press one button.",
    "fetch": "This is running live, with no saved answers. It fetches the issue, and AI finds the code and the versions.",
    "past": "Then it goes back in time. It installs the packages from that day, and runs the code in a locked container.",
    "again": "Look: the same error as in the report. The bug just happened again, here.",
    "april": "With the packages from six months earlier, the same code works. So something in between broke it.",
    "filled": "The white boxes were in the issue. Plain code checked that, so AI cannot invent them. "
              "FlipPoint worked out the others.",
    "yes": "A person confirms that this is the bug. Now, find the cause.",
    "search": "Tavily searches the release notes, and AI picks what to try first. "
              "That changes only the order, never the verdict.",
    "locked": "Every lever that moves is a real run, in a container with no network and no keys.",
    "found": "Switch found. It is Werkzeug 3. Here is the proof.",
    "w1": "The older packages: pass.",
    "w2": "Change only Werkzeug: fail.",
    "w3": "The reporter's setup: fail.",
    "w4": "Put only Werkzeug back: pass.",
    "plain": "Each proof is repeated three times. And plain code decides the answer, not AI.",
    "fix": "The proof card gives a fix that was tested on the reporter's setup: go back to the older Werkzeug.",
    "numpy": "Was that luck? Here is another real one, from NumPy. Its strip function removes one letter too many.",
    "same": "Same steps. Only the link.",
    "forward": "Older versions do not have this function. So FlipPoint goes forward in time, to a version where it works.",
    "builds": "Each date you see is a real setup, built again from the packages of that day.",
    "honest": "And if the code works on no date, FlipPoint says so. We tried four links, and that happened with one of them.",
    "numpyfound": "Switch found: NumPy 2.0.",
    "team": "And in the issue, the NumPy team says the same. This is a regression in 2.0.",
    "vague": "But many reports have no code at all. Dates are wrong, please fix. That is the whole report.",
    "capture": "Here, the reporter runs one small file that saves their setup. "
               "It differs in three ways: Python, a package, and the timezone.",
    "live": "This time, AI writes the test. It must fail the same way as the report, three times.",
    "offsets": "The timezone looks guilty. So FlipPoint also searches for the exact offset where the bug starts.",
    "halves": "Each step is one more run, closer to the edge. Plus three passes. Plus four fails.",
    "edge": "In this example, the bug starts at UTC plus four.",
    "zone": "Switch found. It was the timezone.",
    "city": "You can flip this switch yourself. Choose a city, and the test runs again, right now.",
    "dubai": "Dubai: fail. It is already next year there.",
    "london": "London: pass. Same code, same moment. Only the timezone changed.",
    "trust": "But AI wrote that test. Why trust it? By default, we don't.",
    "gate": "This second test looks fine, but the way it freezes the clock would hide the bug. "
            "FlipPoint rejects it, and says why.",
    "approve": "When the test is right, the maintainer approves it, and downloads it for the project.",
    "score": "We tested 35 cases with known answers. FlipPoint got 32 right, and never named a wrong switch.",
    "alone": "The same AI on its own got 26 right, and named two wrong ones.",
    "limits": "It covers Python versions, packages and timezones. "
              "A link alone is enough when the issue has code that runs by itself.",
    "end": "Other tools give you an opinion about a bug. FlipPoint gives you its switch.",
}
WERKZEUG = "https://github.com/pallets/werkzeug/issues/2789"
NUMPY = "https://github.com/numpy/numpy/issues/26898"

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


# Chrome records the page without its address bar, so the real address is drawn above it.
ADDRESS = """(() => { if (document.getElementById('demo-address')) return; const b = document.createElement('div'); b.id = 'demo-address'; b.textContent = location.href;
b.style.cssText = 'position:fixed;left:0;right:0;top:0;height:48px;z-index:99990;background:#dfe4ff;color:#10183a;font:600 20px/48px Segoe UI,sans-serif;padding-left:24px';
document.documentElement.style.marginTop = '48px'; document.documentElement.append(b) })()"""
# People who wrote on GitHub did not ask to be in this film.
BLUR = """if (location.host === 'github.com') { const s = new CSSStyleSheet();
s.replaceSync('img[src*="avatars"] { filter: blur(6px) }'); document.adoptedStyleSheets = [s] }"""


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
    """Frames go straight to disk, because minutes of them do not fit in memory."""

    def append(self, item) -> None:
        stamp, data = item
        (FRAMES / f"{stamp:.4f}.jpg").write_bytes(base64.b64decode(data))


class Show:
    def __init__(self, tab: Browser, voice: dict) -> None:
        self.tab, self.voice, self.said, self.filming = tab, voice, [], False

    async def film(self) -> None:
        """Chrome stops filming when the page moves to another website, so start it again."""
        if self.filming:
            await self.tab.call("Page.startScreencast", format="jpeg", quality=92)

    async def say(self, name: str, pause: float = 0.35) -> None:
        self.said.append((time.time(), name))
        await asyncio.sleep(self.voice[name][1] + pause)

    async def html(self, text: str) -> None:
        frame = (await self.tab.call("Page.getFrameTree"))["frameTree"]["frame"]["id"]
        await self.tab.call("Page.setDocumentContent", frameId=frame, html=text)

    async def go(self, path: str, text: str) -> None:
        await self.tab.call("Page.navigate", url=PAGE + path)
        await self.film()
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


async def open_issue(show: Show, link: str) -> None:
    """The real page on github.com, as anyone sees it."""
    await show.tab.call("Page.navigate", url=link)
    await show.film()
    await show.tab.wait("New issue")
    await asyncio.sleep(1.5)
    await show.tab.js(ADDRESS)
    await show.tab.js(CURSOR)


async def copy_link(show: Show) -> None:
    await show.press(420, 24)
    await show.tab.js("document.getElementById('demo-address').style.background = '#ffc94d'")


async def paste_link(show: Show, link: str) -> None:
    await show.go("/", "Paste a GitHub issue link")
    await asyncio.sleep(0.8)
    await show.click("#issue-link")
    await show.tab.call("Input.insertText", text=link)
    await asyncio.sleep(0.8)
    await show.click(".link-form button", "Read the issue")


async def point_at(show: Show, find: str) -> None:
    x, y = await show.place(find)
    await show.tab.js(f"demoMove({x},{y})")


async def perform(show: Show) -> None:
    tab = show.tab
    terminal = await asyncio.to_thread(gate_output)

    # A real issue, from its page on GitHub to the proven cause.
    await open_issue(show, WERKZEUG)
    show.filming = True
    await show.film()
    await asyncio.sleep(1)
    await show.say("github")
    talk = asyncio.create_task(show.say("report"))
    for text in ("ImportError", "FROM python", "Python version"):
        await point_at(show, "[...document.querySelectorAll('.markdown-body code, .markdown-body li')]"
                             f".find(e => e.innerText.includes('{text}'))")
        await asyncio.sleep(1.5)
    await talk
    talk = asyncio.create_task(show.say("copy"))
    await asyncio.sleep(1.6)
    await copy_link(show)
    await talk
    talk = asyncio.create_task(show.say("paste"))
    await paste_link(show, WERKZEUG)
    await talk
    for name in ("fetch", "past"):
        await show.say(name)
    await tab.wait("Is this the bug?", 60)
    await point_at(show, "document.querySelector('.printed .bad code')")
    await show.say("again")
    await point_at(show, "document.querySelector('.printed > :last-child code')")
    await show.say("april")
    await point_at(show, "document.querySelector('.found-facts .stated')")
    await show.say("filled")
    talk = asyncio.create_task(show.say("yes"))
    await asyncio.sleep(1.5)
    await show.click("button.yes")
    await talk
    await show.say("search")
    await show.say("locked")
    await show.finished()
    await show.click(".steps button", "Working setup")
    await show.say("found")
    for name, step in (("w1", "Working setup"), ("w2", "Working, plus"), ("w3", "Reporter's setup"),
                       ("w4", "Reporter's, without")):
        await show.click(".steps button", step)
        await show.say(name, 0.5)
    await show.say("plain")
    await show.scroll(".card", "start")
    await point_at(show, "document.querySelector(\"[aria-label$='workaround']\")")
    await show.say("fix", 0.8)

    # Another one, which was fixed later.
    await open_issue(show, NUMPY)
    await show.say("numpy")
    await copy_link(show)
    await asyncio.sleep(0.5)
    talk = asyncio.create_task(show.say("same"))
    await paste_link(show, NUMPY)
    await talk
    await show.say("forward", 1.5)
    await show.say("builds", 1.5)
    await show.say("honest")
    await tab.wait("Is this the bug?", 90)
    await asyncio.sleep(2)
    await show.click("button.yes")
    await show.finished()
    await show.click(".steps button", "Working, plus")
    await show.say("numpyfound", 1)
    await open_issue(show, NUMPY)
    find = "[...document.querySelectorAll('.markdown-body')].find(e => e.innerText.startsWith('This is a regression in 2.0'))"
    await tab.js(f"({find}).scrollIntoView({{behavior:'smooth',block:'center'}})")
    await asyncio.sleep(1.2)
    await point_at(show, find)
    await show.say("team", 0.8)

    # A report with no code and no versions.
    await show.go("/", "Dates are wrong, please fix")
    await asyncio.sleep(0.8)
    await point_at(show, "document.querySelector('.issue')")
    await show.say("vague")
    x, y, width, height = await tab.js("(() => { const r = document.querySelector('.console').getBoundingClientRect();"
                                       " return [r.x, r.y, r.width, r.height] })()")
    talk = asyncio.create_task(show.say("capture"))
    await asyncio.sleep(show.voice["capture"][1] - 3)
    for part in (0.36, 0.5, 0.64):
        await tab.js(f"demoMove({x + width * part},{y + height * 0.8})")
        await asyncio.sleep(0.9)
    await talk
    await show.click(".link-form + form button.primary", "Investigate")
    await asyncio.sleep(0.5)
    await show.say("live")
    await show.say("offsets", 1.5)
    await show.say("halves", 1.5)
    await show.say("edge")
    await show.finished()
    await show.click(".steps button", "Working, plus")
    await show.say("zone")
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
    await show.scroll(".card button.primary")
    talk = asyncio.create_task(show.say("approve"))
    await show.click(".card button.primary", "Approve test")
    await tab.wait("Download the test", 30)
    await tab.js(CURSOR)
    await show.scroll("a.button")
    await point_at(show, "document.querySelector('a.button')")
    await talk
    await asyncio.sleep(0.8)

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
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        # An empty cache, so every AI answer and search in the film is made while it is recorded.
        server = subprocess.Popen([str(PYTHON), "api.py"], cwd=ROOT, **quiet,
                                  env={**os.environ, "FLIPPOINT_CACHE": str(Path(profile) / "cache")})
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
                await tab.call("Page.addScriptToEvaluateOnNewDocument", source=BLUR)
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
