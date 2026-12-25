"""Keeping Dawn itself up to date, from its own releases on GitHub.

A newer version is downloaded quietly. It's put in when the person presses Restart, or else when they close Dawn.
"""
import ctypes
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from . import VERSION, net
from .problems import Problem, in_words
from .releases import File

RELEASES = "https://github.com/Dark4pooria/Dawn/releases/"
ABOUT = "latest/download/update.json"  # made by .github/workflows/build.yml. GitHub's API only answers 60 questions an hour
SETUP = "DawnSetup.exe"
INSTALLED = "installed-files.txt"  # the installer puts it beside Dawn.exe
LIMIT = 500_000_000  # bytes
NOT_READY = "The newest Dawn isn’t ready to download yet. Try again later."


def shutting_down() -> bool:
    return bool(ctypes.windll.user32.GetSystemMetrics(0x2000))


def _number(version: str) -> tuple[int, ...]:
    return tuple(map(int, version.split(".")))


def _newest() -> tuple[str, File]:
    try:
        about = json.loads(net.get(RELEASES + ABOUT, limit=100_000))
        version, sha256, size = re.fullmatch(r"\d+\.\d+\.\d+", about["version"])[0], re.fullmatch(r"[0-9a-f]{64}", about["sha256"])[0], about["size"]
        if not 0 < size <= LIMIT:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise Problem(NOT_READY) from None
    except Problem as e:
        raise Problem(NOT_READY) if e.code == "missing" else e from None
    return version, File(SETUP, f"{RELEASES}download/v{version}/{SETUP}", size, sha256, "")


class Itself:
    def __init__(self, folder: Path, app_dir: Path):
        self._folder, self._app_dir = folder, app_dir
        self._step, self._version, self._share, self._message = "", "", 0.0, ""
        self._ready, self._setup = "", None  # the version that's waiting to be put in, and its installer
        self._looking = threading.Lock()

    def view(self) -> dict:
        """step is "", looking, latest, downloading, ready or problem."""
        return {"step": self._step, "version": self._version, "share": self._share, "message": self._message, "ready": self._ready}

    def installed(self) -> bool:
        return (self._app_dir / INSTALLED).is_file()

    def look(self) -> None:
        if not self._looking.acquire(blocking=False):
            return
        self._step = "looking"
        threading.Thread(target=self._look, daemon=True).start()

    def _look(self):
        try:
            if not self.installed():
                raise Problem("This copy of Dawn wasn’t installed, so it can’t update itself.")
            version, file = _newest()
            if _number(version) <= _number(VERSION):
                self._step = "latest"
                return
            if version != self._ready:
                self._download(version, file)
            self._step = "ready"
        except Exception as e:
            self._message, self._step = in_words(e), "problem"
        finally:
            self._looking.release()

    def _download(self, version, file):
        self._version, self._share, self._step = version, 0.0, "downloading"
        self._folder.mkdir(parents=True, exist_ok=True)
        for old in self._folder.iterdir():  # what earlier updates left
            shutil.rmtree(old, ignore_errors=True)
        self._ready, self._setup = "", None
        to = Path(tempfile.mkdtemp(dir=self._folder)) / SETUP

        def show(got):
            self._share = got / file.size
        net.download(file, to, show, lambda: None)
        self._ready, self._setup = version, to

    def install(self, reopen=False) -> None:
        """Called when Dawn closes: its installer waits until it's gone, then puts the new version in its place."""
        if not self._setup or shutting_down():
            return
        how = ["/now", "/open"] if reopen else ["/silent", "/nodesktop"]  # a desktop shortcut that's there stays
        subprocess.Popen([str(self._setup), *how, f"/wait={os.getpid()}", f"/dir={self._app_dir}"], cwd=self._setup.parent)
