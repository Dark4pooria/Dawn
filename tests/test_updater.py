import hashlib
import json
import os
import threading
import time
from unittest import mock

from engine import package, releases
from engine.problems import Problem
from engine.store import Store
from engine.updater import AT_ONCE, Updater
from tests.helpers import make_zip, put, tree
from tests.test_net import NetTest


def day(n):
    return f"2026-12-{n:02}T12:00:00Z"


class UpdaterTest(NetTest):
    """The whole engine, with a small website on this PC in GitHub's place."""

    def setUp(self):
        super().setUp()
        for name, there in (("address", "/api"), ("feed", "/feed")):
            p = mock.patch.object(releases, name, lambda repo, there=there: f"{self.base}/{repo.name}{there}")
            p.start()
            self.addCleanup(p.stop)
        self.start()

    def start(self):
        self.updater = Updater(Store(self.tmp / "data" / "programs.json"), self.tmp / "downloads")
        self.addCleanup(self.updater.close)

    def publish(self, project, *found):
        """found: (version, day, {file name: {path: data}}, test release?)"""
        entries = []
        for version, date, files, *test in found:
            assets = []
            for name, inside in files.items():
                zipped = make_zip(self.tmp / "made.zip", inside).read_bytes()
                assets.append({"name": name, "size": len(zipped), "state": "uploaded", "updated_at": day(date),
                               "digest": "sha256:" + hashlib.sha256(zipped).hexdigest(),
                               "browser_download_url": self.page(f"/{project}/{version}/{name}", zipped)})
            entries.append({"tag_name": version, "name": version, "body": f"## In {version}\n* Better", "draft": False, "prerelease": bool(test), "published_at": day(date), "assets": assets})
        self.page(f"/{project}/api", json.dumps(entries).encode())
        self.page(f"/{project}/feed", "".join(f"<entry><id>{e['tag_name']}</id><updated>{e['published_at']}</updated></entry>" for e in entries).encode())

    def old(self, folder, files):
        """Files of a version from before any release here."""
        put(folder, files)
        for name in files:
            os.utime(folder / name, (1_790_000_000, 1_790_000_000))  # September 2026

    def add(self, project="tool", folder=None):
        folder = folder or self.folder
        folder.mkdir(exist_ok=True)
        return self.updater.add(str(folder), f"https://github.com/someone/{project}")

    def finish(self):
        deadline = time.time() + 15
        while self.updater.busy():
            self.assertLess(time.time(), deadline, "still busy")
            time.sleep(0.01)

    def check(self):
        self.updater.check()
        self.finish()

    def update(self, *ids):
        self.updater.update(list(ids) or None)
        self.finish()

    def line(self, id):
        return next(p for p in self.updater.view()["programs"] if p["id"] == id)

    def status(self, id):
        return self.line(id)["status"]


