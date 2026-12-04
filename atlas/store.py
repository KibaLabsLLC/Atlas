from __future__ import annotations

import codecs
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

FLATHUB_REPOSITORY = "https://flathub.org/repo/flathub.flatpakrepo"


@dataclass(frozen=True)
class InstalledApp:
    app_id: str
    name: str
    version: str
    branch: str
    origin: str
    installation: str


@dataclass(frozen=True)
class AppUpdate:
    app_id: str
    version: str
    branch: str


@dataclass(frozen=True)
class FlatpakStatus:
    available: bool
    version: str
    sandboxed: bool
    user_remotes: tuple[str, ...] = ()
    system_remotes: tuple[str, ...] = ()
    error: str = ""

    @property
    def flathub_installation(self) -> str | None:
        if "flathub" in self.user_remotes:
            return "user"
        if "flathub" in self.system_remotes:
            return "system"
        return None


class FlatpakError(RuntimeError):
    pass


def parse_installed(output: str, installation: str) -> list[InstalledApp]:
    records = []
    for line in output.splitlines():
        parts = [part.strip() for part in line.split("\t")]
        if len(parts) < 5 or not parts[0]:
            continue
        app_id, name, version, branch, origin = parts[:5]
        records.append(
            InstalledApp(
                app_id=app_id,
                name=name or app_id,
                version=version,
                branch=branch,
                origin=origin,
                installation=installation,
            )
        )
    return records


def parse_updates(output: str) -> list[AppUpdate]:
    records = []
    seen = set()
    for line in output.splitlines():
        parts = [part.strip() for part in line.split("\t")]
        if not parts or not parts[0] or parts[0] in seen:
            continue
        seen.add(parts[0])
        records.append(
            AppUpdate(
                app_id=parts[0],
                version=parts[1] if len(parts) > 1 else "",
                branch=parts[2] if len(parts) > 2 else "",
            )
        )
    return records


def choose_installation(user_remotes: Sequence[str], system_remotes: Sequence[str]) -> str | None:
    if "flathub" in user_remotes:
        return "user"
    if "flathub" in system_remotes:
        return "system"
    return None


class FlatpakTask:
    def __init__(self, command: Sequence[str], environment: dict[str, str]) -> None:
        self.command = list(command)
        self.environment = environment
        self.process: subprocess.Popen[str] | None = None
        self.cancelled = False

    def run(self, on_line: Callable[[str], None]) -> int:
        try:
            self.process = subprocess.Popen(
                self.command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                env=self.environment,
            )
        except OSError as error:
            raise FlatpakError(str(error)) from error
        stream = self.process.stdout
        if stream is None:
            return self.process.wait()
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        buffer = ""
        while True:
            chunk = os.read(stream.fileno(), 512)
            if not chunk:
                break
            buffer += decoder.decode(chunk)
            parts = re.split(r"[\r\n]+", buffer)
            buffer = parts.pop()
            for part in parts:
                cleaned = part.strip()
                if cleaned:
                    on_line(cleaned)
        buffer += decoder.decode(b"", final=True)
        if buffer.strip():
            on_line(buffer.strip())
        code = self.process.wait()
        stream.close()
        return code

    def cancel(self) -> None:
        self.cancelled = True
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()


