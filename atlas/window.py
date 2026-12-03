from __future__ import annotations

import shutil
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio, GLib, Gtk, Pango

from . import APP_ID, __version__
from .catalog import (
    BROWSE_CATEGORIES,
    CATALOG,
    CATALOG_BY_ID,
    CatalogApp,
    apps_excluding_games,
    apps_in_category,
    category_label,
    editors_picks,
    featured_app,
    search_catalog,
)
from .icons import IconLoader
from .metadata import AppMetadata, fetch_metadata
from .operation import OperationDialog
from .store import AppUpdate, Flatpak, FlatpakError, FlatpakStatus, InstalledApp
from .widgets import AppCard, IconTile, RemoteImage, icon_button, pill_button

NAV_ITEMS = (
    ("discover", "Discover", "go-home-symbolic"),
    ("apps", "Apps", "view-app-grid-symbolic"),
    ("games", "Games", "applications-games-symbolic"),
    ("updates", "Updates", "software-update-available-symbolic"),
    ("installed", "Installed", "view-list-symbolic"),
)


def run_async(function, on_success, on_error) -> None:
    def worker() -> None:
        try:
            result = function()
        except Exception as error:
            GLib.idle_add(on_error, error)
        else:
            GLib.idle_add(on_success, result)

    threading.Thread(target=worker, daemon=True).start()


