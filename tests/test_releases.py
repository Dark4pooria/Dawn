import json
import unittest

from engine import releases
from engine.links import parse
from engine.problems import Problem

SHA = "ab" * 32


def file(name, size=1000, sha=SHA, changed="2026-12-01T00:00:00Z"):
    return releases.File(name, f"https://example.com/{name}", size, sha, changed)


def release(version, date, *names, test=False, title=""):
    return releases.Release(version, title or version, f"2026-{date}T00:00:00Z", test, tuple(file(n) for n in names))


class PickTests(unittest.TestCase):
    def picked(self, *found, shape=None):
        choice = releases.pick(list(found), shape)
        return choice.release.version, choice.file and choice.file.name

    def test_newest_normal_release_wins_over_a_newer_test_release(self):
        self.assertEqual(self.picked(release("v2-beta", "12-20", "a-windows.zip", test=True), release("v1", "12-01", "a-windows.zip"),
                                     release("v0", "11-01", "a-windows.zip")), ("v1", "a-windows.zip"))

    def test_test_releases_count_when_there_is_nothing_else(self):
        self.assertEqual(self.picked(release("nightly", "12-20", "a.zip", test=True), release("v0.2", "12-10", "a.zip", test=True),
                                     release("v0.1", "12-01", "a.zip", test=True)), ("v0.2", "a.zip"))
        self.assertEqual(self.picked(release("nightly", "12-20", "a.zip", test=True)), ("nightly", "a.zip"))

    def test_a_release_without_a_file_for_windows_is_passed_over(self):
        self.assertEqual(self.picked(release("v2", "12-20", "a-linux.zip", "a.tar.gz"), release("v1", "12-01", "a-win64.zip")), ("v1", "a-win64.zip"))

    def test_other_systems_and_extras_are_skipped(self):
        self.assertEqual(self.picked(release("v1", "12-01", "app-linux-x64.zip", "app-macos.zip", "app-mac-universal.zip", "app-android.zip",
                                             "app-windows-arm64.zip", "app-aarch64.zip", "app-src.zip", "Source-code.zip", "app-diagnostics.zip",
                                             "update-1-to-2.zip", "app-noavx2.zip", "app-pgo.zip", "app-symbols.zip", "app-windows-x64.zip", "app-setup.exe")),
                         ("v1", "app-windows-x64.zip"))

    def test_words_inside_other_words_do_not_count(self):
        self.assertEqual(self.picked(release("v1", "12-01", "Darwinia-PC.zip")), ("v1", "Darwinia-PC.zip"))
        self.assertEqual(self.picked(release("v1", "12-01", "MacroTool.zip")), ("v1", "MacroTool.zip"))

    def test_the_one_named_for_windows_wins(self):
        self.assertEqual(self.picked(release("v1", "12-01", "assets.zip", "tool-win64.zip")), ("v1", "tool-win64.zip"))

    def test_asks_when_it_cannot_tell_and_remembers_the_kind_of_file(self):
        first = release("v1.2.0", "12-01", "tool-1.2.0-win-opengl.zip", "tool-1.2.0-win-vulkan.zip")
        choice = releases.pick([first], None)
        self.assertIsNone(choice.file)
        self.assertEqual([f.name for f in choice.options], ["tool-1.2.0-win-opengl.zip", "tool-1.2.0-win-vulkan.zip"])
        shape = releases.shape("tool-1.2.0-win-vulkan.zip")
        self.assertEqual(self.picked(release("v1.10", "12-09", "tool-1.10-win-opengl.zip", "tool-1.10-win-vulkan.zip"), first, shape=shape),
                         ("v1.10", "tool-1.10-win-vulkan.zip"))

    def test_brings_the_earlier_releases_of_the_same_kind(self):
        found = [release("v3", "12-20", "a.zip"), release("v3-beta", "12-19", "a.zip", test=True), release("v1", "12-01", "a.zip"), release("v2", "12-10", "a-linux.zip"),
                 release("v4", "12-22", "a-linux.zip")]
        choice = releases.pick(found, None)
        self.assertEqual((choice.release.version, [r.version for r in choice.earlier]), ("v3", ["v2", "v1"]))

    def test_says_so_when_there_is_nothing_to_download(self):
        for found in ([], [release("v1", "12-01", "app-setup.exe")]):
            with self.assertRaises(Problem):
                releases.pick(found, None)


