from __future__ import annotations

from dataclasses import dataclass

CATEGORY_LABELS = {
    "graphics": "Graphics",
    "media": "Audio & Video",
    "developer": "Developer",
    "productivity": "Productivity",
    "internet": "Internet",
    "utilities": "Utilities",
    "games": "Games",
}

BROWSE_CATEGORIES = [
    "graphics",
    "media",
    "developer",
    "productivity",
    "internet",
    "utilities",
    "games",
]


@dataclass(frozen=True)
class CatalogApp:
    app_id: str
    name: str
    summary: str
    developer: str
    category: str
    featured: bool = False
    pick: bool = False


CATALOG = (
    CatalogApp(
        "org.blender.Blender",
        "Blender",
        "Free and open source 3D creation suite",
        "Blender Foundation",
        "graphics",
        featured=True,
    ),
    CatalogApp(
        "org.gimp.GIMP",
        "GIMP",
        "High-end image creation and manipulation",
        "The GIMP team",
        "graphics",
        pick=True,
    ),
    CatalogApp(
        "org.inkscape.Inkscape",
        "Inkscape",
        "Vector graphics editor",
        "Inkscape Project",
        "graphics",
    ),
    CatalogApp(
        "org.kde.krita",
        "Krita",
        "Digital painting studio for artists",
        "KDE",
        "graphics",
    ),
    CatalogApp(
        "org.darktable.Darktable",
        "darktable",
        "Photography workflow and raw developer",
        "darktable team",
        "graphics",
    ),
    CatalogApp(
        "org.videolan.VLC",
        "VLC",
        "Media player for every format",
        "VideoLAN",
        "media",
    ),
    CatalogApp(
        "org.audacityteam.Audacity",
        "Audacity",
        "Record and edit audio",
        "Audacity Team",
        "media",
    ),
    CatalogApp(
        "com.obsproject.Studio",
        "OBS Studio",
        "Streaming and screen recording",
        "OBS Project",
        "media",
        pick=True,
    ),
    CatalogApp(
        "org.kde.kdenlive",
        "Kdenlive",
        "Multi-track video editor",
        "KDE",
        "media",
    ),
    CatalogApp(
        "com.spotify.Client",
        "Spotify",
        "Music and podcast streaming",
        "Spotify",
        "media",
    ),
    CatalogApp(
        "io.mpv.Mpv",
        "mpv",
        "Minimal media player",
        "mpv",
        "media",
    ),
    CatalogApp(
        "org.gnome.Builder",
        "Builder",
        "IDE for GNOME applications",
        "GNOME",
        "developer",
    ),
    CatalogApp(
        "com.visualstudio.code",
        "Visual Studio Code",
        "Code editing with debugging and Git",
        "Microsoft",
        "developer",
    ),
    CatalogApp(
        "dev.zed.Zed",
        "Zed",
        "Fast collaborative code editor",
        "Zed Industries",
        "developer",
    ),
    CatalogApp(
        "com.jetbrains.IntelliJ-IDEA-Community",
        "IntelliJ IDEA Community",
        "Java and Kotlin IDE",
        "JetBrains",
        "developer",
    ),
    CatalogApp(
        "org.gnome.Meld",
        "Meld",
        "Compare files, folders and versions",
        "GNOME",
        "developer",
    ),
    CatalogApp(
        "md.obsidian.Obsidian",
        "Obsidian",
        "Notes with links, graph and plugins",
        "Obsidian",
        "productivity",
        pick=True,
    ),
    CatalogApp(
        "org.libreoffice.LibreOffice",
        "LibreOffice",
        "Office suite for documents and sheets",
        "The Document Foundation",
        "productivity",
    ),
    CatalogApp(
        "com.github.johnfactotum.Foliate",
        "Foliate",
        "E-book reader for EPUB and Kindle files",
        "John Factotum",
        "productivity",
    ),
    CatalogApp(
        "org.onlyoffice.desktopeditors",
        "ONLYOFFICE",
        "Editors for documents, sheets and slides",
        "Ascensio System SIA",
        "productivity",
    ),
    CatalogApp(
        "org.mozilla.firefox",
        "Firefox",
        "Independent web browser",
        "Mozilla",
        "internet",
    ),
    CatalogApp(
        "org.mozilla.Thunderbird",
        "Thunderbird",
        "Mail, calendar and contacts",
        "Mozilla",
        "internet",
    ),
    CatalogApp(
        "org.telegram.desktop",
        "Telegram",
        "Fast and secure messaging",
        "Telegram",
        "internet",
    ),
    CatalogApp(
        "org.signal.Signal",
        "Signal",
        "Private messenger with encrypted calls",
        "Signal Foundation",
        "internet",
    ),
    CatalogApp(
        "com.discordapp.Discord",
        "Discord",
        "Voice, video and text chat",
        "Discord",
        "internet",
    ),
    CatalogApp(
        "io.github.zen_browser.zen",
        "Zen Browser",
        "Calm, keyboard-first browser",
        "Zen Browser",
        "internet",
    ),
    CatalogApp(
        "com.github.tchx84.Flatseal",
        "Flatseal",
        "Review and change Flatpak permissions",
        "Martin Abente Lahaye",
        "utilities",
        pick=True,
    ),
    CatalogApp(
        "io.missioncenter.MissionCenter",
        "Mission Center",
        "Monitor resources and processes",
        "Mission Center",
        "utilities",
    ),
    CatalogApp(
        "io.github.flattool.Warehouse",
        "Warehouse",
        "Manage installed Flatpak applications",
        "Flattool",
        "utilities",
    ),
    CatalogApp(
        "com.usebottles.bottles",
        "Bottles",
        "Run Windows applications on Linux",
        "Bottles",
        "utilities",
    ),
    CatalogApp(
        "it.mijorus.gearlever",
        "Gear Lever",
        "Manage AppImages from one place",
        "Mijorus",
        "utilities",
    ),
    CatalogApp(
        "com.valvesoftware.Steam",
        "Steam",
        "Games, Proton and cloud saves",
        "Valve",
        "games",
    ),
    CatalogApp(
        "net.lutris.Lutris",
        "Lutris",
        "Game library and runner manager",
        "Lutris",
        "games",
    ),
    CatalogApp(
        "org.prismlauncher.PrismLauncher",
        "Prism Launcher",
        "Minecraft Java launcher with instances",
        "Prism Launcher",
        "games",
    ),
    CatalogApp(
        "com.heroicgameslauncher.hgl",
        "Heroic",
        "Epic, GOG and Amazon game launcher",
        "Heroic Games Launcher",
        "games",
    ),
)

CATALOG_BY_ID = {app.app_id: app for app in CATALOG}


def category_label(category: str) -> str:
    return CATEGORY_LABELS.get(category, "Application")


def featured_app() -> CatalogApp:
    for app in CATALOG:
        if app.featured:
            return app
    return CATALOG[0]


def editors_picks() -> list[CatalogApp]:
    return [app for app in CATALOG if app.pick]


def apps_in_category(category: str) -> list[CatalogApp]:
    return [app for app in CATALOG if app.category == category]


def apps_excluding_games() -> list[CatalogApp]:
    return [app for app in CATALOG if app.category != "games"]


def search_catalog(query: str, installed_ids: set[str]) -> list[CatalogApp]:
    term = query.strip().lower()
    if not term:
        return []
    matches = []
    for app in CATALOG:
        haystack = " ".join(
            (app.name, app.summary, app.developer, category_label(app.category), app.app_id)
        ).lower()
        if term in haystack:
            matches.append(app)
    known = {app.app_id for app in CATALOG}
    missing = sorted(installed_ids - known)
    return matches + [
        CatalogApp(app_id, app_id, "Installed application", "Flathub", "utilities")
        for app_id in missing
    ]
