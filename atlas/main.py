from __future__ import annotations

import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, Gio, Gtk

from . import APP_ID
from .window import AtlasWindow

CSS_PATH = Path(__file__).with_name("style.css")


class AtlasApplication(Adw.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        self.connect("startup", self._on_startup)

    def _on_startup(self, _application) -> None:
        style_manager = Adw.StyleManager.get_default()
        style_manager.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
        display = Gdk.Display.get_default()
        if display is not None:
            provider = Gtk.CssProvider()
            provider.load_from_path(str(CSS_PATH))
            Gtk.StyleContext.add_provider_for_display(
                display,
                provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
            theme = Gtk.IconTheme.get_for_display(display)
            source_icons = Path(__file__).resolve().parent.parent / "data" / "icons"
            if source_icons.exists():
                theme.add_search_path(str(source_icons))
        Gtk.Window.set_default_icon_name(APP_ID)

    def do_activate(self) -> None:
        window = self.props.active_window
        if window is None:
            window = AtlasWindow(self)
        window.present()


def main() -> int:
    application = AtlasApplication()
    return application.run(sys.argv)