class AnswerTests(unittest.TestCase):
    """What the three kinds of sites really answer, shortened."""

    def read(self, link, answer):
        return releases.read(parse(link), json.dumps(answer).encode())

    def test_github(self):
        found, = self.read("https://github.com/a/b", [
            {"tag_name": "v1.5.0", "name": "Witch Time 1.5", "draft": False, "prerelease": True, "published_at": "2026-12-25T10:00:00Z", "body": "Faster",
             "assets": [{"name": "w.zip", "size": 5, "state": "uploaded", "digest": f"sha256:{SHA}", "updated_at": "2026-12-25T11:00:00Z",
                         "browser_download_url": "https://github.com/a/b/releases/download/v1.5.0/w.zip"},
                        {"name": "half.zip", "size": 0, "state": "starter", "digest": None, "updated_at": "2026-12-25T11:00:00Z",
                         "browser_download_url": "https://github.com/a/b/releases/download/v1.5.0/half.zip"}]},
            {"tag_name": "v9", "name": "", "draft": True, "prerelease": False, "published_at": None, "assets": []}])
        self.assertEqual((found.version, found.test, found.date, found.notes), ("v1.5.0", True, "2026-12-25T10:00:00Z", "Faster"))
        self.assertEqual(found.files, (releases.File("w.zip", "https://github.com/a/b/releases/download/v1.5.0/w.zip", 5, SHA, "2026-12-25T11:00:00Z"),))

    def test_gitlab(self):
        found, = self.read("https://gitlab.com/a/b", [
            {"tag_name": "1.0", "name": "One", "released_at": "2026-12-01T00:00:00.000Z", "upcoming_release": False, "description": "Slower",
             "assets": {"links": [{"name": "tool-win.zip", "url": "https://gitlab.com/x", "direct_asset_url": "https://gitlab.com/a/b/-/releases/1.0/downloads/tool-win.zip"},
                                  {"name": "Windows download", "url": "https://gitlab.com/a/b/-/package_files/5/tool-x64.zip"},
                                  {"name": "bad", "url": "http://plain.example/tool.zip"}]}}])
        self.assertEqual(found.notes, "Slower")
        self.assertEqual([(f.name, f.size, f.sha256) for f in found.files], [("tool-win.zip", None, None), ("tool-x64.zip", None, None)])

    def test_codeberg(self):
        found, = self.read("https://codeberg.org/a/b", [
            {"tag_name": "1.0", "name": "One", "draft": False, "prerelease": False, "published_at": "2026-12-01T00:00:00Z", "body": None,
             "assets": [{"name": "t.zip", "size": 7, "created_at": "2026-12-01T00:00:00Z", "browser_download_url": "https://codeberg.org/attachments/1"}]}])
        self.assertEqual(found.notes, "")
        self.assertEqual(found.files[0], releases.File("t.zip", "https://codeberg.org/attachments/1", 7, None, "2026-12-01T00:00:00Z"))

    def test_nonsense_is_a_problem_not_a_crash(self):
        for answer in ({"message": "Not Found"}, [{"tag_name": 5}], [1]):
            with self.assertRaises(Problem):
                self.read("https://github.com/a/b", answer)

    def test_version_as_people_write_it(self):
        for tag, shown in {"v1.5.0": "1.5.0", "V3": "V3", "build-817": "build-817", "0.5.0": "0.5.0", "v2026.11.36": "2026.11.36"}.items():
            self.assertEqual(releases.shown(tag), shown)


class FeedTests(unittest.TestCase):
    FEED = b"""<feed><id>tag:github.com,2008:x/releases</id><updated>%s</updated>
      <entry><id>tag:github.com,2008:Repository/1/v2</id><updated>2026-12-25T00:00:00Z</updated><title>%s</title></entry></feed>"""

    def test_only_github_has_a_feed_worth_reading(self):
        self.assertEqual(releases.feed(parse("https://github.com/a/b")), "https://github.com/a/b/releases.atom")
        self.assertIsNone(releases.feed(parse("https://gitlab.com/a/b")))

    def test_the_mark_changes_with_the_releases_only(self):
        mark = releases.feed_mark(self.FEED % (b"2026-12-25T00:00:00Z", b"Two"))
        self.assertEqual(mark, releases.feed_mark(self.FEED % (b"2026-12-26T00:00:00Z", b"Two")))
        self.assertNotEqual(mark, releases.feed_mark((self.FEED % (b"2026-12-25T00:00:00Z", b"Two")).replace(b"/v2", b"/v3")))
