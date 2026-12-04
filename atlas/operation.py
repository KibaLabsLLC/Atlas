from __future__ import annotations

import re
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib, Gtk

from .icons import IconLoader
from .store import FlatpakError, FlatpakTask
from .widgets import IconTile, pill_button

VERBS = {
    "install": ("Installing", "installed", "install"),
    "update": ("Updating", "updated", "update"),
    "update-all": ("Updating", "updated", "update"),
    "remove": ("Removing", "removed", "remove"),
    "flathub": ("Connecting the app catalogue", "connected", "connect"),
}

PROGRESS_WORDS = {
    "install": "Installing",
    "update": "Updating",
    "update-all": "Updating",
    "remove": "Removing",
    "flathub": "Setting up the app catalogue",
}


class OperationDialog(Adw.Dialog):
    def __init__(
        self,
        task: FlatpakTask,
        action: str,
        subject: str,
        icons: IconLoader,
        app_id: str | None = None,
        on_finished=None,
        on_open=None,
    ) -> None:
        super().__init__()
        self.task = task
        self.action = action
        self.subject = subject
        self.on_finished = on_finished
        self.on_open = on_open
        self.finished = False
        self.cancelled = False
        self.line_count = 0
        self.set_content_width(500)
        self.set_content_height(370)
        self.set_can_close(False)

        self.working_verb, self.past_verb, self.infinitive = VERBS[action]
        self.title_text = self._title(False)
        self.done_text = self._title(True)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        root.set_margin_top(24)
        root.set_margin_bottom(22)
        root.set_margin_start(24)
        root.set_margin_end(24)
        self.set_child(root)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        if app_id:
            header.append(IconTile(icons, app_id, 52))
        else:
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            tile.set_size_request(52, 52)
            tile.set_valign(Gtk.Align.CENTER)
            tile.add_css_class("icon-tile")
            image = Gtk.Image.new_from_icon_name("folder-download-symbolic")
            image.set_pixel_size(24)
            image.set_halign(Gtk.Align.CENTER)
            image.set_valign(Gtk.Align.CENTER)
            tile.append(image)
            header.append(tile)

        copy = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        copy.set_hexpand(True)
        self.title_label = Gtk.Label(label=self.title_text)
        self.title_label.set_xalign(0)
        self.title_label.set_wrap(True)
        self.title_label.add_css_class("operation-title")
        self.status_label = Gtk.Label(label="Starting")
        self.status_label.set_xalign(0)
        self.status_label.set_wrap(True)
        self.status_label.add_css_class("operation-status")
        copy.append(self.title_label)
        copy.append(self.status_label)
        header.append(copy)

        self.close_button = Gtk.Button()
        close_image = Gtk.Image.new_from_icon_name("window-close-symbolic")
        close_image.set_pixel_size(15)
        self.close_button.set_child(close_image)
        self.close_button.add_css_class("round-button")
        self.close_button.set_valign(Gtk.Align.START)
        self.close_button.set_tooltip_text("Close")
        self.close_button.set_visible(False)
        self.close_button.connect("clicked", lambda *_args: self.close())
        header.append(self.close_button)
        root.append(header)

        self.progress = Gtk.ProgressBar()
        self.progress.set_pulse_step(0.08)
        self.progress.add_css_class("operation-progress")
        root.append(self.progress)
        self.pulse_source = GLib.timeout_add(120, self._pulse)

        self.error_label = Gtk.Label()
        self.error_label.set_xalign(0)
        self.error_label.set_wrap(True)
        self.error_label.add_css_class("operation-error")
        self.error_label.set_visible(False)
        root.append(self.error_label)

        self.expander = Gtk.Expander(label="Details")
        self.expander.add_css_class("operation-details")
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroller.set_size_request(-1, 120)
        self.log_view = Gtk.TextView()
        self.log_view.set_editable(False)
        self.log_view.set_cursor_visible(False)
        self.log_view.set_monospace(True)
        self.log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.log_view.add_css_class("log-view")
        self.log_buffer = self.log_view.get_buffer()
        scroller.set_child(self.log_view)
        self.expander.set_child(scroller)
        root.append(self.expander)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.set_halign(Gtk.Align.END)
        footer.set_valign(Gtk.Align.END)
        footer.set_vexpand(True)
        self.cancel_button = Gtk.Button(label="Cancel")
        self.cancel_button.add_css_class("pill")
        self.cancel_button.add_css_class("neutral-pill")
        self.cancel_button.connect("clicked", self._cancel)
        footer.append(self.cancel_button)
        self.done_button = pill_button("Close", style="tonal")
        self.done_button.set_visible(False)
        self.done_button.connect("clicked", lambda *_args: self.close())
        footer.append(self.done_button)
        self.open_button = pill_button("Open", "media-playback-start-symbolic", "primary")
        self.open_button.set_visible(False)
        if self.on_open is not None:
            self.open_button.connect("clicked", lambda *_args: self._open())
        footer.append(self.open_button)
        root.append(footer)

        threading.Thread(target=self._run, daemon=True).start()

    def _title(self, done: bool) -> str:
        subject = self.subject
        if self.action == "flathub":
            return "App catalogue connected" if done else "Connecting the app catalogue"
        if self.action == "update-all":
            return "Apps updated" if done else "Updating all apps"
        if done:
            return f"{subject} {self.past_verb}"
        return f"{self.working_verb} {subject}"

    def _pulse(self) -> bool:
        if not self.finished:
            self.progress.pulse()
            return True
        return False

    def _run(self) -> None:
        try:
            code = self.task.run(lambda line: GLib.idle_add(self._on_line, line))
        except FlatpakError as error:
            GLib.idle_add(self._finish, 1, str(error))
        else:
            GLib.idle_add(self._finish, code, "")

    def _on_line(self, line: str) -> bool:
        self.line_count += 1
        end = self.log_buffer.get_end_iter()
        prefix = "" if self.line_count == 1 else "\n"
        self.log_buffer.insert(end, f"{prefix}{line}")
        mark = self.log_buffer.create_mark("end", self.log_buffer.get_end_iter(), False)
        self.log_view.scroll_mark_onscreen(mark)
        match = re.search(r"(\d{1,3})\s*%", line)
        if match:
            percent = min(100, int(match.group(1)))
            self.progress.set_fraction(min(percent / 100, 0.99))
            self.status_label.set_text(f"{PROGRESS_WORDS[self.action]} {percent}%")
        return False

    def _finish(self, code: int, error: str) -> bool:
        if self.finished:
            return False
        self.finished = True
        self.set_can_close(True)
        self.close_button.set_visible(True)
        self.cancel_button.set_visible(False)
        self.done_button.set_visible(True)
        if self.task.cancelled:
            self.cancelled = True
            self.title_label.set_text(f"{self.working_verb} cancelled")
            self.status_label.set_text("The operation was cancelled.")
            self.progress.set_fraction(0)
            if self.on_finished is not None:
                self.on_finished(False)
            return False
        if code == 0:
            self.progress.set_fraction(1)
            self.title_label.set_text(self.done_text)
            self.status_label.set_text("Everything is ready.")
            self.open_button.set_visible(self.on_open is not None)
            if self.on_finished is not None:
                self.on_finished(True)
            return False
        self.progress.set_fraction(0)
        self.title_label.set_text(f"Could not {self.infinitive} {self.subject}" if self.subject else "Something went wrong")
        self.status_label.set_text("The operation did not complete.")
        message = error or self._last_error()
        self.error_label.set_text(message or "The operation did not complete.")
        self.error_label.set_visible(True)
        self.expander.set_expanded(True)
        if self.on_finished is not None:
            self.on_finished(False)
        return False

    def _last_error(self) -> str:
        text = self.log_buffer.get_text(
            self.log_buffer.get_start_iter(),
            self.log_buffer.get_end_iter(),
            True,
        )
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for line in reversed(lines):
            if "error" in line.lower():
                return line
        return lines[-1] if lines else ""

    def _cancel(self, *_args) -> None:
        if self.finished:
            return
        self.cancelled = True
        self.task.cancel()
        self.status_label.set_text("Cancelling")
        self.cancel_button.set_sensitive(False)

    def _open(self) -> None:
        self.close()
        if self.on_open is not None:
            self.on_open()
