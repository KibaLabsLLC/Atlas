from __future__ import annotations

import os
import urllib.request
from pathlib import Path

USER_AGENT = "Atlas/1.0 (Flatpak store for Linux)"


def cache_dir(name: str) -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    if base:
        root = Path(base)
    else:
        root = Path.home() / ".cache"
    directory = root / "atlas" / name
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def download(url: str, destination: Path, timeout: float = 25.0) -> Path:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    temporary = destination.with_suffix(destination.suffix + ".part")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        temporary.write_bytes(response.read())
    temporary.replace(destination)
    return destination


def fetch_json(url: str, timeout: float = 20.0) -> dict:
    import json

    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))
