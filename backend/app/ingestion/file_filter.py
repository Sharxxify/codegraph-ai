"""File filtering: language detection, exclusion rules, size limits."""
from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
from typing import Generator, NamedTuple

from app.core.config import settings

logger = logging.getLogger(__name__)

# Supported languages and their file extensions
LANGUAGE_EXTENSIONS: dict[str, str] = {
    ".py": "python",
    ".pyw": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
}

# Directories to always exclude
EXCLUDED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "venv",
        ".venv",
        "env",
        ".env",
        "dist",
        "build",
        ".build",
        "out",
        "coverage",
        ".coverage",
        "htmlcov",
        ".eggs",
        "*.egg-info",
        "site-packages",
        ".tox",
        ".nox",
        ".idea",
        ".vscode",
        "__mocks__",
    }
)

# File patterns to exclude (fnmatch-style, basename)
EXCLUDED_FILE_PATTERNS: tuple[str, ...] = (
    "*.min.js",
    "*.min.css",
    "*.bundle.js",
    "*.generated.*",
    "*.pb.go",
    "*.pb.py",
    "*_pb2.py",
    "*.lock",
    "package-lock.json",
    "yarn.lock",
    "poetry.lock",
    "*.pyc",
    "*.pyo",
)


class SourceFile(NamedTuple):
    """Metadata about a source file eligible for indexing."""

    absolute_path: Path
    relative_path: str  # POSIX, relative to repo root
    language: str
    size_bytes: int


def content_hash(path: Path) -> str:
    """Return the SHA-256 hex digest of a file's content."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_excluded_dir(name: str) -> bool:
    return name in EXCLUDED_DIRS or name.startswith(".")


def _is_excluded_file(name: str) -> bool:
    import fnmatch

    for pat in EXCLUDED_FILE_PATTERNS:
        if fnmatch.fnmatch(name, pat):
            return True
    return False


def _is_binary_file(path: Path) -> bool:
    """Return True if the file appears to be binary (contains null bytes in header)."""
    try:
        with open(path, "rb") as f:
            chunk = f.read(4096)
        return b"\x00" in chunk
    except OSError:
        return True


def _load_gitignore_patterns(repo_root: Path) -> list[str]:
    """Load gitignore patterns from .gitignore at repo_root."""
    gitignore = repo_root / ".gitignore"
    patterns: list[str] = []
    if gitignore.is_file():
        try:
            for line in gitignore.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and not line.startswith("!"):
                    patterns.append(line)
        except Exception:
            pass
    return patterns


def _matches_gitignore(rel_posix: str, name: str, is_dir: bool, patterns: list[str]) -> bool:
    """Evaluate simple .gitignore patterns against a relative POSIX path."""
    import fnmatch

    for raw_pat in patterns:
        pat = raw_pat.strip()
        dir_only = pat.endswith("/")
        if dir_only:
            if not is_dir:
                continue
            pat = pat.rstrip("/")

        anchored = pat.startswith("/")
        if anchored:
            pat = pat.lstrip("/")

        if anchored or "/" in pat:
            # Match against full relative path or prefix for directories
            if fnmatch.fnmatch(rel_posix, pat):
                return True
            if is_dir and fnmatch.fnmatch(rel_posix.rstrip("/"), pat):
                return True
        else:
            # Match basename or any path segment
            if fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(rel_posix, pat):
                return True
    return False


def iter_source_files(
    repo_root: Path,
    max_file_bytes: int | None = None,
    max_repo_bytes: int | None = None,
) -> Generator[SourceFile, None, None]:
    """
    Recursively iterate over indexable source files in a repository.

    Yields SourceFile for each file that:
    - Is in a supported language
    - Is not in an excluded directory
    - Is not excluded by name pattern or .gitignore
    - Is not binary
    - Does not exceed per-file or total repository size limits
    - Is a regular file (not a symlink leading outside the repo)
    """
    if max_file_bytes is None:
        max_file_bytes = settings.max_file_size_bytes
    if max_repo_bytes is None:
        max_repo_bytes = settings.max_repo_size_bytes

    repo_root = repo_root.resolve()
    gitignore_patterns = _load_gitignore_patterns(repo_root)
    cumulative_bytes = 0

    for dirpath, dirnames, filenames in os.walk(repo_root):
        dir_path = Path(dirpath)
        try:
            dir_rel = dir_path.resolve().relative_to(repo_root).as_posix()
        except ValueError:
            dirnames[:] = []
            continue

        # Prune excluded and gitignored directories in-place
        kept_dirs: list[str] = []
        for d in dirnames:
            if _is_excluded_dir(d) or d.startswith("."):
                continue
            d_rel = d if dir_rel == "." else f"{dir_rel}/{d}"
            if gitignore_patterns and _matches_gitignore(d_rel, d, is_dir=True, patterns=gitignore_patterns):
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for filename in filenames:
            if _is_excluded_file(filename):
                continue

            ext = Path(filename).suffix.lower()
            language = LANGUAGE_EXTENSIONS.get(ext)
            if language is None:
                continue

            file_path = dir_path / filename

            # Skip symlinks (security: prevent following out of repo)
            if file_path.is_symlink():
                logger.debug("Skipping symlink: %s", file_path)
                continue

            # Ensure resolved path is inside repo_root
            try:
                resolved_file = file_path.resolve()
                rel = resolved_file.relative_to(repo_root).as_posix()
            except ValueError:
                logger.warning("Skipping file outside repo root: %s", file_path)
                continue

            if gitignore_patterns and _matches_gitignore(rel, filename, is_dir=False, patterns=gitignore_patterns):
                continue

            size = resolved_file.stat().st_size
            if size > max_file_bytes:
                logger.debug(
                    "Skipping large file (%d bytes > %d): %s",
                    size,
                    max_file_bytes,
                    file_path,
                )
                continue

            if size == 0:
                continue

            if _is_binary_file(resolved_file):
                logger.debug("Skipping binary file: %s", file_path)
                continue

            cumulative_bytes += size
            if cumulative_bytes > max_repo_bytes:
                raise RuntimeError(
                    f"Repository source size exceeds configured limit of {settings.max_repo_size_mb}MB."
                )

            yield SourceFile(
                absolute_path=file_path,
                relative_path=rel,
                language=language,
                size_bytes=size,
            )


def detect_languages(repo_root: Path) -> list[str]:
    """Return sorted list of languages detected in a repository."""
    langs: set[str] = set()
    for sf in iter_source_files(repo_root):
        langs.add(sf.language)
    return sorted(langs)
