from __future__ import annotations

import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")

from gi.repository import GLib, Gtk

from .net import cache_dir, download

ICON_URL = "https://dl.flathub.org/repo/appstream/x86_64/icons/128x128/{app_id}.png"
SIZES = ("512x512", "256x256", "128x128", "64x64", "scalable")
EXTENSIONS = ("png", "svg")
FALLBACK_ICON = "application-x-executable-symbolic"


class IconLoader:
    def __init__(self) -> None:
        self.directory = cache_dir("icons")
        self._paths: dict[str, Path] = {}
        self._downloading: set[str] = set()
        self._failed: set[str] = set()

    def find_local(self, app_id: str) -> Path | None:
        known = self._paths.get(app_id)
        if known is not None and known.exists():
            return known
        search_roots = (
            Path.home() / ".local" / "share" / "flatpak" / "exports" / "share" / "icons",
            Path("/var/lib/flatpak/exports/share/icons"),
        )
        for root in search_roots:
            for size in SIZES:
                for extension in EXTENSIONS:
                    candidate = root / "hicolor" / size / "apps" / f"{app_id}.{extension}"
                    if candidate.exists():
                        self._paths[app_id] = candidate
                        return candidate
        cached = self.directory / f"{app_id}.png"
        if cached.exists():
            self._paths[app_id] = cached
            return cached
        return None

    def load(self, image: Gtk.Image, app_id: str, pixel_size: int = 48) -> None:
        image.set_pixel_size(pixel_size)
        path = self.find_local(app_id)
        if path is not None:
            image.set_from_file(str(path))
            return
        image.set_from_icon_name(FALLBACK_ICON)
        self._start_download(image, app_id, pixel_size)

    def _start_download(self, image: Gtk.Image, app_id: str, pixel_size: int) -> None:
        if app_id in self._downloading or app_id in self._failed:
            return
        self._downloading.add(app_id)

        def worker() -> None:
            destination = self.directory / f"{app_id}.png"
            try:
                download(ICON_URL.format(app_id=app_id), destination, timeout=20)
            except (OSError, ValueError):
                self._failed.add(app_id)
            else:
                self._paths[app_id] = destination
            finally:
                self._downloading.discard(app_id)
            GLib.idle_add(self._apply, image, app_id, pixel_size)

        threading.Thread(target=worker, daemon=True).start()

    def _apply(self, image: Gtk.Image, app_id: str, pixel_size: int) -> bool:
        path = self._paths.get(app_id)
        if path is not None and path.exists():
            try:
                image.set_from_file(str(path))
                image.set_pixel_size(pixel_size)
            except GLib.Error:
                return False
        return False
