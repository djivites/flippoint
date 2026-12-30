"""Compare AI models on the demo issues: how many attempts until the proof gate accepts a test?

python scripts/compare_models.py openai/gpt-oss-120b openai/gpt-oss-20b
"""

import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

from backend.services.ai import AI, AIError
from backend.storage.cache import Cache
from backend.investigation import find_test
from backend.models import Case
from backend.storage.project import read_files

CASES = [ROOT / "demo" / "invoice" / "case.json", ROOT / "demo" / "totals" / "case.json"]


def try_model(model: str) -> list[str]:
    lines = []
    for path in CASES:
        case = Case.model_validate_json(path.read_text(encoding="utf-8"))
        project = path.parent / case.project
        files = read_files(project)
        started = time.monotonic()
        try:
            ai = AI(Cache(), model=model)
            with tempfile.TemporaryDirectory() as folder:
                facts = ai.read_issue(case.issue, case.report)
                search = find_test(case, project, Path(folder) / "test_issue.py", facts, files, ai)
            result = f"{'accepted' if search.confirmed else 'NOT ACCEPTED'} after {len(search.attempts)}"
            rejected = [a.reason for a in search.attempts if not a.accepted]
        except AIError as error:
            result, rejected = f"failed: {str(error)[:200]}", []
        lines.append(f"{model:<24} {path.parent.name:<8} {result} ({time.monotonic() - started:.0f}s)")
        lines += [f"    rejected: {reason[:200]}" for reason in rejected]
    return lines


def main() -> None:
    load_dotenv(ROOT / ".env")
    with ThreadPoolExecutor() as pool:
        for lines in pool.map(try_model, sys.argv[1:]):
            print("\n".join(lines))


if __name__ == "__main__":
    main()
