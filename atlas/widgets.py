from __future__ import annotations

import hashlib
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Gdk, GLib, Gtk, Pango

from .catalog import CatalogApp, category_label
from .icons import IconLoader
from .net import cache_dir, download


class IconTile(Gtk.Box):
    def __init__(self, icons: IconLoader, app_id: str, size: int = 56) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.set_size_request(size, size)
        self.set_valign(Gtk.Align.CENTER)
        self.add_css_class("icon-tile")
        self.image = Gtk.Image()
        self.image.set_halign(Gtk.Align.CENTER)
        self.image.set_valign(Gtk.Align.CENTER)
        self.append(self.image)
        icons.load(self.image, app_id, max(20, int(size * 0.6)))


class AppCard(Gtk.Overlay):
    def __init__(
        self,
        app: CatalogApp,
        installed: bool,
        icons: IconLoader,
        on_open,
        on_install,
    ) -> None:
        super().__init__()
        self.set_size_request(224, -1)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top.append(IconTile(icons, app.app_id, 54))
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        top.append(spacer)
        reserve = Gtk.Box()
        reserve.set_size_request(34, 34)
        top.append(reserve)
        content.append(top)

        name = Gtk.Label(label=app.name)
        name.set_xalign(0)
        name.set_ellipsize(Pango.EllipsizeMode.END)
        name.add_css_class("app-name")
        content.append(name)

        developer = Gtk.Label(label=app.developer)
        developer.set_xalign(0)
        developer.set_ellipsize(Pango.EllipsizeMode.END)
        developer.add_css_class("app-developer")
        content.append(developer)

        summary = Gtk.Label(label=app.summary)
        summary.set_xalign(0)
        summary.set_wrap(True)
        summary.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        summary.set_lines(2)
        summary.set_width_chars(20)
        summary.set_max_width_chars(24)
        summary.set_ellipsize(Pango.EllipsizeMode.END)
        summary.set_valign(Gtk.Align.START)
        summary.add_css_class("app-summary")
        content.append(summary)

        filler = Gtk.Box()
        filler.set_vexpand(True)
        content.append(filler)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        footer.add_css_class("app-card-footer")
        category = Gtk.Label(label=category_label(app.category))
        category.add_css_class("app-category")
        footer.append(category)
        footer_spacer = Gtk.Box()
        footer_spacer.set_hexpand(True)
        footer.append(footer_spacer)
        if installed:
            installed_chip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            installed_chip.add_css_class("installed-chip")
            check = Gtk.Image.new_from_icon_name("object-select-symbolic")
            check.set_pixel_size(11)
            installed_chip.append(check)
            installed_chip.append(Gtk.Label(label="Installed"))
            footer.append(installed_chip)
        content.append(footer)

        open_button = Gtk.Button()
        open_button.set_has_frame(False)
        open_button.add_css_class("app-card-button")
        open_button.set_child(content)
        open_button.set_tooltip_text(f"View {app.name}")
        open_button.connect("clicked", lambda *_args: on_open())
        self.set_child(open_button)

        toggle = Gtk.Button()
        toggle.set_size_request(32, 32)
        toggle.set_halign(Gtk.Align.END)
        toggle.set_valign(Gtk.Align.START)
        toggle.set_margin_top(12)
        toggle.set_margin_end(12)
        toggle.add_css_class("install-toggle")
        if installed:
            icon = Gtk.Image.new_from_icon_name("object-select-symbolic")
            icon.set_pixel_size(15)
            toggle.set_child(icon)
            toggle.add_css_class("installed")
            toggle.set_sensitive(False)
            toggle.set_tooltip_text("Installed")
        else:
            icon = Gtk.Image.new_from_icon_name("list-add-symbolic")
            icon.set_pixel_size(15)
            toggle.set_child(icon)
            toggle.set_tooltip_text(f"Install {app.name}")
            toggle.connect("clicked", lambda *_args: on_install())
        self.add_overlay(toggle)


class RemoteImage(Gtk.Overlay):
    def __init__(self, url: str, width: int = 420, height: int = 236) -> None:
        super().__init__()
        self.set_size_request(width, height)
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self.add_css_class("screenshot")
        self.picture = Gtk.Picture()
        self.picture.set_content_fit(Gtk.ContentFit.COVER)
        self.picture.set_can_shrink(True)
        self.picture.set_hexpand(True)
        self.picture.set_vexpand(True)
        self.set_child(self.picture)
        self.spinner = Gtk.Spinner()
        self.spinner.set_halign(Gtk.Align.CENTER)
        self.spinner.set_valign(Gtk.Align.CENTER)
        self.spinner.start()
        self.add_overlay(self.spinner)

        suffix = Path(url.split("?")[0]).suffix
        if suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            suffix = ".img"
        digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
        destination = cache_dir("screenshots") / f"{digest}{suffix}"
        if destination.exists():
            self._display(destination)
            return
        threading.Thread(
            target=self._download, args=(url, destination), daemon=True
        ).start()

    def _download(self, url: str, destination: Path) -> None:
        try:
            download(url, destination)
        except (OSError, ValueError):
            GLib.idle_add(self._failed)
        else:
            GLib.idle_add(self._display, destination)

    def _display(self, path: Path) -> bool:
        try:
            texture = Gdk.Texture.new_from_filename(str(path))
        except GLib.Error:
            self._failed()
            return False
        self.picture.set_paintable(texture)
        self.spinner.stop()
        self.spinner.set_visible(False)
        return False

    def _failed(self) -> bool:
        self.spinner.stop()
        self.spinner.set_visible(False)
        return False


def pill_button(
    label: str,
    icon_name: str | None = None,
    style: str = "tonal",
) -> Gtk.Button:
    button = Gtk.Button()
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
    if icon_name:
        image = Gtk.Image.new_from_icon_name(icon_name)
        image.set_pixel_size(16)
        box.append(image)
    box.append(Gtk.Label(label=label))
    button.set_child(box)
    button.add_css_class("pill")
    button.add_css_class(f"{style}-pill")
    return button


def icon_button(icon_name: str, tooltip: str, style: str = "flat") -> Gtk.Button:
    button = Gtk.Button()
    image = Gtk.Image.new_from_icon_name(icon_name)
    image.set_pixel_size(16)
    button.set_child(image)
    button.set_tooltip_text(tooltip)
    button.add_css_class(style)
    return button
