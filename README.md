# FlipPoint

FlipPoint turns a vague bug report into the switch that causes the bug, the value where it starts and a tested workaround.

## Setup

You need Python 3.12 or newer and Docker, with Docker running.

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.in
Copy-Item .env.example .env
docker pull python:3.12-slim
.venv\Scripts\python scripts\check_setup.py
```

Linux or macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.in
cp .env.example .env
docker pull python:3.12-slim
.venv/bin/python scripts/check_setup.py
```

The check should end with `Ready for phase 1.` Fill in the AI provider and Tavily values in `.env` before phase 2.

`requirements.txt` records the exact versions installed on the Windows development machine.

## Run the demos

With the virtual environment's Python:

```
python flippoint.py demo/invoice/case.json
python flippoint.py demo/totals/case.json
```

| Demo | Issue | Switch |
|---|---|---|
| `invoice` | Dates are wrong, please fix | timezone, starting at UTC+4:00 |
| `totals` | Large totals lose 1 after I updated | NumPy 1.26.4 -> 2.0.0, among 12 package changes |

For each one, the AI writes a test from the issue, the proof gate checks it, and containers prove the switch both ways. The accepted test and full results are saved in `results/`. The first run is slower because it builds the container images. AI and search replies are saved in `.cache/`, so repeat runs use no credits.

To see the proof gate reject a test that would hide the bug:

```
python flippoint.py demo/invoice/case.json --check-test demo/invoice/bad_test.py
```

`demo/invoice/case_hand_test.json` runs the timezone demo with a hand-written test and no AI.

## AI provider

FlipPoint works with any OpenAI-compatible service. Set `AI_API_KEY`, `AI_BASE_URL` and `AI_MODEL` in `.env`. To compare models on the demo issues:

```
python scripts/compare_models.py MODEL_1 MODEL_2
```

The issue, the captured report (without its setup), the project's source files and the package changes are sent to the AI provider. Package names, versions and the symptom are sent to Tavily.

## Tests

```
python -m pytest -m "not docker"   # logic only, about a second
python -m pytest -m docker         # real containers
```
