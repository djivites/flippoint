![FlipPoint: find the setting that turns a bug on, and prove it](docs/images/hero.svg)

A user writes "Dates are wrong, please fix". It works on your machine. Somewhere between their setup and yours, one difference turns the bug on.

FlipPoint finds that difference and proves it both ways: adding it makes the test fail, and removing it makes the test pass. It also finds the value where the bug starts and a workaround that has been tested. An AI writes the test. **An AI never decides the answer.** Plain Python code does, from test results.

![One investigation on the page: the levers move while tests run, then the proof replays](docs/images/demo.gif)

The levers are the real differences between two setups. They move as each test runs, and afterwards you can pull them yourself. The screen shows only saved results, so a combination that was never run says "Not tested".

- [Start in five minutes](#start-in-five-minutes)
- [How it works](#how-it-works)
- [What it finds](#what-it-finds)
- [Use it on your own bug](#use-it-on-your-own-bug)
- [Evaluation](#evaluation)
- [Limits](#limits)
- [Prior work](#prior-work)
- [For developers](#for-developers)

![Built with Python, Docker, pytest, Pydantic, FastAPI, SQLite, Next.js, React, Three.js, TypeScript, Groq and Tavily](docs/images/stack.svg)

## Start in five minutes

You need Python 3.12 or newer, Node.js 20.9 or newer, and Docker, with Docker running.

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.in
Copy-Item .env.example .env
docker pull python:3.12-slim
npm --prefix web ci
npm --prefix web run build
```

Linux or macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.in
cp .env.example .env
docker pull python:3.12-slim
npm --prefix web ci
npm --prefix web run build
```

Put your AI key and Tavily key in `.env`, then check everything and start the page:

```
python scripts/check_setup.py
python api.py
```

The check should end with `Ready.` Open http://127.0.0.1:8000, choose a demo and press **Investigate**. The first run of each demo is slower because it builds container images.

No keys yet? This runs the timezone demo with a hand-written test and no AI:

```
python flippoint.py demo/invoice/case_hand_test.json
```

## How it works

```mermaid
flowchart TB
    R["Reporter runs the<br/>capture script"] --> C["Issue + report"]
    M["Setup that works"] --> D
    C --> A["AI writes<br/>one test"]
    A --> G{"Proof gate"}
    G -- "rejected: say why,<br/>up to 3 tries" --> A
    G -- accepted --> D["List the differences"]
    D --> T["Tavily and AI choose<br/>the test order"]
    T --> F["Flip one at a time<br/>in containers"]
    F --> P["Prove it both ways,<br/>3 runs each"]
    P --> W["Flip point and<br/>tested workaround"]
    W --> V["Proof card"]
    classDef ai fill:#ffe9b0,stroke:#b7791f,color:#10183a
    classDef plain fill:#e4e8ff,stroke:#2236e8,color:#10183a
    class A,T ai
    class R,C,M,G,D,F,P,W,V plain
```

Yellow steps use AI or search. Blue steps are plain code. The order of testing can come from AI, but the proof cannot. One more AI answer appears on the proof card, the line of code to look at, and it is labelled "suspected, not proven".

### The proof gate

An AI-written test counts only if it survives this:

```mermaid
sequenceDiagram
    participant AI
    participant Gate as Proof gate
    participant Docker as Container
    AI->>Gate: One test, and a quote for the expected value
    Gate->>Gate: One test function with an assertion?<br/>No mocks, network, skips or changed clock settings?
    Gate->>Docker: Run it 3 times on the reporter's setup
    Docker-->>Gate: PASS, FAIL or ERROR
    alt Fails the way the report says, 3 of 3
        Gate-->>AI: Accepted
    else Anything else
        Gate-->>AI: Rejected, with the reason. Try again, 3 at most
    end
```

See it reject a test that looks fine but would hide the bug:

```
python flippoint.py demo/invoice/case.json --check-test demo/invoice/bad_test.py
```

### The verdict

[verdict.py](backend/proof/verdict.py) asks these questions in this order. There are seven possible answers, and only one of them names a switch.

```mermaid
flowchart TD
    Q0{"Was a test accepted,<br/>and both setups ran?"} -- "setup cannot be built" --> V1["Could not test"]
    Q0 -- "no usable test" --> V4
    Q0 -- yes --> Q2{"Same result<br/>every time?"}
    Q2 -- no --> V2["Flaky"]
    Q2 -- yes --> Q3{"Fails on the<br/>reporter's setup?"}
    Q3 -- no --> V3["Not reproduced"]
    Q3 -- yes --> Q4{"Expected value<br/>confirmed?"}
    Q4 -- no --> V4["Need info"]
    Q4 -- yes --> Q5{"Passes on the<br/>working setup?"}
    Q5 -- no --> V5["Fails on all tested setups"]
    Q5 -- yes --> Q6{"One or two causes<br/>proven both ways?"}
    Q6 -- no --> V6["Switch not found"]
    Q6 -- yes --> V7["Switch found"]
    classDef good fill:#def2e6,stroke:#1f9d6b,color:#10183a
    classDef other fill:#eef1fa,stroke:#525c7c,color:#10183a
    class V7 good
    class V1,V2,V3,V4,V5,V6 other
```

### When one difference is not enough

If no single difference explains the bug, FlipPoint splits the differences into groups and keeps shrinking the group that still causes it. That is [delta debugging](https://www.st.cs.uni-saarland.de/papers/tse2002). When two are left, it proves the pair with every combination.

### Running strangers' code

Tests run in a container with no network, no added privileges, limited memory and processor time, and a read-only copy of the project. No keys are passed in. Text in an issue is treated as data, never as instructions.

## What it finds

| Demo | The issue says | FlipPoint proves |
|---|---|---|
| Timezone | "Dates are wrong, please fix" | The timezone, starting at UTC+4:00 |
| Package | "Large totals lose 1 after I updated" | NumPy 1.26.4 to 2.0.0, among 12 package changes |
| Two causes | "Session length is sometimes off by one second" | NumPy 2.0.0 and the timezone together, starting at UTC+5:00 |

![Offsets tested on the timezone demo: up to UTC+3:30 pass, from UTC+4:00 fail](docs/images/flip-point.svg)

![Two-cause demo: only NumPy 2.0.0 together with Asia/Kolkata fails](docs/images/two-causes.svg)

![Seconds for a whole investigation, by demo](docs/images/time.svg)

![First runs before and after sharing downloads](docs/images/first-run.svg)

These charts are drawn by [scripts/readme_images.py](scripts/readme_images.py) from [docs/measurements.json](docs/measurements.json), measured on one Windows laptop. Your times will differ, and new AI calls add to them.

## Use it on your own bug

**1. The reporter captures the bug.** Send them one file, [flippoint_capture.py](capture/flippoint_capture.py). It needs only Python 3.8 or newer. They run it with the same Python as the failing app:

```
python flippoint_capture.py -- python invoice.py
```

It runs the command, asks what they expected and shows the whole report. It saves `flippoint-report.json` only after they type `yes`, and sends nothing. The home folder path, user name, email addresses and text that looks like a key are removed, but the reporter should still check the preview.

**2. You investigate it.** On the page, choose **My own bug** and add:

- the issue text, or a link to a public GitHub issue
- the reporter's `flippoint-report.json`
- the project's folder on this computer
- a setup where the app works: Python version, packages and timezone

**3. You check the test.** The proof card shows where the expected value came from. Approve the test, or edit it and put it through the gate again. You can also copy a command that repeats the proof without AI.

**4. Flip it yourself.** When the timezone is the switch, choose a city under the levers. The accepted test runs there at once, three times, in new containers. The test's clock stays at the same moment. For the invoice bug, Dubai fails and London passes.

**5. Keep the test.** After you approve it, download it from the proof card and add it to the project, so that the bug cannot come back unnoticed.

**All issues** shows every investigated issue once, sorted by verdict, with what to do next.

Only this computer can open the page, because it can read local folders and start containers. Finished investigations are kept in `results/`.

### What is sent where

| Goes to | What |
|---|---|
| The AI service | The issue, the report without its setup, the project's source files and the package changes |
| Tavily | Package names, versions and the symptom |
| Nobody | Your keys, which stay in `.env` |

FlipPoint works with any OpenAI-compatible service. Set `AI_API_KEY`, `AI_BASE_URL` and `AI_MODEL` in `.env`. It uses Groq today. Replies are saved in `.cache/`, so repeating a run costs nothing.

## Evaluation

![Evaluation cases by type](docs/images/cases.svg)

Thirty cases were planted by us. Five are real, solved GitHub issues from Werkzeug, Jinja, urllib3, Click and humanize. Neither FlipPoint nor the AI sees the answers, and each real issue's own page is hidden from the search. All 35 behave as described when run with hand-written tests.

```
python eval/evaluate.py --check                 # check the cases themselves, no AI, about 5 minutes
python eval/evaluate.py --only tz-day ok-total  # run a few with the AI
python eval/evaluate.py --wait                  # run all 35, waiting when the AI service's limit is reached
python eval/evaluate.py --add-to-page           # show the finished cases under "All issues"
```

The report counts correct verdicts by type and false "Switch found" verdicts, compares FlipPoint with the same AI answering alone, and compares test runs with and without Tavily's ranking.

**The full run is not finished.** After 27 of 35 cases on Groq's `gpt-oss-120b`, 25 verdicts are correct, 2 are wrong, and no wrong switch was named. The eight cases without a result include four of the real issues, and the comparison with the AI alone covers only three, so this is not the final score.

The first cases also found a bug in FlipPoint: the proof gate rejected every test that compared text. We fixed it and ran those cases again. The wrong answers that remain were not used to change anything.

**The search has not saved test runs in these cases yet.** In the four package cases measured so far, FlipPoint needed 7 runs with the search and 7 without it, because the app imports the guilty package directly and FlipPoint already tries those first. Alphabetical order needed 10 or 11. The search should help when the guilty package is one the app never imports. The proof card shows both places in the order, also when they are the same.

## Limits

- It compares Python versions, package versions and the timezone. It does not compare operating systems, hardware, locales, databases or environment variables other than `TZ`.
- It proves one cause, or two together. If three or more are needed, it says so and names no switch.
- It needs a setup where the app works. Without one there is nothing to compare.
- Packages must have ready-made Linux wheels. Packages installed from a local folder or that only work on Windows are listed and not tested.
- Three equal runs do not rule out a rare random failure. A bug that shows once in fifty runs can look steady.
- The flip point holds for the input and moment in the test. With others, the boundary can move.
- The expected value can be wrong if the AI misread the documentation. That is why the source is shown and a person approves the test.
- A container limits what untrusted code can do. It is not a perfect wall.

## Prior work

- **Delta debugging.** Shrinking a set of differences until only the cause is left comes from Zeller and Hildebrandt, [Simplifying and Isolating Failure-Inducing Input](https://www.st.cs.uni-saarland.de/papers/tse2002) (2002). FlipPoint applies it to environments instead of inputs.
- **Tests written from bug reports.** [LIBRO](https://arxiv.org/abs/2209.11515) showed that language models can write tests that reproduce reported bugs, and [later work at Google](https://arxiv.org/abs/2502.01821) used agents for it. Those tests show that a bug exists. FlipPoint uses such a test to find which part of the environment causes it.
- **`git bisect`** searches a project's history for the change that broke it. FlipPoint searches between two setups running the same code.

FlipPoint is built on [Docker](https://www.docker.com), [pytest](https://pytest.org), [time-machine](https://github.com/adamchainz/time-machine), [uv](https://github.com/astral-sh/uv), [FastAPI](https://fastapi.tiangolo.com), [Next.js](https://nextjs.org) and [Three.js](https://threejs.org). The globe uses public-domain [Natural Earth](https://www.naturalearthdata.com) data. The logos above belong to their owners.

## For developers

```
flippoint.py        start in the terminal
api.py              start the page
backend/
  investigation.py  one whole investigation, from issue to proof card
  server.py         the page's API
  cli.py            the terminal version
  triage.py         the list of all issues
  models.py         the data that everything shares
  proof/            containers, proof gate, flips, pairs, flip point, cities, verdict
  services/         AI, Tavily, GitHub
  storage/          project files, saved replies, saved results
web/                the page (Next.js and Three.js)
capture/            the script that reporters run
demo/               four demo bugs, one from a real GitHub issue
eval/               the 35 evaluation cases and their scoring
scripts/            setup check, rehearsal, README pictures
tests/              fast tests and container tests
docs/               plan, demo script, pictures
```

```mermaid
flowchart TB
    subgraph Browser
        P["web/: page, 3D console, globe"]
    end
    subgraph Backend["backend/, Python on this computer"]
        API["server.py"] --> CORE["investigation.py"]
        CLI["cli.py"] --> CORE
        CORE --> PROOF["proof/: gate, flips,<br/>flip point, verdict"]
        CORE --> SERV["services/: AI, research"]
        CORE --> STORE[("storage/")]
        SERV --> STORE
    end
    P <--> API
    PROOF --> BOX[["Docker containers"]]
    SERV --> OUT(["AI service, Tavily, GitHub"])
```

| Command | What it does |
|---|---|
| `python -m pytest -m "not docker"` | Tests the logic, in seconds |
| `python -m pytest -m docker` | Tests with real containers |
| `python scripts/rehearse.py` | Performs the [demo script](docs/DEMO.md) in a real browser and times it. Needs Chrome and `pip install websockets` |
| `python scripts/compare_models.py MODEL_1 MODEL_2` | Compares AI models on the demo issues |
| `npm --prefix web run dev` | Shows page changes as you make them at http://127.0.0.1:3000, while `python api.py` runs |
| `npm --prefix web run lint` | Checks the page's code |

`requirements.txt` records the exact versions on the Windows development machine. The plan and its progress are in [docs/PLAN.md](docs/PLAN.md).
