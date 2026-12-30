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

