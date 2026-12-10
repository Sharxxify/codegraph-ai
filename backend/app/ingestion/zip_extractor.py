"""Safe ZIP file extraction."""
from __future__ import annotations

import logging
import zipfile
from pathlib import Path

from app.core.security import validate_zip_member

logger = logging.getLogger(__name__)

# Maximum number of files in a ZIP archive
MAX_ZIP_MEMBERS = 100_000


def extract_zip(zip_path: Path, dest: Path) -> Path:
    """
    Extract a ZIP archive to ``dest`` safely.

    Security:
    - Validates all member paths to prevent path traversal.
    - Rejects absolute paths and '..' components.
    - Limits total extracted member count.

    Returns the extraction directory.
    Raises ValueError on path traversal or RuntimeError on other errors.
    """
    dest.mkdir(parents=True, exist_ok=True)

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            members = zf.infolist()

            if len(members) > MAX_ZIP_MEMBERS:
                raise RuntimeError(
                    f"ZIP archive contains {len(members)} members, which exceeds the limit of {MAX_ZIP_MEMBERS}."
                )

            for member in members:
                # Skip directories (they will be created implicitly)
                if member.filename.endswith("/"):
                    continue

                # Validate member path (raises ValueError on traversal)
                target_path = validate_zip_member(member.filename, dest)

                # Create parent directories
                target_path.parent.mkdir(parents=True, exist_ok=True)

                # Extract file content
                with zf.open(member) as src, open(target_path, "wb") as dst:
                    dst.write(src.read())

    except zipfile.BadZipFile as exc:
        raise RuntimeError(f"Invalid or corrupt ZIP archive: {exc}") from exc

    logger.info("Extracted ZIP to %s (%d members)", dest, len(members))
    return dest
