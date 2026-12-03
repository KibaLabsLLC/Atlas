from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

from .net import cache_dir, fetch_json

API_URL = "https://flathub.org/api/v2/appstream/{app_id}"
CACHE_TTL = 60 * 60 * 6

BLOCK_TAGS = {
    "p",
    "div",
    "br",
    "li",
    "ul",
    "ol",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "section",
    "tr",
    "table",
}


@dataclass(frozen=True)
class AppMetadata:
    app_id: str
    summary: str
    developer: str
    description: str
    version: str
    release_notes: str
    license: str
    verified: bool
    screenshots: tuple[str, ...]
    homepage: str


class _HtmlText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in BLOCK_TAGS:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("- ")

    def handle_endtag(self, tag: str) -> None:
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def html_to_text(value: str) -> str:
    if not value:
        return ""
    parser = _HtmlText()
    parser.feed(value)
    text = "".join(parser.parts)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _pick_screenshot(shot: dict) -> str | None:
    sizes = [size for size in shot.get("sizes", []) if size.get("src")]
    if not sizes:
        return None

    def score(size: dict) -> tuple[int, int]:
        try:
            width = int(size.get("width") or 0)
        except (TypeError, ValueError):
            width = 0
        scale_penalty = 0 if size.get("scale") == "1x" else 1
        return (scale_penalty, abs(width - 1200))

    return min(sizes, key=score)["src"]


def parse_metadata(app_id: str, payload: dict) -> AppMetadata:
    releases = payload.get("releases") or []
    latest = releases[0] if releases else {}
    metadata = payload.get("metadata") or {}
    urls = payload.get("urls") or {}
    homepage = urls.get("homepage")
    if not isinstance(homepage, str) or not homepage:
        homepage = f"https://flathub.org/apps/{app_id}"
    screenshots = []
    for shot in payload.get("screenshots") or []:
        source = _pick_screenshot(shot)
        if source:
            screenshots.append(source)
    return AppMetadata(
        app_id=app_id,
        summary=(payload.get("summary") or "").strip(),
        developer=(payload.get("developer_name") or "").strip(),
        description=html_to_text(payload.get("description") or ""),
        version=str(latest.get("version") or "").strip(),
        release_notes=html_to_text(latest.get("description") or ""),
        license=(payload.get("project_license") or "").strip(),
        verified=bool(metadata.get("flathub::verification::verified")),
        screenshots=tuple(screenshots[:4]),
        homepage=homepage,
    )


def _cache_file(app_id: str) -> Path:
    return cache_dir("metadata") / f"{app_id}.json"


def _read_cache(app_id: str) -> tuple[AppMetadata | None, float]:
    path = _cache_file(app_id)
    if not path.exists():
        return None, 0.0
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
        meta = parse_metadata(app_id, stored["payload"])
        return meta, float(stored.get("fetched_at", 0))
    except (OSError, ValueError, KeyError):
        return None, 0.0


def _write_cache(app_id: str, payload: dict) -> None:
    path = _cache_file(app_id)
    try:
        path.write_text(
            json.dumps({"fetched_at": time.time(), "payload": payload}),
            encoding="utf-8",
        )
    except OSError:
        return


def fetch_metadata(app_id: str) -> AppMetadata:
    cached, fetched_at = _read_cache(app_id)
    if cached is not None and time.time() - fetched_at < CACHE_TTL:
        return cached
    payload = fetch_json(API_URL.format(app_id=app_id))
    _write_cache(app_id, payload)
    return parse_metadata(app_id, payload)
