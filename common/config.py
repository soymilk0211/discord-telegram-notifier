"""Environment configuration helpers."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv


def load_env(dotenv_path: str | Path | None = None) -> None:
    """Load environment variables from a .env file if present."""
    load_dotenv(dotenv_path=dotenv_path, override=False)


def parse_int_set(raw: str | None) -> frozenset[int]:
    """Parse a comma-separated string of integer IDs into a frozenset."""
    if not raw:
        return frozenset()
    result: set[int] = set()
    for part in raw.split(","):
        item = part.strip()
        if not item:
            continue
        try:
            result.add(int(item))
        except ValueError as exc:
            raise ValueError(f"Invalid integer ID in list: {item!r}") from exc
    return frozenset(result)


def get_env(name: str, default: str = "") -> str:
    """Return a stripped environment variable value or default."""
    return os.environ.get(name, default).strip()
