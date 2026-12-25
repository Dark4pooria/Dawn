"""Fetching things from the web."""
import hashlib
import http.client
import io
import re
import ssl
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from .problems import Problem

TIMEOUT = 20  # seconds without an answer
BLOCK = 1 << 18
_trusted = None


def secure(address: str) -> bool:
    return address.lower().startswith("https://")


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, to):
        return super().redirect_request(request, fp, code, message, headers, to) if secure(to) else None


def open_(address: str, **headers):
    global _trusted
    if not secure(address):
        raise Problem("Dawn only downloads over a secure connection, and this link isn’t one.", "network")
    _trusted = _trusted or ssl.create_default_context()
    opener = urllib.request.build_opener(_Redirects, urllib.request.HTTPSHandler(context=_trusted))
    try:
        return opener.open(urllib.request.Request(address, headers={"User-Agent": "Dawn", **headers}), timeout=TIMEOUT)
    except urllib.error.HTTPError as e:
        with e:
            raise _in_words(e) from None
    except (OSError, http.client.HTTPException):
        raise _no_answer(address) from None


def _in_words(e: urllib.error.HTTPError) -> Problem:
    if e.code in (403, 429):
        try:
            again = time.strftime(" after %H:%M", time.localtime(int(e.headers["X-RateLimit-Reset"]) + 60))
        except (KeyError, TypeError, ValueError, OSError, OverflowError):
            again = " in a few minutes"
        return Problem(f"The site is limiting requests right now. Try again{again}.", "limit")
    if e.code in (404, 410):
        return Problem("This project doesn’t exist, or it’s private.", "missing")
    return Problem(f"The site answered with an error ({e.code}). Try again later.", "network")


def _no_answer(address: str) -> Problem:
    return Problem(f"Couldn’t reach {re.sub(r'^https?://|/.*$', '', address)}. Check your internet connection, then try again.", "network")


def _read(answer, size: int) -> bytes:
    try:
        return answer.read(size)
    except (OSError, http.client.HTTPException):
        raise Problem("The connection broke, so nothing was changed. Try again.", "network") from None


def get(address: str, limit=20_000_000, **headers) -> bytes:
    with open_(address, **headers) as answer:
        data = b""
        while more := _read(answer, BLOCK):
            data += more
            if len(data) > limit:
                raise Problem("The site’s answer is far too long. Try again later.", "network")
        return data


def download(file, to: Path, show, stop) -> None:
    """Save a releases.File, and keep it only if it's exactly the one the site has. show(bytes so far)."""
    got, checksum = 0, hashlib.sha256()
    try:
        with open_(file.url) as answer, open(to, "wb") as out:
            promised = file.size if file.size is not None else answer.length
            while data := _read(answer, BLOCK):
                stop()
                got += len(data)
                if promised is not None and got > promised:
                    break
                checksum.update(data)
                out.write(data)
                show(got)
        if promised is not None and got != promised or file.sha256 and checksum.hexdigest() != file.sha256:
            raise Problem("The download didn’t arrive in one piece, so nothing was changed. Try again.", "network")
    except BaseException:
        to.unlink(missing_ok=True)
        raise


class _Parts(io.RawIOBase):
    """A file on the web that is read in parts."""

    def __init__(self, address: str):
        self._address, self._at, self._start, self._data = address, 0, 0, b""
        with self._ask(0, 0) as answer:
            self._address = answer.geturl()  # where the site sent us on to
            self._size = int(re.fullmatch(r"bytes 0-0/(\d+)", answer.headers.get("Content-Range") or "")[1])

    def _ask(self, first, last):
        answer = open_(self._address, Range=f"bytes={first}-{last}")
        if answer.status != 206:
            answer.close()
            raise Problem("This site can’t send a file in parts.", "whole")
        return answer

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self._at

    def seek(self, offset, whence=0):
        self._at = max(0, offset + (0, self._at, self._size)[whence])
        return self._at

    def readinto(self, buffer):
        wanted = min(len(buffer), self._size - self._at)
        if wanted <= 0:
            return 0
        if not self._start <= self._at <= self._at + wanted <= self._start + len(self._data):
            self._start = max(0, min(self._at, self._size - BLOCK))  # the list is at the end, so take the whole end at once
            end = min(self._size, max(self._at + wanted, self._start + BLOCK))
            with self._ask(self._start, end - 1) as answer:
                self._data = _read(answer, end - self._start)
        piece = self._data[self._at - self._start:][:wanted]
        buffer[:len(piece)] = piece
        self._at += len(piece)
        return len(piece)


def remote_zip(address: str) -> zipfile.ZipFile:
    """A ZIP on the web, for looking at its list of files."""
    try:
        return zipfile.ZipFile(_Parts(address))
    except (zipfile.BadZipFile, TypeError, ValueError):
        raise Problem("This file’s contents can only be seen after downloading it.", "whole") from None
