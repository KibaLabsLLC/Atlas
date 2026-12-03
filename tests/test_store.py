import os
import tempfile
import unittest
from pathlib import Path

from atlas.store import (
    Flatpak,
    FlatpakError,
    FlatpakStatus,
    choose_installation,
    parse_installed,
    parse_updates,
)

FAKE_FLATPAK = """#!/bin/sh
case "$1" in
  --version)
    echo "Flatpak 1.15.6"
    exit 0
    ;;
  remotes)
    if [ "$2" = "--user" ]; then
      echo "flathub"
      exit 0
    fi
    exit 1
    ;;
  list)
    printf '%s\\t%s\\t%s\\t%s\\t%s\\n' "org.gimp.GIMP" "GIMP" "2.10.38" "stable" "flathub"
    exit 0
    ;;
  remote-ls)
    printf '%s\\t%s\\t%s\\n' "org.mozilla.firefox" "132.0" "stable"
    exit 0
    ;;
  info)
    echo "[Context]"
    echo "shared=network;"
    exit 0
    ;;
  install)
    echo "Installing 1/1 42%"
    echo "Installing 1/1 100%"
    exit 0
    ;;
  *)
    exit 0
    ;;
esac
"""


class ParseTests(unittest.TestCase):
    def test_parse_installed(self):
        output = "org.gimp.GIMP\tGIMP\t2.10.38\tstable\tflathub\n"
        records = parse_installed(output, "user")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].app_id, "org.gimp.GIMP")
        self.assertEqual(records[0].name, "GIMP")
        self.assertEqual(records[0].installation, "user")

    def test_parse_installed_skips_incomplete_rows(self):
        self.assertEqual(parse_installed("broken\n", "user"), [])

    def test_parse_updates_deduplicates(self):
        output = "org.mozilla.firefox\t132.0\tstable\norg.mozilla.firefox\t132.0\tstable\n"
        records = parse_updates(output)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].version, "132.0")

    def test_choose_installation_prefers_user(self):
        self.assertEqual(choose_installation(("flathub",), ("flathub",)), "user")
        self.assertEqual(choose_installation((), ("flathub",)), "system")
        self.assertIsNone(choose_installation((), ()))


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        directory = Path(self.temp.name)
        executable = directory / "flatpak"
        executable.write_text(FAKE_FLATPAK, encoding="utf-8")
        executable.chmod(0o755)
        self.original_path = os.environ["PATH"]
        os.environ["PATH"] = str(directory)
        self.flatpak = Flatpak()

    def tearDown(self):
        os.environ["PATH"] = self.original_path
        self.temp.cleanup()

    def test_status_reads_version_and_remotes(self):
        status = self.flatpak.status()
        self.assertTrue(status.available)
        self.assertIn("1.15.6", status.version)
        self.assertEqual(status.flathub_installation, "user")
        self.assertEqual(status.user_remotes, ("flathub",))

    def test_installed_apps(self):
        records = self.flatpak.installed()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].app_id, "org.gimp.GIMP")
        self.assertEqual(records[0].version, "2.10.38")

    def test_updates(self):
        self.flatpak.status()
        records = self.flatpak.updates()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].app_id, "org.mozilla.firefox")
        self.assertEqual(records[0].version, "132.0")

    def test_permissions(self):
        self.assertIn("shared=network;", self.flatpak.permissions("org.gimp.GIMP"))

    def test_install_command_uses_flathub_scope(self):
        self.flatpak.status()
        task = self.flatpak.install_task("org.gimp.GIMP")
        self.assertIn("install", task.command)
        self.assertIn("--user", task.command)
        self.assertIn("--noninteractive", task.command)
        self.assertEqual(task.command[-2:], ["flathub", "org.gimp.GIMP"])

    def test_install_requires_flathub(self):
        self.flatpak._status = FlatpakStatus(True, "Flatpak 1.15.6", False)
        with self.assertRaises(FlatpakError):
            self.flatpak.install_task("org.gimp.GIMP")

    def test_uninstall_command_uses_installation(self):
        task = self.flatpak.uninstall_task("org.gimp.GIMP", "system")
        self.assertIn("--system", task.command)
        self.assertEqual(task.command[-1], "org.gimp.GIMP")

    def test_streaming_task(self):
        self.flatpak.status()
        task = self.flatpak.install_task("org.gimp.GIMP")
        lines = []
        code = task.run(lines.append)
        self.assertEqual(code, 0)
        self.assertTrue(any("42%" in line for line in lines))
        self.assertTrue(any("100%" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
