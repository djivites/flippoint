"""Read the project under investigation."""

import ast
import io
import re
import tokenize
from pathlib import Path

DOCS = {".md", ".rst", ".txt"}
MAX_CHARS = 20_000
SKIP = {".venv", "venv", "node_modules", "build", "dist", "site-packages"}


def read_files(project: Path) -> dict[str, str]:
    """Documentation first, then code, up to a size limit. Tests are left out."""
    found = []
    for path in Path(project).rglob("*"):
        relative = path.relative_to(project)
        if any(part in SKIP or part.startswith(".") for part in relative.parts):
            continue
        if path.is_symlink() or not path.is_file() or path.suffix not in DOCS | {".py"}:
            continue
        if path.name.startswith("test_") or path.name.endswith("_test.py") or path.name == "conftest.py":
            continue
        found.append((path.suffix == ".py", len(relative.parts), relative.as_posix(), path))
    files, used = {}, 0
    for _, _, name, path in sorted(found):
        text = path.read_text(encoding="utf-8", errors="replace")
        if used + len(text) <= MAX_CHARS:
            files[name] = text
            used += len(text)
    return files


def modules(files: dict[str, str]) -> set[str]:
    """Top-level names a test can import."""
    names = {name.split("/")[0].removesuffix(".py") for name in files if name.endswith(".py")}
    if "src" in names:
        names |= {n.split("/")[1].removesuffix(".py") for n in files
                  if n.startswith("src/") and n.endswith(".py")}
    return names - {"src"}


def imported(files: dict[str, str]) -> set[str]:
    """Top-level modules the project imports."""
    names = set()
    for name, text in files.items():
        if not name.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names.add(node.module.split(".")[0])
    return names


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _documentation(name: str, text: str) -> str:
    """A document's text, or the docstrings and comments of a Python file."""
    if not name.endswith(".py"):
        return text
    parts = []
    try:
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                parts.append(ast.get_docstring(node) or "")
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type == tokenize.COMMENT:
                parts.append(token.string.lstrip("# "))
    except (SyntaxError, ValueError, tokenize.TokenError):
        pass
    return "\n".join(parts)


def find_quote(quote: str, files: dict[str, str]) -> str:
    """Return "documentation", "code" or "" for where the quote really appears."""
    wanted = flat(quote)
    if len(wanted) < 10:
        return ""
    if any(wanted in flat(_documentation(name, text)) for name, text in files.items()):
        return "documentation"
    return "code" if any(wanted in flat(text) for text in files.values()) else ""
