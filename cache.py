"""Save every AI and search response, so a repeated request uses no credits."""

import hashlib
import json
from collections.abc import Callable
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / ".cache"


class Cache:
    def __init__(self, folder: Path = FOLDER):
        self.folder = Path(folder)
        self.calls = 0  # Requests that were really sent.

    def get(self, request: dict, send: Callable[[], object]) -> object:
        """Return the saved response, or send the request and save what comes back.

        `request` must describe everything that affects the answer, and never a key.
        Failed requests raise, so they are not saved.
        """
        text = json.dumps(request, sort_keys=True, ensure_ascii=False)
        path = self.folder / f"{hashlib.sha256(text.encode()).hexdigest()}.json"
        try:
            return json.loads(path.read_text(encoding="utf-8"))["response"]
        except (OSError, ValueError, KeyError):
            pass
        self.calls += 1
        response = send()
        self.folder.mkdir(parents=True, exist_ok=True)
        # Write then rename, so an interrupted save cannot leave half a file.
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({"request": request, "response": response}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        temporary.replace(path)
        return response