class Flatpak:
    def __init__(self) -> None:
        self.sandboxed = Path("/.flatpak-info").exists()
        host_spawn = shutil.which("flatpak-spawn")
        flatpak = shutil.which("flatpak")
        if self.sandboxed and host_spawn:
            self._prefix = [host_spawn, "--host", "flatpak"]
        elif flatpak:
            self._prefix = [flatpak]
        else:
            self._prefix = []
        self.environment = dict(os.environ)
        self.environment["LC_ALL"] = "C.UTF-8"
        self.environment.setdefault("LANG", "C.UTF-8")
        self._status: FlatpakStatus | None = None

    @property
    def available(self) -> bool:
        return bool(self._prefix)

    def command(self, arguments: Sequence[str]) -> list[str]:
        return [*self._prefix, *arguments]

    def _run(
        self,
        arguments: Sequence[str],
        timeout: float = 30.0,
    ) -> subprocess.CompletedProcess[str]:
        if not self._prefix:
            return subprocess.CompletedProcess(
                arguments, 127, "", "The app service is not available on this device."
            )
        try:
            return subprocess.run(
                self.command(arguments),
                capture_output=True,
                check=False,
                text=True,
                timeout=timeout,
                env=self.environment,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise FlatpakError(str(error)) from error

    def _remotes(self, scope: str) -> tuple[str, ...]:
        result = self._run(["remotes", f"--{scope}", "--columns=name"], timeout=10)
        if result.returncode != 0:
            return ()
        return tuple(line.strip() for line in result.stdout.splitlines() if line.strip())

    def status(self) -> FlatpakStatus:
        if not self.available:
            self._status = FlatpakStatus(
                available=False,
                version="",
                sandboxed=self.sandboxed,
                error="The app service is not available on this device.",
            )
            return self._status
        version = self._run(["--version"], timeout=10)
        if version.returncode != 0:
            self._status = FlatpakStatus(
                available=False,
                version="",
                sandboxed=self.sandboxed,
                error=(version.stderr or "The app service could not be started.").strip(),
            )
            return self._status
        self._status = FlatpakStatus(
            available=True,
            version=version.stdout.strip(),
            sandboxed=self.sandboxed,
            user_remotes=self._remotes("user"),
            system_remotes=self._remotes("system"),
        )
        return self._status

    def installed(self) -> list[InstalledApp]:
        records: dict[str, InstalledApp] = {}
        for scope in ("user", "system"):
            result = self._run(
                [
                    "list",
                    f"--{scope}",
                    "--app",
                    "--columns=application,name,version,branch,origin",
                ],
                timeout=30,
            )
            if result.returncode != 0:
                continue
            for record in parse_installed(result.stdout, scope):
                records.setdefault(record.app_id, record)
        return sorted(records.values(), key=lambda record: record.name.lower())

    def updates(self) -> list[AppUpdate]:
        status = self._status or self.status()
        scopes = [
            scope
            for scope in ("user", "system")
            if getattr(status, f"{scope}_remotes")
        ]
        if not scopes:
            scopes = [""]
        records: dict[str, AppUpdate] = {}
        for scope in scopes:
            arguments = ["remote-ls"]
            if scope:
                arguments.append(f"--{scope}")
            arguments += ["--updates", "--app", "--columns=application,version,branch"]
            result = self._run(arguments, timeout=30)
            if result.returncode != 0:
                continue
            for record in parse_updates(result.stdout):
                records.setdefault(record.app_id, record)
        return sorted(records.values(), key=lambda record: record.app_id.lower())

    def permissions(self, app_id: str) -> str:
        result = self._run(["info", "--show-permissions", app_id], timeout=15)
        if result.returncode != 0:
            return ""
        return result.stdout.strip()

    def _flathub_scope(self) -> str | None:
        status = self._status or self.status()
        return status.flathub_installation

    def install_task(self, app_id: str) -> FlatpakTask:
        scope = self._flathub_scope()
        if scope is None:
            raise FlatpakError(
                "The app catalogue is not connected. Connect it from the Atlas menu."
            )
        return FlatpakTask(
            self.command(
                [
                    "install",
                    f"--{scope}",
                    "--noninteractive",
                    "-y",
                    "flathub",
                    app_id,
                ]
            ),
            self.environment,
        )

    def uninstall_task(self, app_id: str, installation: str) -> FlatpakTask:
        arguments = ["uninstall"]
        if installation:
            arguments.append(f"--{installation}")
        arguments += ["--noninteractive", "-y", app_id]
        return FlatpakTask(self.command(arguments), self.environment)

    def update_task(self, app_id: str, installation: str) -> FlatpakTask:
        arguments = ["update"]
        if installation:
            arguments.append(f"--{installation}")
        arguments += ["--noninteractive", "-y", app_id]
        return FlatpakTask(self.command(arguments), self.environment)

    def update_all_task(self) -> FlatpakTask:
        return FlatpakTask(
            self.command(["update", "--noninteractive", "-y"]),
            self.environment,
        )

    def add_flathub_task(self) -> FlatpakTask:
        return FlatpakTask(
            self.command(
                [
                    "remote-add",
                    "--if-not-exists",
                    "--user",
                    "flathub",
                    FLATHUB_REPOSITORY,
                ]
            ),
            self.environment,
        )

    def run_app(self, app_id: str) -> None:
        if not self.available:
            raise FlatpakError("The app service is not available on this device.")
        try:
            subprocess.Popen(
                self.command(["run", app_id]),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
                env=self.environment,
            )
        except OSError as error:
            raise FlatpakError(str(error)) from error
