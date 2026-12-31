"""Draw the README's pictures from docs/measurements.json. No number is typed in here.

pip install fonttools brotli pillow
python scripts/readme_images.py            # the SVG pictures
python scripts/readme_images.py --film     # also docs/images/demo.gif, from rehearse.py --record

Logos: Simple Icons (CC0), and Groq's own mark from svgl.app. Each belongs to its owner.
"""

import argparse
import base64
import io
import json
import statistics
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "images"
FONT = ROOT / "web/node_modules/@fontsource-variable/hanken-grotesk/files/hanken-grotesk-latin-wght-normal.woff2"
DATA = json.loads((ROOT / "docs" / "measurements.json").read_text(encoding="utf-8"))
BLUE, INK, SOFT, LINE = "#2236e8", "#10183a", "#525c7c", "#d3d9ea"
PASS, FAIL = "#1f9d6b", "#e0452c"


def save(name: str, width: int, height: int, body: str, label: str, style: str = "", ground: str = "#ffffff") -> None:
    """Write one SVG with only the letters it uses, because GitHub blocks web fonts in pictures."""
    font = TTFont(FONT)
    options = subset.Options(flavor="woff2")
    cutter = subset.Subsetter(options)
    cutter.populate(text=body)
    cutter.subset(font)
    font.flavor = "woff2"
    data = io.BytesIO()
    font.save(data)
    face = base64.b64encode(data.getvalue()).decode()
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(label, {'"': "&quot;"})}">
<style>
@font-face {{ font-family: Hanken; font-weight: 100 900; src: url(data:font/woff2;base64,{face}) format("woff2"); }}
text {{ font-family: Hanken, system-ui, sans-serif; fill: {INK}; font-size: 16px; }}
.title {{ font-size: 22px; font-weight: 720; }} .soft {{ fill: {SOFT}; }} .bold {{ font-weight: 700; }}
.end {{ text-anchor: end; }} .mid {{ text-anchor: middle; }} .white {{ fill: #fff; }}
{style}
@media (prefers-reduced-motion: reduce) {{ * {{ animation: none !important; }} }}
</style>
<rect width="{width}" height="{height}" rx="16" fill="{ground}"/>
{body}
</svg>
'''
    (OUT / name).write_text(svg, encoding="utf-8", newline="\n")


def text(x: float, y: float, words: object, kind: str = "", extra: str = "") -> str:
    return f'<text x="{x:g}" y="{y:g}" class="{kind}" {extra}>{escape(str(words))}</text>'


def hero() -> None:
    style = """
.knob { animation: slide 6s infinite cubic-bezier(.4,1.4,.5,1); }
.off, .on { animation: 6s infinite steps(1); } .off { animation-name: show-off; } .on { animation-name: show-on; }
@keyframes slide { 0%, 45% { transform: none; } 50%, 95% { transform: translateX(150px); } 100% { transform: none; } }
@keyframes show-off { 0% { opacity: 1; } 47% { opacity: 0; } 97% { opacity: 1; } }
@keyframes show-on { 0% { opacity: 0; } 47% { opacity: 1; } 97% { opacity: 0; } }
"""
    body = f'''
{text(64, 158, "FlipPoint", "white", 'style="font-size:92px;font-weight:800;letter-spacing:-4px"')}
{text(68, 216, "Find the setting that turns a bug on, and prove it.", "white", 'style="font-size:28px;font-weight:560"')}
{text(68, 288, "Bug report in. The one difference that causes it out,", "white", 'style="font-size:20px"')}
{text(68, 316, "tested both ways in containers.", "white", 'style="font-size:20px"')}
<g transform="translate(850 36)">
  <rect width="350" height="112" rx="16" fill="{INK}"/>
  <g class="off">{text(28, 66, "PASS", "", 'style="font-size:52px;font-weight:800;fill:#46dba0"')}{text(30, 94, "The app says 2026", "white")}</g>
  <g class="on" opacity="0">{text(28, 66, "FAIL", "", 'style="font-size:52px;font-weight:800;fill:#ff8a76"')}{text(30, 94, "The app says 2027", "white")}</g>
  <rect x="25" y="188" width="300" height="150" rx="75" fill="#99a4c0"/>
  <rect class="on" opacity="0" x="25" y="188" width="300" height="150" rx="75" fill="#ff6a52"/>
  <g class="knob"><circle cx="100" cy="267" r="60" fill="{INK}" opacity=".25"/><circle cx="100" cy="263" r="60" fill="#fff"/></g>
  <g class="off">{text(175, 374, "Timezone: UTC", "mid white", 'style="font-size:20px;font-weight:650"')}</g>
  <g class="on" opacity="0">{text(175, 374, "Timezone: Asia/Kolkata", "mid white", 'style="font-size:20px;font-weight:650"')}</g>
</g>'''
    save("hero.svg", 1280, 440, body, "FlipPoint. A switch moves from UTC to Asia/Kolkata and the test goes from PASS to FAIL.",
         style, BLUE)


def stack() -> None:
    logos = json.loads((ROOT / "scripts" / "logos.json").read_text(encoding="utf-8"))
    roles = {"Python": "core", "Docker": "every test run", "Pytest": "the tests", "Pydantic": "checked data",
             "FastAPI": "backend", "SQLite": "saved results", "Next.js": "page", "React": "page",
             "Three.js": "3D console", "TypeScript": "page code", "Groq": "AI for now", "Tavily": "release notes"}
    body, cell, tall = "", 200, 104
    for number, (name, role) in enumerate(roles.items()):
        x, y = 32 + number % 6 * (cell + 4), 24 + number // 6 * tall
        body += f'<g class="logo" style="animation-delay:{number * .12:.2f}s">'
        logo = logos.get(name)
        if logo and "svg" in logo:
            body += (f'<svg x="{x}" y="{y + 14}" width="42" height="42" viewBox="0 0 {logo["box"]} {logo["box"]}">'
                     f'{logo["svg"]}</svg>')
        elif logo:
            body += f'<path transform="translate({x} {y + 14}) scale(1.75)" fill="{logo["color"]}" d="{logo["path"]}"/>'
        else:  # no free logo was found for Tavily
            body += (f'<rect x="{x}" y="{y + 14}" width="42" height="42" rx="10" fill="{INK}"/>'
                     + text(x + 21, y + 43, name[0], "mid white bold", 'style="font-size:24px"'))
        body += text(x + 56, y + 32, name, "bold") + text(x + 56, y + 53, role, "soft", 'style="font-size:15px"') + "</g>"
    save("stack.svg", 1280, 232, body, "Built with " + ", ".join(roles),
         ".logo { animation: rise .6s backwards; } @keyframes rise { from { transform: translateY(14px); opacity: 0; } }")


def bars(name: str, title: str, note: str, rows: list[tuple[str, float]], unit: str, colours: list[str] | None = None) -> None:
    left, right, top, step = 330, 90, 108, 50
    most = max(value for _, value in rows)
    height = top + step * len(rows) + 14
    body = text(32, 44, title, "title") + text(32, 72, note, "soft")
    body += f'<path d="M{left} {top - 12}V{height - 18}" stroke="{LINE}"/>'
    for number, (label, value) in enumerate(rows):
        y, long = top + number * step, (1000 - left - right) * value / most
        colour = colours[number] if colours else BLUE
        body += text(left - 16, y + 17, label, "end")
        body += (f'<path class="bar" style="animation-delay:{number * .15:.2f}s;transform-origin:{left}px 0" fill="{colour}" '
                 f'd="M{left} {y}h{long - 4:.1f}q4 0 4 4v14q0 4 -4 4h-{long - 4:.1f}z"/>')
        body += text(left + long + 12, y + 17, f"{value:g}{unit}", "bold")
    save(name, 1000, height, body, title + ". " + "; ".join(f"{a}: {b:g}{unit}" for a, b in rows),
         ".bar { animation: grow .9s backwards cubic-bezier(.2,.8,.2,1); } @keyframes grow { from { transform: scaleX(0); } }")


def flip_point() -> None:
    offsets = DATA["invoice_offsets"]
    left, wide = 60, 880

    def place(minutes: int) -> float:
        return left + (minutes + 720) / (840 + 720) * wide

    start = min(o["minutes"] for o in offsets if o["outcome"] == "FAIL")
    body = text(32, 44, "The year is wrong from UTC+4:00", "title")
    body += text(32, 72, "Timezone demo: every offset FlipPoint tested, with the clock fixed at one moment", "soft")
    body += f'<path d="M{left} 170H{left + wide}" stroke="{LINE}" stroke-width="2"/>'
    for hour in range(-12, 15, 2):
        x = place(hour * 60)
        body += f'<path d="M{x:.1f} 170v8" stroke="{LINE}"/>' + text(x, 200, f"{hour:+d}" if hour else "UTC", "mid soft")
    for number, item in enumerate(offsets):
        x = place(item["minutes"])
        dot = (f'<circle cx="{x:.1f}" cy="170" r="9" fill="{PASS}" stroke="#fff" stroke-width="2"/>' if item["outcome"] == "PASS" else
               f'<rect x="{x - 8:.1f}" y="162" width="16" height="16" rx="3" fill="{FAIL}" stroke="#fff" stroke-width="2"/>')
        body += f'<g class="dot" style="animation-delay:{number * .15:.2f}s">{dot}</g>'
    x = place(start)
    body += f'<path d="M{x - 2:.1f} 156V120" stroke="{INK}" stroke-width="1.5"/>' + text(x, 111, "Flip point", "mid bold")
    body += f'<circle cx="68" cy="240" r="8" fill="{PASS}"/>' + text(86, 246, "Passes") + \
        f'<rect x="166" y="232" width="16" height="16" rx="3" fill="{FAIL}"/>' + text(192, 246, "Fails")
    save("flip-point.svg", 1000, 270, body, f"Offsets tested: {', '.join(o['label'] + ' ' + o['outcome'] for o in offsets)}",
         ".dot { animation: pop .4s backwards; } @keyframes pop { from { opacity: 0; transform: translateY(-14px); } }")


def pair() -> None:
    table = {(r["numpy"], r["timezone"]): r["outcome"] for r in DATA["sessions_pair"]}
    body = text(32, 44, "Two causes, both needed", "title")
    body += text(32, 72, "Two-cause demo: each combination on the working setup, 3 runs each", "soft")
    for col, zone in enumerate((False, True)):
        body += text(465 + col * 280, 116, f"Timezone: {'Asia/Kolkata' if zone else 'UTC'}", "mid bold")
        for row, numpy in enumerate((False, True)):
            outcome, x, y = table[numpy, zone], 330 + col * 280, 134 + row * 92
            fill, mark = ("#def2e6", PASS) if outcome == "PASS" else ("#fce4de", FAIL)
            body += (f'<g class="cell" style="animation-delay:{(row * 2 + col) * .35:.2f}s"><rect x="{x}" y="{y}" width="270" height="82" rx="10" fill="{fill}"/>'
                     f'<rect x="{x + 88}" y="{y + 33}" width="16" height="16" rx="{8 if outcome == "PASS" else 3}" fill="{mark}"/>'
                     + text(x + 116, y + 48, outcome, "bold", 'style="font-size:20px"') + "</g>")
    for row, version in enumerate(("1.26.4", "2.0.0")):
        body += text(310, 181 + row * 92, f"NumPy {version}", "end bold")
    save("two-causes.svg", 1000, 336, body, "Only NumPy 2.0.0 together with Asia/Kolkata fails.",
         ".cell { animation: pop .5s backwards; } @keyframes pop { from { opacity: 0; transform: translateY(10px); } }")


def film() -> None:
    """Turn the recorded frames into a small GIF: the parts listed under film_parts, each as
    [first second, last second, speed]. Look at the frames and update them after a new recording."""
    from PIL import Image

    files = sorted((ROOT / "results" / "frames").glob("*.jpg"), key=lambda p: float(p.stem))
    stamps = [float(p.stem) for p in files]
    rate, pictures = 8, []
    for first, last, speed in DATA["film_parts"]:
        moment = first
        while moment < last:
            index = max(i for i, s in enumerate(stamps) if s <= stamps[0] + moment)
            pictures.append(Image.open(files[index]).convert("RGB").resize((960, 600), Image.LANCZOS))
            moment += speed / rate
    # A GIF has few colours, so small coloured parts need a reserved place.
    kept = ["#ffc94d", "#46dba0", "#ff6a52", "#ff8a76", "#6fe6b4", "#ffb3a6", BLUE, INK, "#e4e8ff", "#def2e6", "#fce4de"]
    palette = Image.new("RGB", (960, 600 * 6 + 60 * len(kept)))
    for number, colour in enumerate(kept):
        palette.paste(colour, (0, 3600 + 60 * number, 960, 3660 + 60 * number))
    for number in range(6):
        palette.paste(pictures[(len(pictures) - 1) * number // 5], (0, 600 * number))
    palette = palette.quantize(160, dither=Image.Dither.NONE)
    small = [p.quantize(palette=palette, dither=Image.Dither.NONE) for p in pictures]
    small[0].save(OUT / "demo.gif", save_all=True, append_images=small[1:], duration=1000 // rate, loop=0, optimize=True)
    print(f"demo.gif: {len(small)} pictures, {(OUT / 'demo.gif').stat().st_size / 1e6:.1f} MB")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--film", action="store_true")
    options = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    hero()
    stack()
    flip_point()
    pair()
    runs = DATA["rehearsal_seconds"]

    def middle(name: str) -> float:
        return round(statistics.median(run[name] for run in runs))

    bars("time.svg", "From bug report to proof in under a minute",
         f"Seconds for a whole investigation with saved AI replies and ready containers, middle of {len(runs)} runs",
         [("Package, 1 of 12", middle("totals")), ("Timezone and flip point", middle("invoice")),
          ("Two causes together", middle("sessions"))], " s")
    first = DATA["two_cause_first_run_seconds"]
    bars("first-run.svg", "Sharing downloads made first runs faster", "Two-cause demo, seconds, one run each",
         [("First run, before", first["before"]), ("First run, now", first["now"]), ("Later runs", first["ready"])], " s",
         ["#99a4c0", BLUE, BLUE])
    bars("cases.svg", f"{sum(DATA['evaluation_cases'].values())} evaluation cases, each with a known answer",
         "Number of cases by type", list(DATA["evaluation_cases"].items()), "")
    score = DATA["evaluation_score"]
    bars("score.svg", "Tests beat reading", f"Correct verdicts in {score['cases']} cases with known answers",
         [("FlipPoint", score["flippoint"]), ("The same AI alone", score["ai_alone"])], f" of {score['cases']}", [BLUE, "#99a4c0"])
    if options.film:
        film()


if __name__ == "__main__":
    main()