class CheckTests(UpdaterTest):
    def test_a_folder_that_has_the_newest_version_already(self):
        self.publish("tool", ("v1.2.0", 20, {"tool-win.zip": {"tool/a.exe": b"two", "tool/VERSION": b"1.2"}}))
        put(self.folder, {"a.exe": b"two", "VERSION": b"1.2", "my.ini": b"mine"})
        id = self.add()
        self.finish()
        line = self.line(id)
        self.assertEqual((line["status"], line["have"]["version"], line["newest"]["version"]), ("current", "1.2.0", "1.2.0"))

    def test_a_folder_with_something_older(self):
        self.publish("tool", ("v1.2.0", 20, {"tool-win.zip": {"tool/a.exe": b"two"}}))
        self.old(self.folder, {"a.exe": b"one"})
        id = self.add()
        self.finish()
        line = self.line(id)
        self.assertEqual((line["status"], line["have"]["version"], line["have"]["date"]), ("ready", None, 1_790_000_000))
        self.assertGreater(line["newest"]["size"], 0)

    def test_files_newer_than_the_release_are_left_until_a_newer_release(self):
        self.publish("tool", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        put(self.folder, {"a.exe": b"newer than one"})
        when = releases.seconds(day(23))
        os.utime(self.folder / "a.exe", (when, when))
        id = self.add()
        self.finish()
        self.assertEqual(self.status(id), "newer")
        self.update()
        self.assertEqual(tree(self.folder), {"a.exe": b"newer than one"})
        self.publish("tool", ("v2", 24, {"tool.zip": {"a.exe": b"two"}}), ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        self.check()
        self.assertEqual(self.status(id), "ready")

    def test_newer_files_are_replaced_when_the_person_insists(self):
        self.publish("tool", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        put(self.folder, {"a.exe": b"written today"})
        os.utime(self.folder / "a.exe", (releases.seconds(day(23)),) * 2)
        id = self.add()
        self.finish()
        self.update(id)
        self.assertEqual((self.status(id), tree(self.folder)), ("done", {"a.exe": b"one"}))

    def test_never_goes_back_when_a_release_is_withdrawn(self):
        self.publish("tool", ("v2", 24, {"tool.zip": {"a.exe": b"two"}}), ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        put(self.folder, {"a.exe": b"two"})
        id = self.add()
        self.finish()
        self.publish("tool", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        self.check()
        self.assertEqual(self.status(id), "current")

    def test_the_same_release_with_a_new_file_is_an_update(self):
        self.publish("tool", ("V3", 20, {"tool.zip": {"a.exe": b"one"}}))
        put(self.folder, {"a.exe": b"one"})
        id = self.add()
        self.finish()
        self.publish("tool", ("V3", 21, {"tool.zip": {"a.exe": b"one, but fixed"}}))
        self.check()
        self.assertEqual(self.status(id), "ready")

    def test_asks_for_the_releases_again_only_when_the_feed_changed(self):
        self.publish("tool", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        id = self.add()
        self.finish()
        asked = lambda: sum(path == "/tool/api" for path, _ in self.site.asked)
        self.assertEqual(asked(), 1)
        self.check()
        self.assertEqual(asked(), 1)
        self.publish("tool", ("v2", 21, {"tool.zip": {"a.exe": b"two"}}))
        self.check()
        self.assertEqual((asked(), self.line(id)["newest"]["version"]), (2, "v2"))
        with mock.patch("engine.updater.ASK_AGAIN", -1):
            self.check()
        self.assertEqual(asked(), 3)

    def test_problems_belong_to_their_own_line(self):
        self.publish("good", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        bad, good = self.add("gone", self.tmp / "x"), self.add("good", self.tmp / "y")
        self.finish()
        self.assertEqual((self.status(bad), self.status(good)), ("problem", "ready"))
        self.assertIn("doesn’t exist", self.line(bad)["problem"])

    def test_a_problem_goes_away_when_it_is_solved(self):
        id = self.add("late")
        self.finish()
        self.publish("late", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        self.check()
        self.assertEqual((self.status(id), self.line(id)["problem"]), ("ready", None))

    def test_without_internet_the_lines_stay_as_they_were(self):
        self.publish("tool", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        id = self.add()
        self.finish()
        self.page("/tool/feed", code=500)
        self.check()
        view = self.updater.view()
        self.assertEqual((self.status(id), view["checked"]), ("ready", 0))
        self.assertIn("500", view["notice"])
        self.publish("tool", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        self.check()
        view = self.updater.view()
        self.assertIsNone(view["notice"])
        self.assertGreater(view["checked"], 0)

    def test_notices_when_the_program_is_one_folder_deeper(self):
        self.publish("tool", ("v1", 20, {"tool.zip": {"R/tool.exe": b"one"}}))
        self.old(self.folder, {"inner/tool.exe": b"old", "notes.txt": b"x"})
        id = self.add()
        self.finish()
        self.assertEqual((self.status(id), self.line(id)["hint"]), ("place", str(self.folder / "inner")))
        self.update()
        self.assertFalse((self.folder / "tool.exe").exists())
        self.updater.use_hint(id, True)
        self.finish()
        self.assertEqual((self.status(id), self.line(id)["folder"]), ("ready", str(self.folder / "inner")))

    def test_the_folder_can_stay_as_it_was_given(self):
        self.publish("tool", ("v1", 20, {"tool.zip": {"R/tool.exe": b"one"}}))
        self.old(self.folder, {"inner/tool.exe": b"old"})
        id = self.add()
        self.finish()
        self.updater.use_hint(id, False)
        self.check()
        self.assertEqual((self.status(id), self.line(id)["folder"]), ("ready", str(self.folder)))

    def test_a_folder_that_went_missing(self):
        self.publish("tool", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        id = self.add()
        self.finish()
        self.folder.rmdir()
        self.check()
        self.assertEqual(self.status(id), "problem")
        self.assertIn("folder", self.line(id)["problem"])


class UpdateTests(UpdaterTest):
    def test_one_click_updates_everything_that_has_an_update(self):
        for n, project in enumerate(("one", "two", "same")):
            self.publish(project, ("v2", 20, {"p.zip": {f"{project}/a.exe": b"new " + project.encode()}}))
            self.old(self.tmp / project, {"a.exe": b"new same" if project == "same" else b"old", "my.ini": b"mine"})
        ids = [self.add(p, self.tmp / p) for p in ("one", "two", "same")]
        self.finish()
        self.update()
        self.assertEqual([self.status(i) for i in ids], ["done", "done", "current"])
        self.assertEqual(self.line(ids[0])["have"]["version"], "v2")
        for project in ("one", "two"):
            self.assertEqual(tree(self.tmp / project), {"a.exe": b"new " + project.encode(), "my.ini": b"mine"})
        self.assertFalse(any(path == "/same/v2/p.zip" and part is None for path, part in self.site.asked), "nothing to download there")
        self.assertEqual(list((self.tmp / "downloads").iterdir()), [])

    def test_what_was_updated_is_remembered(self):
        self.publish("tool", ("v2", 20, {"p.zip": {"a.exe": b"new"}}))
        id = self.add()
        self.finish()
        self.update(id)
        self.updater.close()
        self.start()
        self.assertEqual((self.status(id), self.line(id)["have"]["version"]), ("current", "v2"))

    def test_one_click_looks_for_updates_first_when_that_was_a_while_ago(self):
        self.publish("tool", ("v1", 20, {"p.zip": {"a.exe": b"one"}}))
        put(self.folder, {"a.exe": b"one"})
        id = self.add()
        self.finish()
        self.publish("tool", ("v2", 21, {"p.zip": {"a.exe": b"two"}}))
        self.updater.store.checked = time.time() - 3600
        self.update()
        self.assertEqual((self.status(id), tree(self.folder)), ("done", {"a.exe": b"two"}))

    def test_a_kit_asks_for_its_setup(self):
        self.publish("kit", ("v2", 20, {"p.zip": {"Kit-Setup/Kit-Setup.exe": b"new", "Kit-Setup/lib/x": b"x"}}))
        id = self.add("kit")
        self.finish()
        self.update(id)
        self.assertEqual(self.status(id), "setup")
        with mock.patch("os.startfile") as start:
            self.updater.run_setup(id)
        self.assertEqual((start.call_args.args[0], start.call_args.kwargs["cwd"]), (str(self.folder / "Kit-Setup.exe"), str(self.folder)))
        self.assertEqual(self.status(id), "done")

    def test_choosing_a_file_once_is_enough(self):
        both = lambda v: {f"tool-{v}-gl.zip": {"a.exe": b"gl " + v.encode()}, f"tool-{v}-vk.zip": {"a.exe": b"vk " + v.encode()}}
        self.publish("tool", ("v1.0", 20, both("1.0")))
        id = self.add()
        self.finish()
        self.assertEqual((self.status(id), [o["name"] for o in self.line(id)["options"]]), ("choose", ["tool-1.0-gl.zip", "tool-1.0-vk.zip"]))
        self.updater.choose(id, "tool-1.0-vk.zip")
        self.finish()
        self.update(id)
        self.assertEqual(tree(self.folder), {"a.exe": b"vk 1.0"})
        self.publish("tool", ("v1.1", 21, both("1.1")))
        self.check()
        self.update(id)
        self.assertEqual(tree(self.folder), {"a.exe": b"vk 1.1"})

    def test_a_problem_with_one_does_not_stop_the_others(self):
        self.publish("one", ("v2", 20, {"p.zip": {"a.exe": b"new"}}))
        self.publish("two", ("v2", 20, {"p.zip": {"a.exe": b"new"}}))
        self.old(self.tmp / "one", {"a.exe": b"old"})
        one, two = self.add("one", self.tmp / "one"), self.add("two", self.tmp / "two")
        self.finish()
        with open(self.tmp / "one" / "a.exe", "rb"):
            self.update()
        self.assertEqual((self.status(one), self.status(two)), ("problem", "done"))
        self.assertIn("a.exe is in use", self.line(one)["problem"])
        self.assertEqual(tree(self.tmp / "one"), {"a.exe": b"old"})
        self.update(one)
        self.assertEqual((self.status(one), tree(self.tmp / "one")), ("done", {"a.exe": b"new"}))

    def test_stop_ends_it_and_changes_nothing(self):
        for project in ("one", "two"):
            self.publish(project, ("v2", 20, {"p.zip": {"a.exe": os.urandom(2_000_000)}}))
            self.old(self.tmp / project, {"a.exe": b"old"})
        ids = [self.add(p, self.tmp / p) for p in ("one", "two")]
        self.finish()
        started, go_on = threading.Event(), threading.Event()
        real = package.install

        def slow(*args):
            started.set()
            go_on.wait(5)
            return real(*args)
        with mock.patch.object(package, "install", slow):
            self.updater.update(None)
            self.assertTrue(started.wait(5))
            self.assertEqual(sorted(self.status(i) for i in ids), ["unzipping", "waiting"])
            self.updater.stop()
            go_on.set()
            self.finish()
        self.assertEqual([self.status(i) for i in ids], ["ready", "ready"])
        self.assertEqual(tree(self.tmp / "one"), {"a.exe": b"old"})


    def test_a_file_that_was_replaced_meanwhile_is_looked_up_again(self):
        self.publish("tool", ("nightly", 20, {"p-1.zip": {"a.exe": b"one"}}))
        id = self.add()
        self.finish()
        self.site.pages.pop("/tool/nightly/p-1.zip")
        self.update(id)
        self.assertEqual(self.status(id), "problem")
        self.publish("tool", ("nightly", 20, {"p-2.zip": {"a.exe": b"two"}}))
        self.update(id)
        self.assertEqual((self.status(id), tree(self.folder)), ("done", {"a.exe": b"two"}))


    def hold_feed(self):
        """Keep every check waiting until the returned event is set."""
        go, real = threading.Event(), releases.feed_mark

        def wait(answer):
            go.wait(5)
            return real(answer)
        p = mock.patch.object(releases, "feed_mark", wait)
        p.start()
        self.addCleanup(p.stop)
        return go

    def test_one_click_during_a_check_updates_when_the_check_is_done(self):
        self.publish("tool", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        id = self.add()
        self.finish()
        self.check()  # so the last look is fresh
        go = self.hold_feed()
        self.updater.check()
        self.updater.update()
        go.set()
        self.finish()
        self.assertEqual((self.status(id), tree(self.folder)), ("done", {"a.exe": b"one"}))

    def test_a_stopped_check_does_not_count_as_a_look(self):
        self.publish("tool", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        self.add()
        self.finish()
        go = self.hold_feed()
        self.updater.check()
        self.updater.stop()
        go.set()
        self.finish()
        self.assertEqual(self.updater.view()["checked"], 0)

    def test_another_file_can_be_chosen_later(self):
        files = {"tool-qt.zip": {"a.exe": b"qt"}, "tool-gtk.zip": {"a.exe": b"gtk"}}
        self.publish("tool", ("v1", 20, files))
        id = self.add()
        self.finish()
        self.assertEqual(self.line(id)["file"], None)
        self.updater.choose(id, "tool-qt.zip")
        self.finish()
        self.assertEqual((self.line(id)["file"], sorted(o["name"] for o in self.line(id)["options"])), ("tool-qt.zip", sorted(files)))
        self.update(id)
        self.updater.choose(id, "tool-gtk.zip")
        self.finish()
        self.assertEqual(self.status(id), "ready")
        self.update(id)
        self.assertEqual(tree(self.folder), {"a.exe": b"gtk"})


class AloneTests(UpdaterTest):
    """Leave this one alone."""

    def setUp(self):
        super().setUp()
        for project in ("one", "two"):
            self.publish(project, ("v2", 20, {"p.zip": {"a.exe": b"new"}}))
            self.old(self.tmp / project, {"a.exe": b"old"})
        self.one, self.two = (self.add(p, self.tmp / p) for p in ("one", "two"))
        self.finish()
        self.updater.leave_alone(self.one, True)

    def test_update_all_skips_it(self):
        self.assertEqual((self.status(self.one), self.line(self.one)["alone"], self.line(self.two)["alone"]), ("alone", True, False))
        self.update()
        self.assertEqual((self.status(self.one), self.status(self.two)), ("alone", "done"))
        self.assertEqual(tree(self.tmp / "one"), {"a.exe": b"old"})

    def test_update_all_skips_it_too_when_it_looks_for_updates_first(self):
        self.updater.store.checked = time.time() - 3600
        self.update()
        self.assertEqual((self.status(self.one), self.status(self.two)), ("alone", "done"))
        self.assertEqual(tree(self.tmp / "one"), {"a.exe": b"old"})

    def test_its_own_button_still_updates_it(self):
        self.update(self.one)
        self.assertEqual((self.status(self.one), tree(self.tmp / "one")), ("done", {"a.exe": b"new"}))
        self.publish("one", ("v3", 21, {"p.zip": {"a.exe": b"newest"}}))
        self.check()
        self.assertEqual((self.status(self.one), self.line(self.one)["newest"]["version"]), ("alone", "v3"), "still left alone, and still shows what's new")

    def test_its_own_button_works_after_a_problem(self):
        with open(self.tmp / "one" / "a.exe", "rb"):
            self.update(self.one)
        self.assertEqual(self.status(self.one), "problem")
        self.update()
        self.assertEqual(tree(self.tmp / "one"), {"a.exe": b"old"})
        self.updater.store.programs[self.one].feed = "again"  # so it has to look first
        self.update(self.one)
        self.assertEqual((self.status(self.one), tree(self.tmp / "one")), ("done", {"a.exe": b"new"}))

    def test_is_remembered_and_can_be_switched_off(self):
        self.updater.close()
        self.start()
        self.assertEqual(self.status(self.one), "alone")
        self.updater.leave_alone(self.one, False)
        self.update()
        self.assertEqual((self.status(self.one), tree(self.tmp / "one")), ("done", {"a.exe": b"new"}))

    def test_one_that_is_being_updated_has_to_be_stopped_first(self):
        started, go_on, real = threading.Event(), threading.Event(), package.install
        with mock.patch.object(package, "install", lambda *args: (started.set(), go_on.wait(5), real(*args))[2]):
            self.updater.update([self.two])
            self.assertTrue(started.wait(5))
            with self.assertRaises(Problem):
                self.updater.leave_alone(self.two, True)
            go_on.set()
            self.finish()
        self.assertFalse(self.line(self.two)["alone"])


class NewsTests(UpdaterTest):
    """What's new."""

    def news(self, id):
        return [(n["version"], n["text"]) for n in self.updater.whats_new(id)]

    def tool(self, *versions):
        self.publish("tool", *((v, 20 + n, {"p.zip": {"a.exe": v.encode()}}) for n, v in reversed(list(enumerate(versions)))))

    def test_tells_what_changed_before_the_update(self):
        self.tool("v1", "v2")
        self.old(self.folder, {"a.exe": b"something old"})
        id = self.add()
        self.finish()
        self.assertEqual(self.news(id), [("v2", "# In v2\n- Better")])
        self.assertEqual(self.updater.whats_new(id)[0]["date"], releases.seconds(day(21)))

    def test_tells_about_every_version_since_yours(self):
        self.tool("v1", "v2")
        put(self.folder, {"a.exe": b"v2"})
        id = self.add()
        self.finish()
        self.assertEqual([v for v, _ in self.news(id)], ["v2"])
        self.tool("v1", "v2", "v3", "v4")
        self.check()
        self.assertEqual([v for v, _ in self.news(id)], ["v4", "v3"])
        self.update(id)
        self.assertEqual([v for v, _ in self.news(id)], ["v4"])

    def test_long_notes_do_not_fill_the_list_file(self):
        with mock.patch("engine.updater.NEWS_ROOM", 30):
            self.tool(*(f"v{n}" for n in range(9)))
            id = self.add()
            self.finish()
        self.assertEqual([n["version"] for n in self.updater.store.programs[id].newest["news"]], ["v8", "v7"])

    def test_a_list_from_before_dawn_kept_the_notes_asks_for_them(self):
        self.tool("v1")
        id = self.add()
        self.finish()
        del self.updater.store.programs[id].newest["news"]
        self.assertEqual(self.news(id), [])
        self.check()
        self.assertEqual(self.news(id), [("v1", "# In v1\n- Better")])

    def test_nothing_to_tell_before_the_first_look(self):
        id = self.add("gone")
        self.finish()
        self.assertEqual(self.news(id), [])


class CloseTests(UpdaterTest):
    def test_closes_during_a_check_of_a_long_list(self):
        self.publish("tool", ("v1", 20, {"p.zip": {"a.exe": b"x"}}))
        for i in range(AT_ONCE + 3):
            self.add(folder=self.tmp / f"program {i}")
        self.finish()
        asking, go_on = threading.Event(), threading.Event()
        self.updater._look = lambda program: (asking.set(), go_on.wait(10))
        self.updater.check()
        self.assertTrue(asking.wait(5))
        closing = threading.Thread(target=self.updater.close, daemon=True)
        closing.start()
        time.sleep(0.1)
        go_on.set()
        closing.join(5)
        self.assertFalse(closing.is_alive(), "still closing")
        self.assertFalse(self.updater.busy())


class ListTests(UpdaterTest):
    def test_adding_the_same_folder_and_link_twice(self):
        self.publish("tool", ("v1", 20, {"p.zip": {"a.exe": b"x"}}))
        self.add()
        with self.assertRaises(Problem):
            self.add()

    def test_two_programs_of_one_game_get_different_names(self):
        for project in ("bells-builder", "bom-pc-port"):
            self.publish(project, ("v1", 20, {"p.zip": {"a.exe": b"x"}}))
        game = self.tmp / "Bells of Morning"
        game.mkdir()
        self.add("bells-builder", game / "Bells-builder-0.1.0")
        self.add("bom-pc-port", game / "BoM-Setup-0.1.1")
        self.assertEqual([p["name"] for p in self.updater.view()["programs"]], ["Bells of Morning", "Bells of Morning (bom-pc-port)"])

    def test_a_folder_has_to_exist_and_be_a_real_place_for_a_program(self):
        for folder in ("", "not a path", str(self.tmp / "nowhere"), self.tmp.anchor, os.environ["SystemRoot"], os.environ["SystemRoot"] + r"\System32"):
            with self.assertRaises(Problem, msg=folder):
                self.updater.add(folder, "https://github.com/a/b")

    def test_a_pasted_path_in_quotes(self):
        self.publish("tool", ("v1", 20, {"p.zip": {"a.exe": b"x"}}))
        id = self.updater.add(f' "{self.folder}\\" ', "https://github.com/a/tool")
        self.assertEqual(self.line(id)["folder"], str(self.folder))

    def test_rename_and_remove(self):
        self.publish("tool", ("v1", 20, {"p.zip": {"a.exe": b"x"}}))
        put(self.folder, {"a.exe": b"mine"})
        id = self.add()
        self.finish()
        self.updater.rename(id, "  My Tool ")
        self.assertEqual(self.line(id)["name"], "My Tool")
        self.updater.remove(id)
        self.assertEqual(self.updater.view()["programs"], [])
        self.assertEqual(tree(self.folder), {"a.exe": b"mine"}, "only the line goes, never the files")

    def test_looking_at_the_files_again(self):
        self.publish("tool", ("v1", 20, {"p.zip": {"a.exe": b"one"}}))
        put(self.folder, {"a.exe": b"one"})
        id = self.add()
        self.finish()
        self.assertEqual(self.status(id), "current")
        put(self.folder, {"a.exe": b"bad"})
        os.utime(self.folder / "a.exe", (1_790_000_000, 1_790_000_000))
        self.updater.compare_again(id)
        self.finish()
        self.assertEqual(self.status(id), "ready")


class SavedListTests(UpdaterTest):
    def setUp(self):
        super().setUp()
        self.saved = self.tmp / "other drive" / "Dawn list.json"
        self.saved.parent.mkdir()
        for project in ("one", "two"):
            self.publish(project, ("v1", 20, {f"{project}-gl.zip": {"a.exe": b"gl"}, f"{project}-vk.zip": {"a.exe": b"vk"}}))
        self.one, self.two = (self.add(p, self.tmp / p) for p in ("one", "two"))
        self.finish()
        self.updater.choose(self.one, "one-vk.zip")
        self.finish()
        self.updater.rename(self.one, "Björn’s Game")
        self.updater.leave_alone(self.one, True)

    def new_pc(self):
        self.updater.close()
        self.updater = Updater(Store(self.tmp / "new" / "programs.json"), self.tmp / "downloads")
        self.addCleanup(self.updater.close)

    def write(self, *lines):
        self.saved.write_text(json.dumps({"programs": lines}), encoding="utf-8")

    def test_the_list_comes_back_on_a_new_pc(self):
        put(self.tmp / "one", {"a.exe": b"vk"})
        self.assertEqual(self.updater.save_list(self.saved), 2)
        before = self.updater.view()["programs"]
        self.new_pc()
        self.assertEqual(self.updater.load_list(self.saved), {"added": 2, "already": 0, "unusable": 0})
        self.finish()
        after = self.updater.view()["programs"]
        for key in ("name", "folder", "page", "file", "alone"):
            self.assertEqual([p[key] for p in after], [p[key] for p in before], key)
        self.assertEqual([p["status"] for p in after], ["current", "choose"], "it looked at the files itself")
        self.assertEqual(len(Store(self.tmp / "new" / "programs.json").programs), 2)

    def test_what_was_in_a_folder_then_is_not_taken_for_what_is_there_now(self):
        self.update(self.one)
        self.updater.save_list(self.saved)
        self.assertNotIn("installed", self.saved.read_text(encoding="utf-8"))
        self.old(self.tmp / "one", {"a.exe": b"something else"})
        self.new_pc()
        self.updater.load_list(self.saved)
        self.finish()
        self.assertEqual([p["status"] for p in self.updater.view()["programs"]], ["alone", "choose"])

    def test_loading_only_adds(self):
        self.updater.save_list(self.saved)
        self.updater.remove(self.two)
        self.updater.rename(self.one, "Another name")
        self.assertEqual(self.updater.load_list(self.saved), {"added": 1, "already": 1, "unusable": 0})
        self.finish()
        self.assertEqual([p["name"] for p in self.updater.view()["programs"]], ["Another name", "two"])
        self.assertEqual(self.updater.load_list(self.saved), {"added": 0, "already": 2, "unusable": 0})

    def test_a_folder_that_is_not_there_yet_is_kept(self):
        self.write({"name": "Away", "folder": str(self.tmp / "away"), "link": "https://github.com/someone/one"})
        self.assertEqual(self.updater.load_list(self.saved)["added"], 1)
        self.finish()
        line = self.updater.view()["programs"][-1]
        self.assertEqual((line["name"], line["status"]), ("Away", "problem"))
        self.assertIn("folder", line["problem"])

    def test_lines_that_make_no_sense_are_passed_over(self):
        good, link = str(self.tmp / "good"), "https://github.com/someone/one"
        self.write({"name": "Good", "folder": good, "link": link, "later": 1}, 5, {"name": "No folder", "link": link}, {"name": 5, "folder": good, "link": link},
                   {"name": " ", "folder": good + "2", "link": link}, {"name": "No site", "folder": good, "link": "nonsense"}, {"name": "Half a path", "folder": "games", "link": link},
                   {"name": "A drive", "folder": self.tmp.anchor, "link": link}, {"name": "Windows", "folder": os.environ["SystemRoot"] + r"\System32", "link": link},
                   {"name": "Kind", "folder": good + "3", "link": link, "kind": 5})
        self.assertEqual(self.updater.load_list(self.saved), {"added": 1, "already": 0, "unusable": 9})
        self.finish()

    def test_other_files_are_not_a_list(self):
        for other in (b"", b"\0" * 90, b"[1]", b"5", b'{"programs": 5}', b'{"name": "x"}', b"[" * 200_000, "Ünicode".encode("latin-1")):
            self.saved.write_bytes(other)
            with self.assertRaises(Problem, msg=other[:20]):
                self.updater.load_list(self.saved)
        self.assertEqual(len(self.updater.view()["programs"]), 2)

    def test_a_crash_while_saving_leaves_the_older_copy(self):
        self.updater.save_list(self.saved)
        before = self.saved.read_bytes()
        with mock.patch("os.fsync", side_effect=OSError("the power went")), self.assertRaises(OSError):
            self.updater.save_list(self.saved)
        self.assertEqual(self.saved.read_bytes(), before)
