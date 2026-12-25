"""Repository links, and what to call the program in a folder."""
import re
from dataclasses import dataclass
from pathlib import PureWindowsPath
from urllib.parse import urlsplit

from .problems import Problem

SITES = {"github.com": "github", "gitlab.com": "gitlab", "codeberg.org": "forgejo"}
PART = re.compile(r"(?!\.+$)[\w.-]+", re.ASCII)


@dataclass(frozen=True)
class Repo:
    kind: str  # github, gitlab or forgejo
    host: str
    path: str  # owner/name, on GitLab maybe with groups in between

    @property
    def owner(self) -> str:
        return self.path.rpartition("/")[0]

    @property
    def name(self) -> str:
        return self.path.rpartition("/")[2]

    @property
    def page(self) -> str:
        return f"https://{self.host}/{self.path}"


def parse(link: str) -> Repo:
    text = link.strip()
    if not text:
        raise Problem("Paste the link of the program’s page, for example github.com/owner/name.", "link")
    try:
        address = urlsplit(text if "://" in text else f"https://{text}")
        host = address.netloc.lower().removeprefix("www.")
    except ValueError:
        host = ""
    kind = SITES.get(host)
    if not kind or address.scheme not in ("http", "https"):
        raise Problem("Dawn can read GitHub, GitLab and Codeberg links, and this isn’t one.", "link")
    parts = [p for p in address.path.split("/") if p]
    parts = parts[:parts.index("-")] if kind == "gitlab" and "-" in parts else parts if kind == "gitlab" else parts[:2]
    if len(parts) < 2 or not all(PART.fullmatch(p) for p in parts):
        raise Problem("That link doesn’t lead to a project. It should look like github.com/owner/name.", "link")
    return Repo(kind, host, "/".join(parts).removesuffix(".git"))


# Naming. Many folders are called "Recomp", "V2" or "BK-Setup", and the game's own name is a folder or two above.

EXTRAS = re.compile(r"recomp\w*|setup|builder|build|installer|portable|release|windows|win(?:32|64)|x86_64|x64|x86"
                    r"|v?\d+(?:\.\d+)+\S*|\bv\d+\b", re.I)
COLLECTIONS = re.compile(r"\b(?:pc|games?|programs?|files|x86|apps?|tools?|emulators?|portable|downloads?|desktop)\b", re.I)


def _without(pattern, name: str) -> str:
    return re.sub(r"[\s_()-]+", " ", pattern.sub(" ", name)).strip()


def _spaced(name: str) -> str:
    """NightHarbour is Night Harbour."""
    return name if " " in name else re.sub(r"(?<=[a-z])(?=[A-Z0-9])", " ", name)


def name_for(folder: str, project: str) -> str:
    names = [p for p in reversed(PureWindowsPath(folder).parts[1:])]
    own = ""
    for name in names:
        bare = _without(EXTRAS, name)
        if not _without(COLLECTIONS, name):
            break  # a folder that holds all the games
        if bare == _without(re.compile(r"(?!)"), name):  # nothing extra in it, so a person named it
            return _spaced(name) if name == names[0] else name
        own = own or bare
    return _spaced(own) or project
