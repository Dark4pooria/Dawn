import hashlib
import http.server
import re
import threading
import time
import zipfile
from unittest import mock

from engine import net
from engine.problems import Problem, Stopped
from engine.releases import File
from tests.helpers import FolderTest, make_zip


def quiet(*_):
    pass


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        site = self.server
        site.asked.append((self.path, self.headers.get("Range")))
        code, headers, body = site.pages.get(self.path, (404, {}, b""))
        wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        if wanted and code == 200 and site.ranges:
            start, end = int(wanted[1]), int(wanted[2] or len(body) - 1)
            code, headers = 206, {**headers, "Content-Range": f"bytes {start}-{end}/{len(body)}"}
            body = body[start:end + 1]
        self.send_response(code)
        for name, value in {"Content-Length": str(len(body)), **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class NetTest(FolderTest):
    def setUp(self):
        super().setUp()
        self.site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        self.site.pages, self.site.asked, self.site.ranges = {}, [], True
        threading.Thread(target=self.site.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.site.server_close)
        self.addCleanup(self.site.shutdown)
        self.base = f"http://127.0.0.1:{self.site.server_port}"
        p = mock.patch.object(net, "secure", lambda address: address.startswith(self.base))
        p.start()
        self.addCleanup(p.stop)

    def page(self, path, body=b"", code=200, **headers):
        self.site.pages[path] = code, {k.replace("_", "-"): v for k, v in headers.items()}, body
        return self.base + path


class GetTests(NetTest):
    def test_only_https_is_opened_also_after_being_sent_on(self):
        with self.assertRaises(Problem):
            net.get("http://example.com/")
        with self.assertRaises(Problem):
            net.get(self.page("/a", code=302, Location="http://example.com/"))
        self.assertEqual(net.get(self.page("/b", code=302, Location=self.page("/c", b"here"))), b"here")

    def test_problems_are_in_plain_words(self):
        reset = time.time() + 600
        for code, headers, kind, says in ((404, {}, "missing", "doesn’t exist"), (500, {}, "network", "500"),
                                          (403, {"X_RateLimit_Remaining": "0", "X_RateLimit_Reset": str(int(reset))}, "limit", time.strftime("%H:%M", time.localtime(reset + 60)))):
            with self.assertRaises(Problem) as caught:
                net.get(self.page("/x", code=code, **headers))
            self.assertEqual(caught.exception.code, kind)
            self.assertIn(says, str(caught.exception))

    def test_no_connection(self):
        with mock.patch.object(net, "secure", lambda address: True), self.assertRaises(Problem) as caught:
            net.get("http://127.0.0.1:9/")
        self.assertEqual(caught.exception.code, "network")


class DownloadTests(NetTest):
    DATA = bytes(range(256)) * 3000

    def file(self, **changes):
        return File(**{"name": "a.zip", "url": self.page("/a.zip", self.DATA), "size": len(self.DATA),
                       "sha256": hashlib.sha256(self.DATA).hexdigest(), "changed": "", **changes})

    def test_downloads_and_shows_how_far(self):
        seen = []
        net.download(self.file(), self.tmp / "a.zip", seen.append, quiet)
        self.assertEqual((self.tmp / "a.zip").read_bytes(), self.DATA)
        self.assertEqual(seen[-1], len(self.DATA))

    def test_a_site_without_size_or_checksum_works_too(self):
        net.download(self.file(size=None, sha256=None), self.tmp / "a.zip", quiet, quiet)
        self.assertEqual((self.tmp / "a.zip").read_bytes(), self.DATA)

    def test_a_wrong_or_short_file_is_refused_and_removed(self):
        for wrong in ({"sha256": "0" * 64}, {"size": len(self.DATA) + 1, "sha256": None}, {"size": 100, "sha256": None}):
            with self.assertRaises(Problem):
                net.download(self.file(**wrong), self.tmp / "a.zip", quiet, quiet)
            self.assertFalse((self.tmp / "a.zip").exists())

    def test_stopping_leaves_nothing_behind(self):
        def stop():
            raise Stopped
        with self.assertRaises(Stopped):
            net.download(self.file(), self.tmp / "a.zip", quiet, stop)
        self.assertFalse((self.tmp / "a.zip").exists())


class RemoteZipTests(NetTest):
    def test_reads_the_list_of_files_without_downloading_the_zip(self):
        import os
        body = make_zip(self.tmp / "big.zip", {"R/big.bin": os.urandom(3_000_000), "R/a.exe": b"exe"}).read_bytes()
        with net.remote_zip(self.page("/hop", code=302, Location=self.page("/big.zip", body))) as z:
            self.assertEqual([i.filename for i in z.infolist()], ["R/big.bin", "R/a.exe"])
        ranges = [r for path, r in self.site.asked if path == "/big.zip"]
        self.assertTrue(all(ranges))
        self.assertLess(sum(int(b) - int(a) + 1 for a, b in (r[6:].split("-") for r in ranges)), 1_000_000)

    def test_a_site_that_cannot_send_parts(self):
        self.site.ranges = False
        with self.assertRaises(Problem) as caught:
            net.remote_zip(self.page("/a.zip", b"x" * 1000))
        self.assertEqual(caught.exception.code, "whole")

    def test_something_that_is_no_zip(self):
        with self.assertRaises(Problem) as caught:
            net.remote_zip(self.page("/a.zip", b"x" * 1000))
        self.assertEqual(caught.exception.code, "whole")
