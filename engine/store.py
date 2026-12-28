"""The list of programs and what Dawn knows about them, kept in one file."""
import contextlib
import json
import os
import shutil
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .problems import Problem


@dataclass
class Program:
    name: str
    folder: str
    link: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    kind: str | None = None  # the kind of file the person chose, when there were several
    installed: dict | None = None  # version, date and mark of what's in the folder, once that's known
    newest: dict | None = None  # version, date, title, options, and when it's clear which file: its mark, name, url, size, sha256
    compared: str | None = None  # mark of the version that the folder was last compared with
    own: float | None = None  # date of the program in the folder, from when it was compared
    hint: str | None = None  # a folder inside this one where the program really seems to be; "" once the person said no
    alone: bool = False  # "Update all" skips it
    setup: str | None = None  # the Setup that still has to run after an update
    feed: str | None = None
    asked: float = 0


GIVEN = ("name", "folder", "link", "kind", "alone")  # what the person gave or chose; the rest Dawn finds out itself


def write(file: Path, text: str) -> None:
    """This PC may stop at any moment, so the new file is complete on the disk before it takes the old one's place."""
    new = file.with_name(file.name + ".new")
    try:
        with open(new, "w", encoding="utf-8") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        os.replace(new, file)
    except OSError:
        with contextlib.suppress(OSError):
            new.unlink()
        raise


class Store:
    def __init__(self, file: Path):
        self._file, self._before = file, file.with_suffix(".before.json")
        self.programs: dict[str, Program] = {}
        self.checked, self.check_on_open = 0.0, True
        for source in (self._file, self._before):
            with contextlib.suppress(OSError, ValueError, TypeError, KeyError, AttributeError):
                self._read(source)
                self._good = source == self._file
                return
        self._good = False

    def _read(self, source: Path) -> None:
        saved = json.loads(source.read_text(encoding="utf-8"))
        known = {f.name for f in fields(Program)}
        found = [Program(**{k: v for k, v in p.items() if k in known}) for p in saved["programs"] if {"name", "folder", "link"} <= p.keys()]
        self.programs = {p.id: p for p in found}
        self.checked, self.check_on_open = float(saved.get("checked", 0)), bool(saved.get("check_on_open", True))

    def add(self, program: Program) -> Program:
        self.programs[program.id] = program
        return program

    def save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"programs": [asdict(p) for p in list(self.programs.values())], "checked": self.checked,
                           "check_on_open": self.check_on_open}, indent=1, ensure_ascii=False)
        if self._good:
            shutil.copyfile(self._file, self._before)
        write(self._file, text)
        self._good = True

    def save_copy(self, file: Path) -> int:
        """Only what the person gave: on another PC, or later on this one, the folders can hold something else."""
        lines = [{k: getattr(p, k) for k in GIVEN} for p in list(self.programs.values())]
        write(file, json.dumps({"programs": lines}, indent=1, ensure_ascii=False))
        return len(lines)

    @staticmethod
    def read_copy(file: Path) -> list:
        try:
            if file.stat().st_size > 5_000_000:
                raise ValueError
            lines = json.loads(file.read_text(encoding="utf-8-sig"))["programs"]
            if not isinstance(lines, list):
                raise TypeError
            return lines
        except (ValueError, KeyError, TypeError, RecursionError):
            raise Problem("That file isn’t a list that Dawn saved.") from None
