"""Safe Git repository cloning."""
from __future__ import annotations

import logging
import re
import shutil
import subprocess
from pathlib import Path

from app.core.security import validate_git_url

logger = logging.getLogger(__name__)

# Maximum time to wait for git clone (seconds)
CLONE_TIMEOUT = 300


def clone_repository(url: str, dest: Path) -> Path:
    """
    Clone a public Git repository to ``dest``.

    Security:
    - URL validated before cloning (no file://, no private IPs, credentials stripped).
    - Uses subprocess argument list (no shell=True, no shell injection).
    - No credentials are persisted.
    - Single-branch shallow clone for speed.

    Returns the destination path.
    Raises RuntimeError on failure.
    """
    safe_url = validate_git_url(url)
    logger.info("Cloning repository from %s into %s", safe_url, dest)

    dest.mkdir(parents=True, exist_ok=True)

    cmd = [
        "git",
        "-c",
        "core.hooksPath=",
        "clone",
        "--depth=1",
        "--single-branch",
        "--no-tags",
        safe_url,
        str(dest),
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=CLONE_TIMEOUT,
            # Never use shell=True — prevents shell injection
            shell=False,
        )
    except subprocess.TimeoutExpired:
        shutil.rmtree(dest, ignore_errors=True)
        raise RuntimeError(f"Git clone timed out after {CLONE_TIMEOUT}s for URL: {safe_url}")
    except FileNotFoundError:
        raise RuntimeError("git binary not found. Please install Git.")
    except Exception as exc:
        shutil.rmtree(dest, ignore_errors=True)
        raise RuntimeError(f"Git clone failed: {exc}") from exc

    if result.returncode != 0:
        stderr = result.stderr[:500] if result.stderr else "(no stderr)"
        shutil.rmtree(dest, ignore_errors=True)
        raise RuntimeError(f"Git clone exited with code {result.returncode}: {stderr}")

    logger.info("Clone complete: %s", dest)
    return dest


def detect_default_branch(repo_dir: Path) -> str:
    """Return the default branch name (HEAD) of a cloned repository."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except Exception:
        pass
    return "main"


def get_git_file_hashes(repo_dir: Path) -> dict[str, str]:
    """Return a mapping of relative file path -> git object hash for change detection."""
    try:
        result = subprocess.run(
            ["git", "ls-files", "-s"],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            timeout=30,
            shell=False,
        )
        hashes: dict[str, str] = {}
        if result.returncode == 0:
            for line in result.stdout.splitlines():
                parts = line.split()
                if len(parts) >= 4:
                    obj_hash = parts[1]
                    path = parts[3]
                    hashes[path] = obj_hash
        return hashes
    except Exception:
        return {}


def update_repository(repo_dir: Path) -> bool:
    """
    Safely fetch latest remote HEAD for an existing shallow Git clone.

    Returns True if updated successfully, False if skipped/unavailable.
    """
    if not (repo_dir / ".git").exists():
        return False

    try:
        fetch = subprocess.run(
            ["git", "-c", "core.hooksPath=", "fetch", "--depth=1", "origin"],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            timeout=CLONE_TIMEOUT,
            shell=False,
        )
        if fetch.returncode != 0:
            logger.warning("git fetch skipped/failed in %s: %s", repo_dir, fetch.stderr[:200])
            return False

        reset = subprocess.run(
            ["git", "-c", "core.hooksPath=", "reset", "--hard", "FETCH_HEAD"],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            timeout=30,
            shell=False,
        )
        return reset.returncode == 0
    except Exception as exc:
        logger.warning("Git update failed in %s: %s", repo_dir, exc)
        return False
