"""What's inside a downloaded ZIP, and putting it over what's in a program's folder."""
import ctypes
import os
import re
import shutil
import stat
import subprocess
import time
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

from .problems import Problem, Stopped

TAR = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tar.exe")  # comes with Windows; knows RAR and 7z
NEW = ".dawn-new"  # inside the program's folder, so moving the files into place is instant
SPARE = 50_000_000  # bytes to leave free on the drive
BLOCK = 1 << 20
AT_ONCE = 12  # files read together: the virus scanner makes each one wait, so this is over ten times as fast
MAC_EXTRAS = re.compile(r"(?:^|/)(?:__MACOSX(?:/|$)|\.DS_Store$)")
BAD_PART = re.compile(r'\.{1,2}|.*[<>:"|?*\x00-\x1f].*|.*[. ]', re.S)  # Windows would read these as something else
DAMAGED = "The downloaded file is damaged, so nothing was changed. Try again."


@dataclass(frozen=True)
class Item:
    path: str  # where it goes in the program's folder, with / between folders
    size: int
    crc: int
    source: object


@dataclass(frozen=True)
class Contents:
    items: tuple[Item, ...]
    folders: tuple[str, ...]


def long(path) -> str:
    """The way of writing a path that Windows doesn't limit to 260 letters."""
    full = os.path.abspath(path)
    if full.startswith("\\\\?\\"):
        return full
    return "\\\\?\\UNC" + full[1:] if full.startswith("\\\\") else "\\\\?\\" + full


# What's in it

def _tidy(name: str) -> str:
    name = name.replace("\\", "/")
    parts = name.rstrip("/").split("/")
    if not all(parts) or any(BAD_PART.fullmatch(p) for p in parts):
        raise Problem("This ZIP has a file with an unsafe name, so Dawn won’t unpack it.")
    return "/".join(parts)


def root(files, folders) -> str:
    """The part of every path that is just the root folder: "kart-racer/", or "" when there is none."""
    front = ""
    while files:
        tops = {name[len(front):].partition("/") for name in (*files, *folders) if len(name) >= len(front)}
        names = {top for top, _, _ in tops if top}
        if len(names) != 1 or any("/" not in name[len(front):] for name in files):
            break
        front += names.pop() + "/"
    return front


def _arrange(files: dict, folders: list) -> Contents:
    """files: tidy name -> (size, crc, source)."""
    files = {n: f for n, f in files.items() if not MAC_EXTRAS.search(n)}
    folders = [n for n in folders if not MAC_EXTRAS.search(n)]
    front = len(root(files, folders))
    items = {n[front:].lower(): Item(n[front:], *f) for n, f in files.items()}  # Windows sees A.txt and a.txt as one
    return Contents(tuple(items.values()), tuple(n[front:] for n in folders if n[front:]))


def contents(z: zipfile.ZipFile) -> Contents:
    files, folders = {}, []
    for info in z.infolist():
        name = _tidy(info.filename)
        if info.filename.endswith(("/", "\\")):
            folders.append(name)
        else:
            files[name] = info.file_size, info.CRC, info
    return _arrange(files, folders)


def setup_in(items) -> str | None:
    """The Setup that has to run after an update, for programs that are a kit which builds the game."""
    return next((i.path for i in items if re.fullmatch(r"[^/]*setup[^/]*\.exe", i.path, re.I)), None)


# Comparing with the folder

def _crc(path, tick) -> int:
    crc = 0
    with open(path, "rb") as f:
        while data := f.read(BLOCK):
            crc = zlib.crc32(data, crc)
            tick()
    return crc


def _size(path) -> int | None:
    try:
        about = os.stat(path)
    except OSError:
        return None
    return about.st_size if stat.S_ISREG(about.st_mode) else None


def _is_same(item: Item, folder: Path, tick) -> bool:
    path = long(folder / item.path)
    return _size(path) == item.size and _crc(path, tick) == item.crc


def _each_same(items, folder: Path, tick):
    """For every item, in order, whether the folder has exactly that file."""
    readers = ThreadPoolExecutor(AT_ONCE)
    try:
        yield from readers.map(lambda item: _is_same(item, folder, tick), items)
    finally:
        readers.shutdown(cancel_futures=True)


def same(what: Contents, folder: Path, tick) -> bool:
    """Whether the folder already holds exactly this version. Looks at sizes first, because that's quick."""
    if any(_size(long(folder / i.path)) != i.size for i in what.items):
        return False
    return all(_each_same(sorted(what.items, key=lambda i: ("/" in i.path, i.size)), folder, tick))


def program_date(what: Contents, folder: Path) -> float | None:
    """The date of the newest .exe in the folder that also comes with the ZIP."""
    dates = []
    for item in what.items:
        if "/" not in item.path and item.path.lower().endswith(".exe"):
            try:
                dates.append(os.stat(long(folder / item.path)).st_mtime)
            except OSError:
                pass
    return max((d for d in dates if d > 946_684_800), default=None)  # before 2000 means the date wasn't kept


def deeper(what: Contents, folder: Path) -> Path | None:
    """The folder inside this one that really holds the program, when nothing of it is here."""
    programs = [i.path for i in what.items if "/" not in i.path and i.path.lower().endswith(".exe")]
    if not programs or any(_size(long(folder / i.path)) is not None for i in what.items if "/" not in i.path):
        return None
    level = [folder]
    for _ in range(2):
        level = [Path(e.path) for f in level for e in _folders_in(f)][:500]
        for inner in level:
            if any((inner / name).is_file() for name in programs):
                return inner
    return None


def _folders_in(folder: Path):
    try:
        return [e for e in os.scandir(folder) if e.is_dir(follow_symlinks=False)]
    except OSError:
        return []


