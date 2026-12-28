"""What a project has released, and which file is the one for this PC."""
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import quote, unquote, urlsplit

from . import net
from .links import Repo
from .problems import Problem

ARCHIVE = re.compile(r"\.(zip|rar|7z)$", re.I)
_OTHERS = (r"linux|ubuntu|debian|steamdeck|flatpak|appimage|mac(?:os)?|osx|darwin|apple|ios|android|arm64|aarch64|armv\d|arm"
           r"|src|source|diagnostics?|symbols?|pdb|debug|noavx2?|pgo|sha256|checksums?")
OTHERS = re.compile(rf"(?<![a-z])(?:{_OTHERS})(?![a-z])|^update-", re.I)
WINDOWS = re.compile(r"(?<![a-z])(?:windows|win(?:32|64)?|x64|x86_64|msvc)(?![a-z])", re.I)
NIGHTLY = re.compile(r"nightly|daily|continuous", re.I)


@dataclass(frozen=True)
class File:
    name: str
    url: str
    size: int | None
    sha256: str | None
    changed: str  # when it was put there; the same release can get a new file


@dataclass(frozen=True)
class Release:
    version: str
    title: str
    date: str
    test: bool
    files: tuple[File, ...]
    notes: str = ""  # as the project wrote them; notes.py makes them readable


@dataclass(frozen=True)
class Choice:
    release: Release
    file: File | None  # None: the person has to say which of the options is theirs
    options: tuple[File, ...]
    earlier: tuple[Release, ...] = ()  # the ones before it, newest first


def shown(version: str) -> str:
    return re.sub(r"^v(?=\d+\.\d)", "", version)


def seconds(date: str) -> float:
    return datetime.fromisoformat(date).timestamp()


def shape(name: str) -> str:
    """A file's name without what changes from one version to the next."""
    return re.sub(r"\d+(?:\.\d+)*|(?<![a-z])[0-9a-f]{7,40}(?![a-z])", "#", name.lower())


def pick(found: list[Release], wanted: str | None) -> Choice:
    newest_first = sorted(found, key=lambda r: r.date, reverse=True)
    nightly = lambda r: bool(NIGHTLY.search(f"{r.version} {r.title}"))
    for kind in (lambda r: not r.test, lambda r: r.test and not nightly(r), lambda r: r.test):
        same = list(filter(kind, newest_first))
        for i, release in enumerate(same):
            options = tuple(f for f in release.files if ARCHIVE.search(f.name) and not OTHERS.search(f.name))
            if options:
                return Choice(release, _one(options, wanted), options, tuple(same[i + 1:]))
    raise Problem("This project has no ZIP for Windows in its releases." if found else "This project has no releases yet.", "nothing")


def _one(options, wanted) -> File | None:
    named = [f for f in options if WINDOWS.search(f.name)]
    remembered = [f for f in options if shape(f.name) == wanted]
    for left in (remembered, options, named):
        if len(left) == 1:
            return left[0]
    return None


# Asking the sites

def feed(repo: Repo) -> str | None:
    """GitHub's news feed of a project's releases. Unlike its other answers, it may be read as often as we like."""
    return f"{repo.page}/releases.atom" if repo.kind == "github" else None


def feed_mark(answer: bytes) -> str:
    """Changes whenever a release is added, changed or removed."""
    entries = answer.partition(b"<entry>")[2]
    return hashlib.sha256(b"".join(re.findall(rb"<(?:id|updated)>[^<]*", entries))).hexdigest()


def address(repo: Repo) -> str:
    if repo.kind == "github":
        return f"https://api.github.com/repos/{repo.path}/releases?per_page=100"
    if repo.kind == "gitlab":
        return f"https://{repo.host}/api/v4/projects/{quote(repo.path, safe='')}/releases?per_page=30"
    return f"https://{repo.host}/api/v1/repos/{repo.path}/releases?limit=30"


def read(repo: Repo, answer: bytes) -> list[Release]:
    try:
        entries = json.loads(answer)
        if not isinstance(entries, list):
            raise TypeError
        return [_gitlab(e) if repo.kind == "gitlab" else _github(e) for e in entries
                if not e.get("draft") and not e.get("upcoming_release")]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Problem(f"{repo.host} gave an answer that Dawn doesn’t understand. Try again later.", "network") from None


def _github(entry) -> Release:  # Codeberg answers in the same words
    files = []
    for f in entry["assets"]:
        if f.get("state", "uploaded") == "uploaded" and net.secure(f["browser_download_url"]):
            digest = re.fullmatch(r"sha256:([0-9a-f]{64})", f.get("digest") or "")
            files.append(File(f["name"], f["browser_download_url"], int(f["size"]), digest and digest[1], f.get("updated_at") or f["created_at"]))
    return _release(entry, entry["published_at"], bool(entry["prerelease"]), files)


def _gitlab(entry) -> Release:
    files = []
    for f in entry["assets"]["links"]:
        url = f.get("direct_asset_url") or f["url"]
        name = f["name"] if ARCHIVE.search(f["name"]) else unquote(urlsplit(url).path.rpartition("/")[2])
        if net.secure(url):
            files.append(File(name, url, None, None, entry["released_at"]))
    return _release(entry, entry["released_at"], False, files)


def _release(entry, date, test, files) -> Release:
    version = entry["tag_name"]
    if not (isinstance(version, str) and isinstance(date, str)):
        raise TypeError
    notes = entry.get("body") or entry.get("description")  # GitLab calls it the description
    return Release(version, entry.get("name") or version, date, test, tuple(files), notes if isinstance(notes, str) else "")
