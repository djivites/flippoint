"""Capture a bug for FlipPoint. One file, standard library only.

Run it with the same Python environment as the failing app:

    python flippoint_capture.py -- python invoice.py

Nothing is sent anywhere. It shows everything first, and saves a file only if you type yes.
"""

import getpass
import json
import locale
import os
import platform
import re
import subprocess
import sys
from datetime import datetime
from importlib import metadata
from pathlib import Path

OUTPUT_FILE = "flippoint-report.json"
MAX_LINES = 200
TIMEOUT = 600
# Not part of the app, or impossible to install on Linux where the tests run.
SKIP_PACKAGES = {"pip", "wheel", "pywin32", "pywin32-ctypes", "pywinpty", "wmi", "pyobjc-core"}
# Old names that current Linux images no longer include.
OLD_ZONES = {
    "Asia/Calcutta": "Asia/Kolkata", "Asia/Katmandu": "Asia/Kathmandu", "Asia/Saigon": "Asia/Ho_Chi_Minh",
    "Asia/Rangoon": "Asia/Yangon", "Asia/Dacca": "Asia/Dhaka", "Europe/Kiev": "Europe/Kyiv",
    "US/Eastern": "America/New_York", "US/Central": "America/Chicago", "US/Mountain": "America/Denver",
    "US/Pacific": "America/Los_Angeles", "GMT": "UTC", "Etc/UTC": "UTC", "Etc/GMT": "UTC", "Z": "UTC",
}
WINDOWS_ZONES = {
    "UTC": "UTC", "GMT Standard Time": "Europe/London", "W. Europe Standard Time": "Europe/Berlin",
    "Romance Standard Time": "Europe/Paris", "Central Europe Standard Time": "Europe/Budapest",
    "FLE Standard Time": "Europe/Kyiv", "Russian Standard Time": "Europe/Moscow",
    "Eastern Standard Time": "America/New_York", "Central Standard Time": "America/Chicago",
    "Mountain Standard Time": "America/Denver", "Pacific Standard Time": "America/Los_Angeles",
    "E. South America Standard Time": "America/Sao_Paulo", "Arabian Standard Time": "Asia/Dubai",
    "Pakistan Standard Time": "Asia/Karachi", "India Standard Time": "Asia/Kolkata",
    "Nepal Standard Time": "Asia/Kathmandu", "Bangladesh Standard Time": "Asia/Dhaka",
    "SE Asia Standard Time": "Asia/Bangkok", "China Standard Time": "Asia/Shanghai",
    "Singapore Standard Time": "Asia/Singapore", "Tokyo Standard Time": "Asia/Tokyo",
    "Korea Standard Time": "Asia/Seoul", "AUS Eastern Standard Time": "Australia/Sydney",
    "New Zealand Standard Time": "Pacific/Auckland",
}
SECRETS = [
    # Named values, such as API_KEY=... or "password": "..."
    (re.compile(r"""(?ix)([\w-]*(?:api[_-]?key|access[_-]?key|token|secret|passw(?:or)?d|pwd|credential)[\w-]*
                    ["']?\s*[=:]\s*["']?)([^\s"',;]+)"""), r"\1[removed]"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 [removed]"),
    (re.compile(r"(?i)((?:--?(?:password|token|secret|api-?key))[ =])\S+"), r"\1[removed]"),
    (re.compile(r"(\w+://)[^/\s:@]+:[^/\s@]+@"), r"\1[removed]@"),
    (re.compile(r"\b(?:sk|pk|rk|xai|tvly|gsk|ghp|gho|ghs|github_pat|glpat|xox[abps]|AKIA|AIza)[-_A-Za-z0-9]{12,}"),
     "[removed]"),
    (re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]*"), "[removed]"),
    (re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"), "[email]"),
    # Long random text with both letters and digits.
    (re.compile(r"\b(?=[A-Za-z0-9+/_-]*\d)(?=[A-Za-z0-9+/_-]*[A-Za-z])[A-Za-z0-9+_-]{40,}\b"), "[removed]"),
]


def clean(text, home=None, user=None):
    """Remove the home folder, the user name and text that looks like a key."""
    home = str(Path.home()) if home is None else home
    if user is None:
        try:
            user = getpass.getuser()
        except Exception:
            user = ""
    for path in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
        if len(path) > 3:
            text = re.sub(re.escape(path), "~", text, flags=re.IGNORECASE)
    for pattern, replacement in SECRETS:
        text = pattern.sub(replacement, text)
    if len(user) > 1:
        text = re.sub(r"(?<![A-Za-z0-9])" + re.escape(user) + r"(?![A-Za-z0-9])", "[user]", text,
                      flags=re.IGNORECASE)
    return text


def offset_zone(seconds):
    """A fixed offset in the form Linux expects. The second sign is reversed on purpose."""
    minutes = int(round(seconds / 60.0))
    hours, rest = divmod(abs(minutes), 60)
    sign, reverse = ("-", "") if minutes < 0 else ("+", "-")
    name = "%s%02d%s" % (sign, hours, "%02d" % rest if rest else "")
    return "<%s>%s%d%s" % (name, reverse, hours, ":%02d" % rest if rest else "")


def find_timezone():
    """The timezone name if it can be found, otherwise the current offset."""
    name = os.environ.get("TZ", "").lstrip(":")
    if name and not re.fullmatch(r"UTC|GMT|Z|[A-Za-z_]+/[A-Za-z0-9_+/-]+", name):
        name = ""  # A custom rule. Use the offset it produced.
    elif not name and os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SYSTEM\CurrentControlSet\Control\TimeZoneInformation") as key:
                name = WINDOWS_ZONES.get(winreg.QueryValueEx(key, "TimeZoneKeyName")[0].split("\0")[0], "")
        except OSError:
            name = ""
    elif not name:
        target = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in target:
            name = target.split("zoneinfo/", 1)[1]
            name = re.sub(r"^(posix|right)/", "", name)
        else:
            try:
                name = Path("/etc/timezone").read_text().strip()
            except OSError:
                name = ""
    if name:
        return OLD_ZONES.get(name, name)
    return offset_zone(datetime.now().astimezone().utcoffset().total_seconds())


def find_packages():
    """Installed packages, and the ones that cannot be rebuilt from PyPI."""
    packages, skipped = {}, []
    for item in metadata.distributions():
        name = item.metadata["Name"]
        if not name:
            continue
        name = re.sub(r"[-_.]+", "-", name).lower()
        if name in ("pip", "wheel"):
            continue
        # direct_url.json marks packages installed from a folder or a repository.
        if name in SKIP_PACKAGES or name.startswith("pyobjc-") or item.read_text("direct_url.json"):
            skipped.append("%s %s" % (name, item.version))
        elif name not in packages:  # The first one found is the one Python imports.
            packages[name] = item.version
    return dict(sorted(packages.items())), sorted(set(skipped))


def run_command(command):
    """Run the app and return its output and exit code."""
    command = list(command)
    if re.fullmatch(r"(python(\d(\.\d+)?)?|py)(\.exe)?", command[0].lower()):
        command[0] = sys.executable  # The package list below describes this Python.
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    try:
        done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              stdin=subprocess.DEVNULL, timeout=TIMEOUT, env=env)
        output, code = done.stdout, done.returncode
    except subprocess.TimeoutExpired as error:
        output, code = (error.stdout or b"") + b"\n[stopped: it ran too long]", None
    except OSError as error:
        raise SystemExit("Could not run %s: %s" % (command[0], error))
    lines = output.decode("utf-8", "replace").replace("\r\n", "\n").rstrip("\n").split("\n")
    return "\n".join(lines[-MAX_LINES:]), code


def build_report(command, ask=input):
    captured_at = datetime.now().astimezone().isoformat(timespec="seconds")
    output, code = run_command(command)
    print("\nYour command printed:\n%s\n" % (output or "[nothing]"))
    lines = [line for line in output.split("\n") if line.strip()]
    last = lines[-1].strip() if lines else ""
    expected = ask("What did you expect? ").strip()
    actual = ask("What did you get instead? [%s] " % last[:80]).strip() or last
    packages, skipped = find_packages()
    return {
        "command": clean(subprocess.list2cmdline(command)),
        "expected": clean(expected),
        "actual": clean(actual),
        "output": clean(output),
        "exit_code": code,
        "captured_at": captured_at,
        "os": "%s %s" % (platform.system(), platform.release()),
        "locale": ".".join(part for part in locale.getlocale() if part),
        "skipped_packages": skipped,
        "setup": {
            "python": "%d.%d" % sys.version_info[:2],
            "packages": packages,
            "tz": find_timezone(),
        },
    }


def main(arguments=None, ask=input):
    arguments = sys.argv[1:] if arguments is None else arguments
    if arguments[:1] == ["--"]:
        arguments = arguments[1:]
    if not arguments or arguments[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if arguments else 2
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    try:
        text = json.dumps(build_report(arguments, ask), indent=2, ensure_ascii=False)
        print("\nThis is everything the report will contain:\n\n%s\n" % text)
        print("Check it for private information. Automatic removal can miss things.")
        print("The maintainer's FlipPoint sends this report, except the setup part, to an AI service.")
        print("It also sends package names and versions to the AI service and to a search service.")
        if os.path.exists(OUTPUT_FILE):
            print("This will replace the existing %s." % OUTPUT_FILE)
        answer = ask("Save it to %s? Type yes to save: " % OUTPUT_FILE).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\nNothing was saved.")
        return 1
    if answer != "yes":
        print("Nothing was saved.")
        return 1
    Path(OUTPUT_FILE).write_text(text + "\n", encoding="utf-8")
    print("Saved %s. Attach it to your issue." % os.path.abspath(OUTPUT_FILE))
    return 0


if __name__ == "__main__":
    sys.exit(main())