# Putting it in

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateFileW.restype = wintypes.HANDLE
_k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
IN_USE = (32, 33)


def _in_use(path: str) -> bool:
    """Whether another program has the file open in a way that stops it from being replaced."""
    write_and_delete, share_all, existing = 0x40010000, 7, 3
    handle = _k32.CreateFileW(path, write_and_delete, share_all, None, existing, 0, None)
    if handle != wintypes.HANDLE(-1).value:
        _k32.CloseHandle(handle)
        return False
    return ctypes.get_last_error() in IN_USE


def free(folder: Path) -> int:
    return shutil.disk_usage(folder).free


def _need_room(folder: Path, size: int) -> None:
    missing = size + SPARE - free(folder)
    if missing > 0:
        raise Problem(f"There isn’t enough room on {folder.drive or 'the drive'}. Free up {max(1, round(missing / 1e6))} MB, then try again.")


def remove(folder) -> None:
    def writable(function, path, _):
        os.chmod(path, stat.S_IWRITE)
        function(path)
    if os.path.lexists(long(folder)):
        shutil.rmtree(long(folder), onexc=writable)


def install(archive: Path, folder: Path, show, stop) -> Contents:
    """show(fraction) as it goes along. stop() raises Stopped to end it, which works until files start moving into place."""
    new = folder / NEW
    remove(new)
    try:
        if zipfile.is_zipfile(archive):
            try:
                what, ready = _unpack_zip(archive, folder, new / "files", show, stop)
            except NotImplementedError:  # a rare way of packing that only Windows' own tool knows
                remove(new)
                what, ready = _unpack_other(archive, folder, new / "files", show, stop)
        elif archive.suffix.lower() == ".zip":
            raise Problem(DAMAGED)
        else:
            what, ready = _unpack_other(archive, folder, new / "files", show, stop)
        if not what.items:
            raise Problem("There is nothing in the downloaded file.")
        _check_open(ready, folder)
        stop()
        for name in what.folders:
            os.makedirs(long(folder / name), exist_ok=True)
        for n, (path, source) in enumerate(ready, 1):
            _move(source, long(folder / path))
            show(0.95 + 0.05 * n / len(ready))
        show(1.0)
        return what
    finally:
        remove(new)


def _check_open(ready, folder: Path) -> None:
    for path, _ in ready:
        if _in_use(long(folder / path)):
            raise Problem(f"Close the program first: {path.rpartition('/')[2]} is in use. Then try again.", "open")


def _unpack_zip(archive, folder, into, show, stop):
    try:
        with zipfile.ZipFile(archive) as z:
            what = contents(z)
            total = sum(i.size for i in what.items) or 1
            wanted, done = [], 0
            for item, is_same in zip(what.items, _each_same(what.items, folder, stop)):
                stop()
                if not is_same:
                    wanted.append(item)
                done += item.size
                show(0.3 * done / total)
            _check_open([(i.path, None) for i in wanted], folder)
            _need_room(folder, sum(i.size for i in wanted))
            total, done, ready = sum(i.size for i in wanted) or 1, 0, []
            for item in wanted:
                to = long(into / item.path)
                os.makedirs(os.path.dirname(to), exist_ok=True)
                with z.open(item.source) as packed, open(to, "wb") as out:
                    while data := packed.read(BLOCK):
                        stop()
                        out.write(data)
                        done += len(data)
                        show(0.3 + 0.65 * done / total)
                _set_date(to, item.source.date_time)
                ready.append((item.path, to))
            return what, ready
    except (zipfile.BadZipFile, zlib.error, EOFError):
        raise Problem(DAMAGED) from None
    except RuntimeError as e:
        if isinstance(e, NotImplementedError):
            raise
        raise Problem("This ZIP is locked with a password, so Dawn can’t unpack it.") from None


def _set_date(path, date) -> None:
    try:
        when = time.mktime((*date, 0, 0, -1))
        os.utime(path, (when, when))
    except (ValueError, OverflowError, OSError):
        pass  # some ZIPs hold dates that don't exist


def _unpack_other(archive, folder, into, show, stop):
    """RAR, 7z and unusual ZIPs, with the unpacker that comes with Windows. It refuses paths that lead elsewhere."""
    _need_room(folder, archive.stat().st_size * 3)
    os.makedirs(long(into))
    tool = subprocess.Popen([TAR, "-xf", str(archive), "-C", str(into)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        while tool.poll() is None:
            stop()
            time.sleep(0.05)
    except Stopped:
        tool.kill()
        tool.wait()
        raise
    if tool.returncode:
        raise Problem("Windows couldn’t unpack the downloaded file, so nothing was changed. It may be damaged or locked with a password.")
    files, folders, top = {}, [], long(into)
    for place, inner, names in os.walk(top):
        near = os.path.relpath(place, top).replace("\\", "/").removeprefix(".").removeprefix("/")
        folders += [_tidy(f"{near}/{n}" if near else n) for n in inner]
        for name in names:
            path = os.path.join(place, name)
            if not os.path.islink(path):
                files[_tidy(f"{near}/{name}" if near else name)] = os.path.getsize(path), 0, path
    show(0.95)
    what = _arrange(files, folders)
    return what, [(i.path, i.source) for i in what.items]


def _move(source: str, to: str) -> None:
    os.makedirs(os.path.dirname(to), exist_ok=True)
    if os.path.exists(to) and not os.access(to, os.W_OK):
        os.chmod(to, stat.S_IWRITE)
    for tries in range(20, -1, -1):  # a virus scanner may be looking at the new file for a moment
        try:
            return os.replace(source, to)
        except PermissionError:
            if not tries:
                raise
            time.sleep(0.1)