class AtlasWindow(Adw.ApplicationWindow):
    def __init__(self, application) -> None:
        super().__init__(application=application)
        self.set_title("Atlas")
        self.set_default_size(1320, 860)
        self.set_size_request(1000, 680)

        self.backend = Flatpak()
        self.icons = IconLoader()
        self.status = FlatpakStatus(False, "", self.backend.sandboxed)
        self.installed: list[InstalledApp] = []
        self.updates: list[AppUpdate] = []
        self.metadata: dict[str, AppMetadata] = {}
        self.metadata_loading: set[str] = set()
        self.metadata_failed: set[str] = set()
        self.permissions: dict[str, str] = {}
        self.permission_loading: set[str] = set()

        self.view = "discover"
        self.category = "all"
        self.detail_id: str | None = None
        self.detail_origin = "discover"
        self.search_query = ""
        self.search_source = 0
        self.suppress_search = False
        self.state_loaded = False
        self.state_loading = False
        self.busy = False

        self.nav_rows: dict[str, tuple[Gtk.Button, Gtk.Label]] = {}
        self._build()
        self.add_actions()
        self.refresh_state()

    def _build(self) -> None:
        header = Adw.HeaderBar()
        header.add_css_class("atlas-header")

        brand = Gtk.Button()
        brand.add_css_class("brand-button")
        brand.set_tooltip_text("Atlas home")
        brand_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        mark = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        mark.add_css_class("brand-mark")
        mark_image = Gtk.Image.new_from_icon_name(APP_ID)
        mark_image.set_pixel_size(26)
        mark_image.set_halign(Gtk.Align.CENTER)
        mark_image.set_valign(Gtk.Align.CENTER)
        mark.append(mark_image)
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        name = Gtk.Label(label="Atlas")
        name.set_xalign(0)
        name.add_css_class("brand-name")
        tag = Gtk.Label(label="Flatpak store")
        tag.set_xalign(0)
        tag.add_css_class("brand-tag")
        text_box.append(name)
        text_box.append(tag)
        brand_box.append(mark)
        brand_box.append(text_box)
        brand.set_child(brand_box)
        brand.connect("clicked", lambda *_args: self.navigate("discover"))
        header.pack_start(brand)

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Search apps, games and tools")
        self.search_entry.set_size_request(360, -1)
        self.search_entry.add_css_class("search-entry")
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.search_entry.connect("stop-search", self._on_search_stopped)
        header.set_title_widget(self.search_entry)

        updates_button = Gtk.Button()
        updates_button.add_css_class("updates-pill")
        updates_button.set_tooltip_text("View available updates")
        updates_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        updates_icon = Gtk.Image.new_from_icon_name("software-update-available-symbolic")
        updates_icon.set_pixel_size(16)
        updates_box.append(updates_icon)
        updates_box.append(Gtk.Label(label="Updates"))
        self.updates_badge = Gtk.Label(label="0")
        self.updates_badge.add_css_class("updates-count")
        self.updates_badge.set_visible(False)
        updates_box.append(self.updates_badge)
        updates_button.set_child(updates_box)
        updates_button.connect("clicked", lambda *_args: self.navigate("updates"))
        header.pack_end(updates_button)

        menu_button = Gtk.MenuButton()
        menu_button.set_icon_name("open-menu-symbolic")
        menu_button.set_tooltip_text("Main menu")
        menu = Gio.Menu()
        menu.append("Check for updates", "win.refresh")
        menu.append("Add Flathub remote", "win.flathub")
        about_section = Gio.Menu()
        about_section.append("About Atlas", "win.about")
        menu.append_section(None, about_section)
        menu_button.set_menu_model(menu)
        header.pack_end(menu_button)

        body = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        body.add_css_class("sidebar-paned")
        body.set_hexpand(True)
        body.set_vexpand(True)
        body.set_position(236)
        body.set_resize_start_child(False)
        body.set_shrink_start_child(False)
        body.set_wide_handle(False)
        body.set_start_child(self._build_sidebar())
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(160)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        body.set_end_child(self.stack)

        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_child(body)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(self.toast_overlay)
        self.set_content(toolbar)

        self._render_loading()

    def _build_sidebar(self) -> Gtk.Box:
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sidebar.set_size_request(236, -1)
        sidebar.add_css_class("sidebar")

        label = Gtk.Label(label="Store")
        label.set_xalign(0)
        label.add_css_class("sidebar-label")
        label.set_margin_start(12)
        label.set_margin_top(16)
        label.set_margin_bottom(6)
        sidebar.append(label)

        for key, title, icon_name in NAV_ITEMS:
            button = Gtk.Button()
            button.add_css_class("nav-row")
            button.set_tooltip_text(title)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            image = Gtk.Image.new_from_icon_name(icon_name)
            image.set_pixel_size(18)
            text = Gtk.Label(label=title)
            text.set_xalign(0)
            text.set_hexpand(True)
            badge = Gtk.Label()
            badge.add_css_class("nav-badge")
            badge.set_visible(False)
            row.append(image)
            row.append(text)
            row.append(badge)
            button.set_child(row)
            button.connect("clicked", lambda _button, target=key: self.navigate(target))
            sidebar.append(button)
            self.nav_rows[key] = (button, badge)

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        sidebar.append(spacer)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.add_css_class("sidebar-card")
        card.set_margin_start(10)
        card.set_margin_end(10)
        card.set_margin_bottom(8)

        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        head_icon = Gtk.Image.new_from_icon_name("drive-harddisk-symbolic")
        head_icon.set_pixel_size(15)
        head.append(head_icon)
        head_title = Gtk.Label(label="Storage")
        head_title.set_xalign(0)
        head_title.add_css_class("sidebar-card-title")
        head.append(head_title)
        card.append(head)

        self.storage_label = Gtk.Label(label="")
        self.storage_label.set_xalign(0)
        self.storage_label.add_css_class("storage-value")
        card.append(self.storage_label)

        self.storage_meter = Gtk.ProgressBar()
        self.storage_meter.add_css_class("storage-meter")
        card.append(self.storage_meter)

        self.flatpak_label = Gtk.Label(label="Checking Flatpak")
        self.flatpak_label.set_xalign(0)
        self.flatpak_label.add_css_class("sidebar-meta")
        card.append(self.flatpak_label)

        self.flathub_label = Gtk.Label(label="")
        self.flathub_label.set_xalign(0)
        self.flathub_label.add_css_class("sidebar-meta")
        card.append(self.flathub_label)

        sidebar.append(card)

        footer = Gtk.Label(label="Installs use the Flatpak CLI")
        footer.set_xalign(0)
        footer.add_css_class("sidebar-foot")
        footer.set_margin_start(14)
        footer.set_margin_bottom(14)
        sidebar.append(footer)

        self._update_storage()
        return sidebar

    def _update_storage(self) -> None:
        try:
            usage = shutil.disk_usage(Path.home())
        except OSError:
            self.storage_label.set_text("Storage unavailable")
            self.storage_meter.set_visible(False)
            return
        free = usage.free / 1_000_000_000
        total = usage.total / 1_000_000_000
        self.storage_label.set_text(f"{free:.1f} GB free of {total:.0f} GB")
        self.storage_meter.set_fraction(usage.used / usage.total if usage.total else 0)

    def add_actions(self) -> None:
        refresh = Gio.SimpleAction.new("refresh", None)
        refresh.connect("activate", lambda *_args: self.refresh_state())
        self.add_action(refresh)

        flathub = Gio.SimpleAction.new("flathub", None)
        flathub.connect("activate", lambda *_args: self.confirm_flathub())
        self.add_action(flathub)

        about = Gio.SimpleAction.new("about", None)
        about.connect("activate", lambda *_args: self.show_about())
        self.add_action(about)

    def _render_loading(self) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)
        spinner = Gtk.Spinner()
        spinner.set_size_request(30, 30)
        spinner.start()
        box.append(spinner)
        text = Gtk.Label(label="Reading installed applications")
        text.add_css_class("loading-label")
        box.append(text)
        self.stack.add_named(box, "loading")
        self.stack.set_visible_child_name("loading")

    def _remove_loading(self) -> None:
        loading = self.stack.get_child_by_name("loading")
        if loading is not None:
            self.stack.remove(loading)

    def refresh_state(self) -> None:
        if self.state_loading:
            return
        self.state_loading = True
        run_async(self._collect_state, self._state_applied, self._state_failed)

    def _collect_state(self):
        status = self.backend.status()
        installed = self.backend.installed() if status.available else []
        updates = self.backend.updates() if status.available else []
        return status, installed, updates

    def _state_applied(self, payload) -> None:
        self.status, self.installed, self.updates = payload
        self.state_loading = False
        self.state_loaded = True
        self._remove_loading()
        self._update_nav()
        self._update_header()
        self._update_sidebar_footer()
        self.permissions.clear()
        self._render()

    def _state_failed(self, error) -> None:
        self.state_loading = False
        self.state_loaded = True
        self.status = FlatpakStatus(
            available=False,
            version="",
            sandboxed=self.backend.sandboxed,
            error=str(error),
        )
        self._remove_loading()
        self._update_nav()
        self._update_header()
        self._update_sidebar_footer()
        self._render()
        self.toast(f"Could not read Flatpak state: {error}")

    def _update_sidebar_footer(self) -> None:
        if self.status.available:
            self.flatpak_label.set_text(self.status.version or "Flatpak ready")
            if self.status.flathub_installation:
                self.flathub_label.set_text(
                    f"Flathub connected ({self.status.flathub_installation})"
                )
            else:
                self.flathub_label.set_text("Flathub is not configured")
        else:
            self.flatpak_label.set_text("Flatpak is not available")
            self.flathub_label.set_text(self.status.error or "Install Flatpak first")

    def _update_header(self) -> None:
        count = len(self.updates)
        self.updates_badge.set_text(str(count))
        self.updates_badge.set_visible(count > 0)

    def _update_nav(self) -> None:
        active = self._active_section()
        for key, (button, badge) in self.nav_rows.items():
            if key == active:
                button.add_css_class("active")
            else:
                button.remove_css_class("active")
        self.nav_rows["updates"][1].set_text(str(len(self.updates)))
        self.nav_rows["updates"][1].set_visible(bool(self.updates))
        self.nav_rows["installed"][1].set_text(str(len(self.installed)))
        self.nav_rows["installed"][1].set_visible(bool(self.installed))

    def _active_section(self) -> str:
        if self.view == "detail":
            app = self.app_info(self.detail_id) if self.detail_id else None
            if app is not None and app.category == "games":
                return "games"
            return self.detail_origin if self.detail_origin in self.nav_rows else "discover"
        if self.view == "search":
            return "discover"
        return self.view

    def navigate(self, view: str, category: str | None = None) -> None:
        self.clear_search()
        self.view = view
        self.detail_id = None
        if view == "apps":
            self.category = category or "all"
        if view not in {"detail"}:
            self.detail_origin = view if view in {"discover", "apps", "games", "installed", "updates", "search"} else "discover"
        self._update_nav()
        self._render()

    def open_detail(self, app_id: str) -> None:
        if self.view in {"discover", "apps", "games", "installed", "search", "updates"}:
            self.detail_origin = self.view
        self.view = "detail"
        self.detail_id = app_id
        self._update_nav()
        self._render()

    def go_back(self) -> None:
        target = self.detail_origin
        if target == "search":
            self.view = "search"
        else:
            self.view = target if target in {"discover", "apps", "games", "updates", "installed"} else "discover"
        self.detail_id = None
        self._update_nav()
        self._render()

    def clear_search(self) -> None:
        if self.search_source:
            GLib.source_remove(self.search_source)
            self.search_source = 0
        if self.search_entry.get_text():
            self.suppress_search = True
            self.search_entry.set_text("")
            self.suppress_search = False
        self.search_query = ""

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        if self.suppress_search:
            return
        if self.search_source:
            GLib.source_remove(self.search_source)
            self.search_source = 0
        query = entry.get_text().strip()
        if not query:
            if self.view == "search":
                self.navigate("discover")
            return
        self.search_source = GLib.timeout_add(180, self._apply_search, query)

    def _apply_search(self, query: str) -> bool:
        self.search_source = 0
        if not query:
            return False
        self.search_query = query
        if self.view != "search":
            self.view = "search"
            self.detail_id = None
            self._update_nav()
        self._render()
        return False

    def _on_search_stopped(self, _entry: Gtk.SearchEntry) -> None:
        if self.search_query and self.view == "search":
            self.clear_search()
            self.navigate("discover")

    def _render(self) -> None:
        if not self.state_loaded:
            return
        builders = {
            "discover": self._view_discover,
            "apps": self._view_apps,
            "games": self._view_games,
            "updates": self._view_updates,
            "installed": self._view_installed,
            "search": self._view_search,
            "detail": self._view_detail,
        }
        builder = builders.get(self.view, self._view_discover)
        page = builder()
        previous = self.stack.get_child_by_name("page")
        if previous is not None:
            self.stack.remove(previous)
        self.stack.add_named(page, "page")
        self.stack.set_visible_child_name("page")
        self._update_nav()
        self._update_header()

    def _scroll(self, content: Gtk.Widget) -> Gtk.ScrolledWindow:
        content.set_margin_top(26)
        content.set_margin_bottom(38)
        content.set_margin_start(28)
        content.set_margin_end(28)
        content.set_hexpand(True)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_child(content)
        scroller.set_vexpand(True)
        scroller.set_hexpand(True)
        return scroller

    def _page_header(
        self,
        title: str,
        subtitle: str = "",
        trailing: Gtk.Widget | None = None,
    ) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        texts.set_hexpand(True)
        heading = Gtk.Label(label=title)
        heading.set_xalign(0)
        heading.add_css_class("page-title")
        texts.append(heading)
        if subtitle:
            sub = Gtk.Label(label=subtitle)
            sub.set_xalign(0)
            sub.set_wrap(True)
            sub.add_css_class("page-subtitle")
            texts.append(sub)
        row.append(texts)
        if trailing is not None:
            row.append(trailing)
        return row

    def _section_header(
        self,
        title: str,
        action_label: str | None = None,
        action=None,
    ) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        heading = Gtk.Label(label=title)
        heading.set_xalign(0)
        heading.set_hexpand(True)
        heading.add_css_class("section-title")
        row.append(heading)
        if action_label and action is not None:
            button = Gtk.Button()
            button.add_css_class("section-action")
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            box.append(Gtk.Label(label=action_label))
            chevron = Gtk.Image.new_from_icon_name("go-next-symbolic")
            chevron.set_pixel_size(13)
            box.append(chevron)
            button.set_child(box)
            button.connect("clicked", lambda *_args: action())
            row.append(button)
        return row

    def _count_pill(self, text: str) -> Gtk.Label:
        label = Gtk.Label(label=text)
        label.add_css_class("count-pill")
        return label

    def _app_grid(self, apps: list[CatalogApp]) -> Gtk.FlowBox:
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_homogeneous(True)
        flow.set_max_children_per_line(4)
        flow.set_min_children_per_line(1)
        flow.set_row_spacing(16)
        flow.set_column_spacing(16)
        flow.set_valign(Gtk.Align.START)
        installed_ids = self.installed_ids
        for app in apps:
            flow.append(
                AppCard(
                    app,
                    app.app_id in installed_ids,
                    self.icons,
                    lambda app_id=app.app_id: self.open_detail(app_id),
                    lambda app_id=app.app_id: self.confirm_install(app_id),
                )
            )
        return flow

    @property
    def installed_ids(self) -> set[str]:
        return {record.app_id for record in self.installed}

    @property
    def installed_by_id(self) -> dict[str, InstalledApp]:
        return {record.app_id: record for record in self.installed}

    @property
    def updates_by_id(self) -> dict[str, AppUpdate]:
        return {update.app_id: update for update in self.updates}

    def app_info(self, app_id: str) -> CatalogApp:
        app = CATALOG_BY_ID.get(app_id)
        if app is not None:
            return app
        record = self.installed_by_id.get(app_id)
        if record is not None:
            return CatalogApp(
                app_id=record.app_id,
                name=record.name,
                summary="Installed Flatpak application",
                developer=record.origin or "Flatpak",
                category="utilities",
            )
        return CatalogApp(app_id, app_id, "Flatpak application", "Flathub", "utilities")

    def _category_chips(self, active: str, include_games: bool = True) -> Gtk.FlowBox:
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_max_children_per_line(8)
        flow.set_min_children_per_line(1)
        flow.set_row_spacing(8)
        flow.set_column_spacing(8)
        keys = ["all", *BROWSE_CATEGORIES]
        if not include_games:
            keys = ["all", *[key for key in BROWSE_CATEGORIES if key != "games"]]
        for key in keys:
            title = "All apps" if key == "all" else category_label(key)
            button = Gtk.Button(label=title)
            button.add_css_class("chip")
            if key == active:
                button.add_css_class("chip-active")
            button.connect("clicked", lambda _button, value=key: self.select_category(value))
            flow.append(button)
        return flow

    def select_category(self, category: str) -> None:
        if category == "games":
            self.navigate("games")
            return
        self.view = "apps"
        self.category = category
        self.detail_id = None
        self._update_nav()
        self._render()

    def _notice(self) -> Gtk.Widget | None:
        if self.status.available and self.status.flathub_installation:
            return None
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        card.add_css_class("notice")
        icon = Gtk.Image.new_from_icon_name("dialog-warning-symbolic")
        icon.set_pixel_size(22)
        icon.set_valign(Gtk.Align.CENTER)
        card.append(icon)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        texts.set_hexpand(True)
        if not self.status.available:
            title = Gtk.Label(label="Flatpak is not available")
            title.set_xalign(0)
            title.add_css_class("notice-title")
            body = Gtk.Label(
                label="Install Flatpak to browse, install and update applications from Atlas."
            )
            body.set_xalign(0)
            body.set_wrap(True)
            body.add_css_class("notice-text")
            texts.append(title)
            texts.append(body)
            card.append(texts)
            link = pill_button("Install Flatpak", "web-browser-symbolic", "tonal")
            link.connect("clicked", lambda *_args: self.open_uri("https://flatpak.org/setup/"))
            card.append(link)
            return card
        title = Gtk.Label(label="Flathub is not configured")
        title.set_xalign(0)
        title.add_css_class("notice-title")
        body = Gtk.Label(
            label="Atlas installs from Flathub. Add the remote to start installing apps."
        )
        body.set_xalign(0)
        body.set_wrap(True)
        body.add_css_class("notice-text")
        texts.append(title)
        texts.append(body)
        card.append(texts)
        button = pill_button("Add Flathub", "list-add-symbolic", "primary")
        button.connect("clicked", lambda *_args: self.confirm_flathub())
        card.append(button)
        return card

    def _hero(self, app: CatalogApp) -> Gtk.Box:
        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=24)
        hero.add_css_class("hero")

        copy = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        copy.set_hexpand(True)
        copy.set_valign(Gtk.Align.CENTER)

        eyebrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        eyebrow.set_halign(Gtk.Align.START)
        eyebrow.add_css_class("hero-eyebrow")
        star = Gtk.Image.new_from_icon_name("starred-symbolic")
        star.set_pixel_size(13)
        eyebrow.append(star)
        eyebrow.append(Gtk.Label(label="Editors' choice"))
        copy.append(eyebrow)

        title = Gtk.Label(label=app.name)
        title.set_xalign(0)
        title.add_css_class("hero-title")
        copy.append(title)

        summary = Gtk.Label(label=app.summary)
        summary.set_xalign(0)
        summary.set_wrap(True)
        summary.set_max_width_chars(52)
        summary.add_css_class("hero-subtitle")
        copy.append(summary)

        meta = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        meta.set_halign(Gtk.Align.START)
        meta.add_css_class("hero-meta")
        meta.append(Gtk.Label(label=category_label(app.category)))
        dot = Gtk.Label(label="•")
        dot.add_css_class("hero-dot")
        meta.append(dot)
        meta.append(Gtk.Label(label="Flathub"))
        dot_two = Gtk.Label(label="•")
        dot_two.add_css_class("hero-dot")
        meta.append(dot_two)
        meta.append(Gtk.Label(label="Flatpak"))
        copy.append(meta)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        actions.set_halign(Gtk.Align.START)
        actions.set_margin_top(8)
        installed = app.app_id in self.installed_ids
        if installed:
            open_button = pill_button("Open", "media-playback-start-symbolic", "hero")
            open_button.connect("clicked", lambda *_args: self.open_app(app.app_id))
            actions.append(open_button)
        else:
            install_button = pill_button("Install", "folder-download-symbolic", "hero")
            install_button.connect("clicked", lambda *_args: self.confirm_install(app.app_id))
            if not self.status.available:
                install_button.set_sensitive(False)
                install_button.set_tooltip_text("Flatpak is not available")
            actions.append(install_button)
        details = pill_button("Details", style="hero-ghost")
        details.connect("clicked", lambda *_args: self.open_detail(app.app_id))
        actions.append(details)
        copy.append(actions)
        hero.append(copy)

        art = Gtk.Overlay()
        art.set_size_request(250, 210)
        art.set_valign(Gtk.Align.CENTER)
        ring = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        ring.add_css_class("hero-ring")
        ring.set_size_request(196, 196)
        ring.set_halign(Gtk.Align.CENTER)
        ring.set_valign(Gtk.Align.CENTER)
        art.set_child(ring)
        tile = IconTile(self.icons, app.app_id, 112)
        tile.add_css_class("hero-icon")
        tile.set_halign(Gtk.Align.CENTER)
        tile.set_valign(Gtk.Align.CENTER)
        art.add_overlay(tile)
        hero.append(art)
        return hero

    def _view_discover(self) -> Gtk.ScrolledWindow:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        page.append(
            self._page_header(
                "Discover",
                "A curated look at the applications Flathub has to offer.",
                self._count_pill(f"{len(CATALOG)} apps"),
            )
        )
        notice = self._notice()
        if notice is not None:
            page.append(notice)
        page.append(self._hero(featured_app()))

        page.append(self._section_header("Browse by category"))
        chips = Gtk.FlowBox()
        chips.set_selection_mode(Gtk.SelectionMode.NONE)
        chips.set_max_children_per_line(8)
        chips.set_min_children_per_line(1)
        chips.set_row_spacing(8)
        chips.set_column_spacing(8)
        for category in BROWSE_CATEGORIES:
            button = Gtk.Button(label=category_label(category))
            button.add_css_class("chip")
            button.connect(
                "clicked",
                lambda _button, value=category: self.navigate(
                    "games" if value == "games" else "apps",
                    None if value == "games" else value,
                ),
            )
            chips.append(button)
        page.append(chips)

        page.append(
            self._section_header(
                "Editors' picks",
                "View all apps",
                lambda: self.navigate("apps"),
            )
        )
        page.append(self._app_grid(editors_picks()))

        if self.updates:
            page.append(self._update_banner())

        more = [
            app
            for app in apps_excluding_games()
            if not app.pick and not app.featured
        ][:8]
        page.append(
            self._section_header(
                "More to explore",
                "Browse the catalogue",
                lambda: self.navigate("apps"),
            )
        )
        page.append(self._app_grid(more))
        return self._scroll(page)

    def _update_banner(self) -> Gtk.Box:
        banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        banner.add_css_class("update-banner")
        icon = Gtk.Image.new_from_icon_name("software-update-available-symbolic")
        icon.set_pixel_size(24)
        icon.set_valign(Gtk.Align.CENTER)
        banner.append(icon)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        texts.set_hexpand(True)
        title = Gtk.Label(
            label=f"{len(self.updates)} updates ready"
            if len(self.updates) != 1
            else "1 update ready"
        )
        title.set_xalign(0)
        title.add_css_class("update-banner-title")
        body = Gtk.Label(label="Install the latest versions of your applications.")
        body.set_xalign(0)
        body.add_css_class("update-banner-text")
        texts.append(title)
        texts.append(body)
        banner.append(texts)
        review = pill_button("Review updates", "go-next-symbolic", "tonal")
        review.set_valign(Gtk.Align.CENTER)
        review.connect("clicked", lambda *_args: self.navigate("updates"))
        banner.append(review)
        return banner

    def _view_apps(self) -> Gtk.ScrolledWindow:
        apps = [
            app
            for app in apps_excluding_games()
            if self.category == "all" or app.category == self.category
        ]
        apps = sorted(apps, key=lambda app: app.name.lower())
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        page.append(
            self._page_header(
                "Apps",
                "Curated Flatpak applications from Flathub.",
                self._count_pill(
                    f"{len(apps)} {'app' if len(apps) == 1 else 'apps'}"
                ),
            )
        )
        page.append(self._category_chips(self.category, include_games=False))
        if apps:
            page.append(self._app_grid(apps))
        else:
            page.append(self._empty_state("No apps in this category", "Try another category to see more applications."))
        return self._scroll(page)

    def _view_games(self) -> Gtk.ScrolledWindow:
        apps = sorted(apps_in_category("games"), key=lambda app: app.name.lower())
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        page.append(
            self._page_header(
                "Games",
                "Games and launchers that install with their own runtimes.",
                self._count_pill(f"{len(apps)} games"),
            )
        )
        page.append(self._app_grid(apps))
        return self._scroll(page)

    def _empty_state(self, title: str, description: str, action: Gtk.Widget | None = None) -> Gtk.Widget:
        status = Adw.StatusPage()
        status.set_icon_name("application-x-executable-symbolic")
        status.set_title(title)
        status.set_description(description)
        status.set_vexpand(True)
        if action is not None:
            status.set_child(action)
        return status

    def _view_updates(self) -> Gtk.ScrolledWindow:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        trailing = None
        if self.updates:
            trailing = pill_button("Update all", "software-update-available-symbolic", "primary")
            trailing.connect("clicked", lambda *_args: self.start_operation("update-all"))
        page.append(
            self._page_header(
                "Updates",
                "New versions available for the applications on this device."
                if self.updates
                else "Check Flathub for new versions of your applications.",
                trailing,
            )
        )
        if self.updates:
            rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            ordered = sorted(
                self.updates,
                key=lambda entry: self.app_info(entry.app_id).name.lower(),
            )
            for update in ordered:
                rows.append(self._update_row(update))
            page.append(rows)
        else:
            empty = self._empty_state(
                "Everything is up to date",
                "Atlas checks Flathub for newer versions and lists them here.",
            )
            page.append(empty)
        return self._scroll(page)

    def _update_row(self, update: AppUpdate) -> Gtk.Box:
        app = self.app_info(update.app_id)
        record = self.installed_by_id.get(update.app_id)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        row.add_css_class("list-card")
        row.append(IconTile(self.icons, update.app_id, 46))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        texts.set_hexpand(True)
        name = Gtk.Label(label=app.name)
        name.set_xalign(0)
        name.add_css_class("row-title")
        version = update.version or (record.version if record else "")
        sub = Gtk.Label(
            label=f"Version {version}" if version else "Update available"
        )
        sub.set_xalign(0)
        sub.add_css_class("row-sub")
        texts.append(name)
        texts.append(sub)
        row.append(texts)
        details = icon_button("go-next-symbolic", f"View {app.name}")
        details.connect("clicked", lambda *_args: self.open_detail(app.app_id))
        row.append(details)
        update_button = pill_button("Update", style="tonal")
        update_button.connect(
            "clicked", lambda *_args: self.start_operation("update", app.app_id)
        )
        row.append(update_button)
        return row

    def _view_installed(self) -> Gtk.ScrolledWindow:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        page.append(
            self._page_header(
                "Installed",
                "Flatpak applications installed on this device.",
                self._count_pill(
                    f"{len(self.installed)} {'app' if len(self.installed) == 1 else 'apps'}"
                ),
            )
        )
        if self.installed:
            rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            for record in self.installed:
                rows.append(self._installed_row(record))
            page.append(rows)
        else:
            browse = pill_button("Browse apps", "view-app-grid-symbolic", "primary")
            browse.connect("clicked", lambda *_args: self.navigate("apps"))
            page.append(
                self._empty_state(
                    "No applications installed",
                    "Browse the catalogue and install your first Flatpak application.",
                    browse,
                )
            )
        return self._scroll(page)

    def _installed_row(self, record: InstalledApp) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        row.add_css_class("list-card")
        row.append(IconTile(self.icons, record.app_id, 46))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        texts.set_hexpand(True)
        name = Gtk.Label(label=record.name)
        name.set_xalign(0)
        name.set_ellipsize(Pango.EllipsizeMode.END)
        name.add_css_class("row-title")
        version = Gtk.Label(
            label=f"Version {record.version}" if record.version else record.app_id
        )
        version.set_xalign(0)
        version.add_css_class("row-sub")
        texts.append(name)
        texts.append(version)
        row.append(texts)
        details = icon_button("go-next-symbolic", f"View {record.name}")
        details.connect("clicked", lambda *_args: self.open_detail(record.app_id))
        row.append(details)
        open_button = pill_button("Open", "media-playback-start-symbolic", "tonal")
        open_button.connect("clicked", lambda *_args: self.open_app(record.app_id))
        row.append(open_button)
        remove_button = icon_button(
            "user-trash-symbolic", f"Remove {record.name}", "danger-button"
        )
        remove_button.connect(
            "clicked", lambda *_args: self.confirm_remove(record.app_id)
        )
        row.append(remove_button)
        return row

    def _view_search(self) -> Gtk.ScrolledWindow:
        results = search_catalog(self.search_query, self.installed_ids)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        page.append(
            self._page_header(
                f"Results for “{self.search_query}”",
                f"{len(results)} {'application' if len(results) == 1 else 'applications'} found.",
                self._count_pill(f"{len(results)} results"),
            )
        )
        if results:
            page.append(self._app_grid(results))
        else:
            page.append(
                self._empty_state(
                    "No matches found",
                    "Try another name, developer or category.",
                )
            )
        return self._scroll(page)

    def _view_detail(self) -> Gtk.ScrolledWindow:
        app_id = self.detail_id
        if not app_id:
            return self._view_discover()
        app = self.app_info(app_id)
        meta = self.metadata.get(app_id)
        if meta is None and app_id not in self.metadata_failed:
            self.load_metadata(app_id)
        installed = self.installed_by_id.get(app_id)
        update = self.updates_by_id.get(app_id)
        can_install = self.status.available

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22)

        back = Gtk.Button()
        back.add_css_class("back-button")
        back_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        back_icon = Gtk.Image.new_from_icon_name("go-previous-symbolic")
        back_icon.set_pixel_size(15)
        back_box.append(back_icon)
        back_box.append(Gtk.Label(label="Back"))
        back.set_child(back_box)
        back.connect("clicked", lambda *_args: self.go_back())
        page.append(back)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        header.add_css_class("detail-header")
        header.append(IconTile(self.icons, app_id, 96))

        copy = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        copy.set_hexpand(True)
        title = Gtk.Label(label=app.name)
        title.set_xalign(0)
        title.set_wrap(True)
        title.add_css_class("detail-title")
        copy.append(title)
        developer = Gtk.Label(
            label=meta.developer if meta is not None and meta.developer else app.developer
        )
        developer.set_xalign(0)
        developer.add_css_class("detail-developer")
        copy.append(developer)
        summary = Gtk.Label(
            label=meta.summary if meta is not None and meta.summary else app.summary
        )
        summary.set_xalign(0)
        summary.set_wrap(True)
        summary.add_css_class("detail-summary")
        copy.append(summary)

        chips = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        chips.set_halign(Gtk.Align.START)
        chips.add_css_class("detail-chips")
        chips.append(self._meta_chip(category_label(app.category)))
        if meta is not None and meta.verified:
            chips.append(self._meta_chip("Verified on Flathub", "object-select-symbolic"))
        if installed is not None and installed.branch:
            chips.append(self._meta_chip(installed.branch))
        copy.append(chips)
        header.append(copy)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.set_valign(Gtk.Align.START)
        if installed is not None:
            open_button = pill_button("Open", "media-playback-start-symbolic", "primary")
            open_button.connect("clicked", lambda *_args: self.open_app(app_id))
            actions.append(open_button)
            if update is not None:
                update_button = pill_button("Update", "software-update-available-symbolic", "tonal")
                update_button.connect(
                    "clicked", lambda *_args: self.start_operation("update", app_id)
                )
                actions.append(update_button)
            remove_button = icon_button("user-trash-symbolic", "Remove application", "danger-button")
            remove_button.connect("clicked", lambda *_args: self.confirm_remove(app_id))
            actions.append(remove_button)
        else:
            install_button = pill_button("Install", "folder-download-symbolic", "primary")
            install_button.set_sensitive(can_install)
            if not can_install:
                install_button.set_tooltip_text("Flatpak is not available")
            install_button.connect("clicked", lambda *_args: self.confirm_install(app_id))
            actions.append(install_button)
        header.append(actions)
        page.append(header)

        if meta is not None and meta.screenshots:
            page.append(self._screenshots(meta))

        columns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=22)
        columns.set_valign(Gtk.Align.START)

        about = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        about.set_hexpand(True)
        about_title = Gtk.Label(label="About this app")
        about_title.set_xalign(0)
        about_title.add_css_class("section-title")
        about.append(about_title)
        if meta is not None and meta.description:
            description = Gtk.Label(label=meta.description)
            description.set_xalign(0)
            description.set_wrap(True)
            description.set_selectable(True)
            description.add_css_class("detail-description")
            about.append(description)
        elif app_id in self.metadata_failed:
            fallback = Gtk.Label(label=app.summary)
            fallback.set_xalign(0)
            fallback.set_wrap(True)
            fallback.add_css_class("detail-description")
            about.append(fallback)
            failed = Gtk.Label(
                label="More details are not available from Flathub right now."
            )
            failed.set_xalign(0)
            failed.set_wrap(True)
            failed.add_css_class("muted-label")
            about.append(failed)
        else:
            loading = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            spinner = Gtk.Spinner()
            spinner.start()
            loading.append(spinner)
            loading.append(Gtk.Label(label="Loading details from Flathub"))
            about.append(loading)

        if meta is not None and meta.release_notes:
            notes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            notes.add_css_class("panel")
            notes_title = Gtk.Label(
                label=f"What's new in {meta.version}" if meta.version else "What's new"
            )
            notes_title.set_xalign(0)
            notes_title.add_css_class("panel-title")
            notes.append(notes_title)
            notes_text = Gtk.Label(label=self._trim(meta.release_notes, 1800))
            notes_text.set_xalign(0)
            notes_text.set_wrap(True)
            notes_text.add_css_class("panel-text")
            notes.append(notes_text)
            about.append(notes)
        columns.append(about)

        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        side.set_size_request(310, -1)

        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        details.add_css_class("panel")
        details_title = Gtk.Label(label="Details")
        details_title.set_xalign(0)
        details_title.add_css_class("panel-title")
        details.append(details_title)
        version_value = ""
        if installed is not None and installed.version:
            version_value = installed.version
        elif meta is not None and meta.version:
            version_value = meta.version
        detail_rows = [
            ("Version", version_value),
            ("Source", installed.origin if installed is not None else "Flathub"),
            ("Application ID", app_id),
            ("Runtime branch", installed.branch if installed is not None else ""),
            ("License", meta.license if meta is not None else ""),
        ]
        for label, value in detail_rows:
            if not value:
                continue
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            key = Gtk.Label(label=label)
            key.set_xalign(0)
            key.add_css_class("detail-key")
            val = Gtk.Label(label=value)
            val.set_xalign(0)
            val.set_wrap(True)
            val.set_selectable(True)
            val.add_css_class("detail-value")
            row.append(key)
            row.append(val)
            details.append(row)
        side.append(details)

        command_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        command_panel.add_css_class("panel")
        command_title = Gtk.Label(label="Install command")
        command_title.set_xalign(0)
        command_title.add_css_class("panel-title")
        command_panel.append(command_title)
        command_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        command_label = Gtk.Label(label=f"flatpak install flathub {app_id}")
        command_label.set_xalign(0)
        command_label.set_wrap(True)
        command_label.set_hexpand(True)
        command_label.set_selectable(True)
        command_label.add_css_class("command-text")
        command_row.append(command_label)
        copy_button = icon_button("edit-copy-symbolic", "Copy command")
        copy_button.connect("clicked", lambda *_args: self.copy_command(app_id))
        command_row.append(copy_button)
        command_panel.append(command_row)
        command_note = Gtk.Label(label="Or use the Install button above.")
        command_note.set_xalign(0)
        command_note.add_css_class("panel-note")
        command_panel.append(command_note)
        side.append(command_panel)

        if installed is not None:
            permissions = self.permissions.get(app_id)
            if permissions is None and app_id not in self.permission_loading:
                self.load_permissions(app_id)
            if permissions:
                permissions_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                permissions_panel.add_css_class("panel")
                permissions_title = Gtk.Label(label="Permissions")
                permissions_title.set_xalign(0)
                permissions_title.add_css_class("panel-title")
                permissions_panel.append(permissions_title)
                permission_text = Gtk.Label(label=self._trim(permissions, 900))
                permission_text.set_xalign(0)
                permission_text.set_wrap(True)
                permission_text.add_css_class("permission-text")
                permissions_panel.append(permission_text)
                permissions_note = Gtk.Label(
                    label="Permissions can be changed with Flatseal."
                )
                permissions_note.set_xalign(0)
                permissions_note.set_wrap(True)
                permissions_note.add_css_class("panel-note")
                permissions_panel.append(permissions_note)
                side.append(permissions_panel)

        flathub_button = pill_button("View on Flathub", "web-browser-symbolic", "tonal")
        flathub_button.connect(
            "clicked",
            lambda *_args: self.open_uri(
                meta.homepage if meta is not None else f"https://flathub.org/apps/{app_id}"
            ),
        )
        side.append(flathub_button)
        columns.append(side)
        page.append(columns)
        return self._scroll(page)

    def _screenshots(self, meta: AppMetadata) -> Gtk.ScrolledWindow:
        strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        strip.add_css_class("screenshots")
        for url in meta.screenshots:
            strip.append(RemoteImage(url, 420, 236))
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        scroller.set_child(strip)
        scroller.set_kinetic_scrolling(True)
        return scroller

    def _meta_chip(self, text: str, icon_name: str | None = None) -> Gtk.Box:
        chip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        chip.add_css_class("meta-chip")
        if icon_name:
            image = Gtk.Image.new_from_icon_name(icon_name)
            image.set_pixel_size(12)
            chip.append(image)
        chip.append(Gtk.Label(label=text))
        return chip

    def _trim(self, text: str, limit: int) -> str:
        if len(text) <= limit:
            return text
        cut = text[:limit].rsplit(" ", 1)[0]
        return f"{cut}…"

    def load_metadata(self, app_id: str) -> None:
        if app_id in self.metadata or app_id in self.metadata_loading:
            return
        self.metadata_loading.add(app_id)
        run_async(
            lambda: fetch_metadata(app_id),
            lambda meta: self._metadata_loaded(app_id, meta),
            lambda _error: self._metadata_failed(app_id),
        )

    def _metadata_loaded(self, app_id: str, meta: AppMetadata) -> None:
        self.metadata_loading.discard(app_id)
        self.metadata[app_id] = meta
        if self.view == "detail" and self.detail_id == app_id:
            self._render()

    def _metadata_failed(self, app_id: str) -> None:
        self.metadata_loading.discard(app_id)
        self.metadata_failed.add(app_id)
        if self.view == "detail" and self.detail_id == app_id:
            self._render()

    def load_permissions(self, app_id: str) -> None:
        if app_id in self.permissions or app_id in self.permission_loading:
            return
        self.permission_loading.add(app_id)

        def success(value: str) -> None:
            self.permission_loading.discard(app_id)
            self.permissions[app_id] = value
            if self.view == "detail" and self.detail_id == app_id:
                self._render()

        def failure(_error) -> None:
            self.permission_loading.discard(app_id)
            self.permissions[app_id] = ""

        run_async(lambda: self.backend.permissions(app_id), success, failure)

    def confirm_install(self, app_id: str) -> None:
        app = self.app_info(app_id)
        if not self.status.available:
            self.toast("Flatpak is not available on this system.")
            return
        if self.status.flathub_installation is None:
            self.confirm_flathub()
            return
        if app_id in self.installed_ids:
            self.open_detail(app_id)
            return
        scope = "all users" if self.status.flathub_installation == "system" else "your account"
        dialog = Adw.MessageDialog.new(
            self,
            f"Install {app.name}?",
            f"{app_id} will be downloaded from Flathub and installed for {scope}.\n\nFlatpak applications run in a sandbox and can be removed at any time.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("install", "Install")
        dialog.set_response_appearance("install", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("install")
        dialog.set_close_response("cancel")
        dialog.connect(
            "response",
            lambda _dialog, response: self.start_operation("install", app_id)
            if response == "install"
            else None,
        )
        dialog.present()

    def confirm_remove(self, app_id: str) -> None:
        app = self.app_info(app_id)
        dialog = Adw.MessageDialog.new(
            self,
            f"Remove {app.name}?",
            "This removes the application and its data from this device. Files outside the application are not touched.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("remove", "Remove")
        dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect(
            "response",
            lambda _dialog, response: self.start_operation("remove", app_id)
            if response == "remove"
            else None,
        )
        dialog.present()

    def confirm_flathub(self) -> None:
        if not self.status.available:
            self.toast("Install Flatpak before adding Flathub.")
            return
        dialog = Adw.MessageDialog.new(
            self,
            "Add Flathub?",
            "Flathub is the main repository for Flatpak applications. Atlas will add it for your user account.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("add", "Add Flathub")
        dialog.set_response_appearance("add", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("add")
        dialog.set_close_response("cancel")
        dialog.connect(
            "response",
            lambda _dialog, response: self.start_operation("flathub")
            if response == "add"
            else None,
        )
        dialog.present()

    def start_operation(self, action: str, app_id: str | None = None) -> None:
        if self.busy:
            self.toast("Another installation is already running.")
            return
        if not self.status.available and action != "update-all":
            self.toast("Flatpak is not available on this system.")
            return
        record = self.installed_by_id.get(app_id) if app_id else None
        subject = self.app_info(app_id).name if app_id else "all apps"
        icon_id = app_id
        try:
            if action == "install":
                task = self.backend.install_task(app_id)
            elif action == "update":
                task = self.backend.update_task(app_id, record.installation if record else "")
            elif action == "remove":
                task = self.backend.uninstall_task(app_id, record.installation if record else "")
            elif action == "update-all":
                task = self.backend.update_all_task()
                subject = "all apps"
                icon_id = None
            elif action == "flathub":
                task = self.backend.add_flathub_task()
                subject = "Flathub"
                icon_id = None
            else:
                raise FlatpakError(f"Unknown action: {action}")
        except FlatpakError as error:
            self.show_error("Could not start the operation", str(error))
            return
        self.busy = True
        on_open = None
        if action in {"install", "update"} and app_id is not None:
            on_open = lambda: self.open_app(app_id)
        dialog = OperationDialog(
            task,
            action,
            subject,
            self.icons,
            app_id=icon_id,
            on_finished=lambda success: self.operation_finished(action, app_id, success),
            on_open=on_open,
        )
        dialog.present(self)

    def operation_finished(
        self, action: str, app_id: str | None, success: bool
    ) -> None:
        self.busy = False
        if app_id:
            self.permissions.pop(app_id, None)
        if success:
            name = self.app_info(app_id).name if app_id else ""
            messages = {
                "install": f"{name} installed",
                "update": f"{name} updated",
                "remove": f"{name} removed",
                "update-all": "Updates installed",
                "flathub": "Flathub remote added",
            }
            self.toast(messages.get(action, "Done"))
        self.refresh_state()

    def open_app(self, app_id: str) -> None:
        try:
            self.backend.run_app(app_id)
        except FlatpakError as error:
            self.show_error("Could not open the application", str(error))

    def copy_command(self, app_id: str) -> None:
        clipboard = self.get_clipboard()
        clipboard.set(f"flatpak install flathub {app_id}")
        self.toast("Command copied")

    def open_uri(self, uri: str) -> None:
        Gio.AppInfo.launch_default_for_uri(uri, None)

    def show_error(self, heading: str, body: str) -> None:
        dialog = Adw.MessageDialog.new(self, heading, body)
        dialog.add_response("close", "Close")
        dialog.set_close_response("close")
        dialog.present()

    def show_about(self) -> None:
        dialog = Adw.AboutDialog(
            application_name="Atlas",
            application_icon=APP_ID,
            developer_name="Atlas",
            version=__version__,
            comments="A Flatpak app store for the Linux desktop. Atlas installs, updates and removes applications with the Flatpak CLI and reads details from Flathub.",
            website="https://github.com/KibaLabsLLC/Atlas",
            license_type=Gtk.License.GPL_3_0,
        )
        dialog.present(self)

    def toast(self, message: str) -> None:
        toast = Adw.Toast.new(message)
        toast.set_timeout(3)
        self.toast_overlay.add_toast(toast)
