# Atlas

A simple, modern Flatpak app store for Linux, built with GTK 4 and libadwaita.

![Atlas](docs/screenshot.png)

## Features

- Discover with editors' picks, category shortcuts and a curated catalogue
- Apps and Games pages with fast category filtering and a responsive grid
- Search across names, developers, summaries and categories
- Real installation, update and removal through the Flatpak command line
- Live progress, cancellable operations and an expandable Flatpak log
- Installed applications with version, permissions and one-click launch
- Updates page with per-app updates and update all
- Detail pages with Flathub screenshots, description, release notes and install command
- Flathub remote setup when the remote is missing
- Material 3 inspired light theme with a blue accent

## Requirements

- Linux with Flatpak installed
- The Flathub remote (Atlas offers to add it when missing)
- Python 3.10 or newer, GTK 4, libadwaita 1.4 or newer and PyGObject when running from source
- Network access for Flathub metadata and application icons

## Run from source

```sh
python3 -m atlas
```

On Fedora:

```sh
sudo dnf install flatpak python3-gobject gtk4 libadwaita
```

On Ubuntu 24.04:

```sh
sudo apt install flatpak python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
```

## Build and install the Flatpak

```sh
flatpak install flathub org.gnome.Platform//48 org.gnome.Sdk//48
flatpak-builder --user --install --force-clean build-dir flatpak/io.github.kibalabsllc.Atlas.json
flatpak run io.github.kibalabsllc.Atlas
```

Install `flatpak-builder` first if needed. The manifest uses the GNOME 48 runtime and runs the Flatpak command on the host through `flatpak-spawn`, so Atlas manages the same applications you see with `flatpak list`.

## How it works

Atlas keeps a curated catalogue in `atlas/catalog.py` and loads descriptions, screenshots and release notes from the Flathub API on demand. Icons come from the Flathub CDN or the local Flatpak installation and are cached in the user cache directory.

`atlas/store.py` wraps the Flatpak CLI. Installs go to the user Flathub remote when it exists and fall back to the system remote; updates and removals use the scope where the application is already installed. Output is streamed line by line into the operation dialog.

The interface is light only, with a custom libadwaita theme in `atlas/style.css` and the bag icon in `data/icons`.

## Tests

```sh
python3 -m unittest discover -s tests
ruff check atlas tests
```

The 22 unit tests cover the catalogue, Flathub metadata parsing and Flatpak command construction, progress parsing and errors against a fake Flatpak executable.

## Project layout

```text
atlas/      GTK application, catalogue, Flatpak backend, metadata and widgets
bin/atlas   Launcher installed into the Flatpak
data/       Desktop entry, AppStream metadata and application icon
flatpak/    Flatpak manifest
tests/      Unit tests
```

## Limitations

- The catalogue is curated; new applications are added in `atlas/catalog.py`.
- The interface does not switch to dark mode.
- Installing for all users depends on the host's polkit policy; Flatpak errors are shown in the operation dialog.
- The Flatpak build and real installations could not be exercised in the development sandbox, which has no Flatpak installation. The backend was tested against a fake Flatpak CLI and live Flathub metadata; build and install the manifest on a Flatpak host to verify it end to end.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
