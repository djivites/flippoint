"""Is this laptop ready to run FlipPoint?

Run: .venv/Scripts/python scripts/check_setup.py   (Windows)
     .venv/bin/python scripts/check_setup.py       (Linux, macOS)
"""

import importlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "python:3.12-slim"
MODULES = ["pydantic", "dotenv", "openai", "tavily", "fastapi", "uvicorn", "pytest"]
KEYS = ["AI_API_KEY", "AI_BASE_URL", "AI_MODEL", "TAVILY_API_KEY"]


def check_packages() -> tuple[bool, str]:
    missing = []
    for name in MODULES:
        try:
            importlib.import_module(name)
        except ImportError:
            missing.append(name)
    return not missing, f"missing: {', '.join(missing)}" if missing else "all import"


def check_container() -> tuple[bool, str]:
    command = [
        "docker", "run", "--rm", "-e", "TZ=Asia/Kolkata", IMAGE,
        "python", "-c", "import time; print(time.strftime('%Z'))",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        return False, "docker command not found"
    except subprocess.TimeoutExpired:
        return False, f"timed out after 60 seconds; run `docker pull {IMAGE}` first"
    if result.returncode != 0:
        return False, result.stderr.strip()[-300:]
    zone = result.stdout.strip()
    return zone == "IST", f"container timezone is {zone}"


def check_keys() -> tuple[bool, str]:
    try:
        from dotenv import dotenv_values
    except ImportError:
        return False, "python-dotenv is not installed"
    values = dotenv_values(ROOT / ".env")
    empty = [key for key in KEYS if not values.get(key)]
    return not empty, f"empty in .env: {', '.join(empty)}" if empty else "all filled in"


def check_page() -> tuple[bool, str]:
    if (ROOT / "web" / "out" / "index.html").is_file():
        return True, "built"
    return False, "not built; run `npm --prefix web ci` and `npm --prefix web run build`"


def main() -> int:
    ready = True
    # Hand-written tests work without keys, and the command line works without the page.
    for name, check, required in [
        ("Python packages", check_packages, True),
        ("Docker container", check_container, True),
        ("API keys", check_keys, False),
        ("Web page", check_page, False),
    ]:
        ok, detail = check()
        label = "OK  " if ok else ("FAIL" if required else "TODO")
        print(f"{label} {name}: {detail}")
        ready = ready and (ok or not required)
    print("Ready." if ready else "Not ready yet.")
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
