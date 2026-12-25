import os
import tempfile
import unittest
import zipfile
from pathlib import Path


def make_zip(path: Path, files: dict, folders=(), date=(2026, 12, 20, 10, 0, 0)) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name in folders:
            z.writestr(zipfile.ZipInfo(name, date), b"")
        for name, data in files.items():
            info = zipfile.ZipInfo(name, date)
            info.filename = name  # ZipInfo tidies the name up, and some of these must stay odd
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    return path


def put(folder: Path, files: dict) -> None:
    for name, data in files.items():
        to = folder / name
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_bytes(data)


def tree(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class FolderTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="dawn-test-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.folder = self.tmp / "game"
        self.folder.mkdir()
