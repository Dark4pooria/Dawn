import os
import shutil
import stat
import subprocess
import time
import unittest
import zipfile
from unittest import mock

from engine import package
from engine.problems import Problem, Stopped
from tests.helpers import FolderTest, make_zip, put, tree


def quiet(*_):
    pass


class RootFolderTests(FolderTest):
    def paths(self, files, folders=()):
        with zipfile.ZipFile(make_zip(self.tmp / "a.zip", dict.fromkeys(files, b"x"), folders)) as z:
            return sorted(i.path for i in package.contents(z).items)

    def test_one_folder_and_nothing_beside_it_is_opened(self):
        self.assertEqual(self.paths(["kart-racer/kart.exe", "kart-racer/setup/a.txt"], ["kart-racer/"]), ["kart.exe", "setup/a.txt"])

    def test_no_root_folder_copies_everything_as_it_is(self):
        self.assertEqual(self.paths(["game.exe", "data/a.txt"]), ["data/a.txt", "game.exe"])

    def test_a_folder_with_files_beside_it_belongs_to_the_program(self):
        self.assertEqual(self.paths(["Lantern/main.dat", "Launch.cmd"]), ["Lantern/main.dat", "Launch.cmd"])

    def test_several_folders_are_no_root_folder(self):
        self.assertEqual(self.paths(["bin/a.exe", "data/b.txt"]), ["bin/a.exe", "data/b.txt"])

    def test_an_empty_folder_beside_it_counts_too(self):
        self.assertEqual(self.paths(["bin/a.exe"], ["saves/"]), ["bin/a.exe"])

    def test_goes_one_deeper_when_there_is_just_another_folder(self):
        self.assertEqual(self.paths(["out/Release/a.exe", "out/Release/b/c.txt"], ["out/", "out/Release/"]), ["a.exe", "b/c.txt"])

    def test_a_single_file_is_no_folder(self):
        self.assertEqual(self.paths(["a.exe"]), ["a.exe"])

    def test_what_a_mac_adds_does_not_count(self):
        self.assertEqual(self.paths(["App/a.exe", "App/.DS_Store", "__MACOSX/App/._a.exe"]), ["a.exe"])

    def test_names_written_with_backslashes(self):
        self.assertEqual(self.paths(["App\\a.exe", "App\\data\\b.txt"]), ["a.exe", "data/b.txt"])

    def test_unsafe_names_are_refused(self):
        for name in ("../evil.exe", "a/../../evil.exe", "/evil.exe", "C:/evil.exe", "a/b:stream", "..\\evil.exe", "a/evil. /x"):
            with self.assertRaises(Problem, msg=name):
                self.paths(["ok.txt", name])


class InstallTests(FolderTest):
    def install(self, files, folders=(), **kw):
        package.install(make_zip(self.tmp / "new.zip", files, folders), self.folder, kw.get("show", quiet), kw.get("stop", quiet))

    def test_overwrites_adds_and_leaves_the_rest_alone(self):
        put(self.folder, {"kart.exe": b"old", "kart.ini": b"my settings", "profile/save.dat": b"my save", "same.dll": b"same"})
        self.install({"kart-racer/kart.exe": b"new", "kart-racer/same.dll": b"same", "kart-racer/setup/x.txt": b"added"}, ["kart-racer/logs/"])
        self.assertEqual(tree(self.folder), {"kart.exe": b"new", "kart.ini": b"my settings", "profile/save.dat": b"my save",
                                             "same.dll": b"same", "setup/x.txt": b"added"})
        self.assertTrue((self.folder / "logs").is_dir())
        self.assertFalse((self.folder / "kart-racer").exists())

    def test_files_keep_the_date_they_have_in_the_zip(self):
        self.install({"a.exe": b"new"})
        self.assertEqual(time.localtime((self.folder / "a.exe").stat().st_mtime)[:5], (2026, 12, 20, 10, 0))

    def test_same_size_but_different_inside_is_replaced(self):
        put(self.folder, {"VERSION": b"0.5.3"})
        self.install({"VERSION": b"0.5.4"})
        self.assertEqual(tree(self.folder), {"VERSION": b"0.5.4"})

    def test_a_read_only_file_is_replaced(self):
        put(self.folder, {"a.txt": b"old"})
        os.chmod(self.folder / "a.txt", stat.S_IREAD)
        self.install({"a.txt": b"new"})
        self.assertEqual(tree(self.folder), {"a.txt": b"new"})

    def test_very_long_paths_work(self):
        deep = "/".join(["a-rather-long-folder-name-number-%02d" % n for n in range(9)]) + "/file.txt"
        self.install({deep: b"deep", "a.exe": b"x"})
        with open("\\\\?\\" + str(self.folder / deep.replace("/", "\\")), "rb") as f:
            self.assertEqual(f.read(), b"deep")
        package.remove(self.folder)

    def refuses_because_open(self):
        with self.assertRaises(Problem) as caught:
            self.install({"a.txt": b"new", "game.exe": b"new"})
        self.assertIn("game.exe", str(caught.exception))
        self.assertEqual(caught.exception.code, "open")
        self.assertEqual((self.folder / "a.txt").read_bytes(), b"old")
        self.assertFalse((self.folder / ".dawn-new").exists())

    def test_nothing_changes_while_the_program_runs(self):
        put(self.folder, {"a.txt": b"old"})
        shutil.copy(r"C:\Windows\System32\PING.EXE", self.folder / "game.exe")
        program = subprocess.Popen([self.folder / "game.exe", "-n", "30", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            self.refuses_because_open()
        finally:
            program.kill()
            program.wait()

    def test_nothing_changes_while_another_program_reads_a_file(self):
        put(self.folder, {"a.txt": b"old", "game.exe": b"old"})
        with open(self.folder / "game.exe", "rb"):
            self.refuses_because_open()

    def test_nothing_changes_when_the_zip_is_damaged(self):
        put(self.folder, {"a.txt": b"old", "b.txt": b"old"})
        zipped = make_zip(self.tmp / "new.zip", {"a.txt": b"new" * 99, "b.txt": os.urandom(5000)})
        raw = bytearray(zipped.read_bytes())
        raw[len(raw) // 2] ^= 0xFF
        zipped.write_bytes(raw)
        with self.assertRaises(Problem):
            package.install(zipped, self.folder, quiet, quiet)
        self.assertEqual(tree(self.folder), {"a.txt": b"old", "b.txt": b"old"})

    def test_nothing_changes_when_stopped(self):
        put(self.folder, {"a.txt": b"old"})
        stops = iter([None, None])

        def stop():
            if next(stops, "stop"):
                raise Stopped
        with self.assertRaises(Stopped):
            self.install({"a.txt": b"new", "b.txt": b"new", "c.txt": b"new", "d.txt": b"new"}, stop=stop)
        self.assertEqual(tree(self.folder), {"a.txt": b"old"})

    def test_nothing_changes_when_the_drive_is_too_full(self):
        put(self.folder, {"a.txt": b"old"})
        with mock.patch.object(package, "free", lambda folder: 1000), self.assertRaises(Problem) as caught:
            self.install({"a.txt": b"new"})
        self.assertIn("room", str(caught.exception))
        self.assertEqual(tree(self.folder), {"a.txt": b"old"})

    def test_leftovers_of_an_interrupted_update_go_away(self):
        put(self.folder, {".dawn-new/files/old.txt": b"half"})
        self.install({"a.txt": b"new"})
        self.assertEqual(tree(self.folder), {"a.txt": b"new"})

    def test_shows_how_far_it_is(self):
        seen = []
        self.install({f"{n}.txt": b"x" * 1000 for n in range(5)}, show=seen.append)
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(seen[-1], 1.0)

    def test_a_7z_is_unpacked_by_the_same_rules(self):
        put(self.tmp / "src", {"Root/a.exe": b"new", "Root/data/b.txt": b"b"})
        subprocess.run([package.TAR, "--format", "7zip", "-cf", self.tmp / "new.7z", "-C", self.tmp / "src", "Root"], check=True)
        put(self.folder, {"a.exe": b"old", "mine.ini": b"mine"})
        package.install(self.tmp / "new.7z", self.folder, quiet, quiet)
        self.assertEqual(tree(self.folder), {"a.exe": b"new", "data/b.txt": b"b", "mine.ini": b"mine"})

    def test_something_that_is_no_archive_is_refused(self):
        for name in ("new.7z", "new.zip"):
            (self.tmp / name).write_bytes(b"not an archive at all")
            with self.assertRaises(Problem):
                package.install(self.tmp / name, self.folder, quiet, quiet)
        self.assertEqual(tree(self.folder), {})


class CompareTests(FolderTest):
    def setUp(self):
        super().setUp()
        self.zip = zipfile.ZipFile(make_zip(self.tmp / "a.zip", {"R/a.exe": b"exe 2", "R/VERSION": b"0.5.4", "R/data/x.bin": b"xyz"}))
        self.addCleanup(self.zip.close)
        self.what = package.contents(self.zip)

    def test_tells_the_same_from_different(self):
        put(self.folder, {"a.exe": b"exe 2", "VERSION": b"0.5.4", "data/x.bin": b"xyz", "extra.txt": b"mine"})
        self.assertTrue(package.same(self.what, self.folder, quiet))
        put(self.folder, {"VERSION": b"0.5.3"})
        self.assertFalse(package.same(self.what, self.folder, quiet))
        put(self.folder, {"VERSION": b"0.5.4"})
        (self.folder / "data/x.bin").unlink()
        self.assertFalse(package.same(self.what, self.folder, quiet))

    def test_knows_how_old_the_program_in_the_folder_is(self):
        self.assertIsNone(package.program_date(self.what, self.folder))
        put(self.folder, {"a.exe": b"exe 1", "other.exe": b"not in the ZIP"})
        os.utime(self.folder / "a.exe", (1_700_000_000, 1_700_000_000))
        self.assertEqual(package.program_date(self.what, self.folder), 1_700_000_000)
        os.utime(self.folder / "a.exe", (315_532_800, 315_532_800))  # 1980 is what a ZIP says when it doesn't know
        self.assertIsNone(package.program_date(self.what, self.folder))

    def test_finds_the_setup_of_a_kit(self):
        def setup(*files):
            with zipfile.ZipFile(make_zip(self.tmp / "b.zip", dict.fromkeys(files, b"x"))) as z:
                return package.setup_in(package.contents(z).items)
        self.assertEqual(setup("BK-Setup/BK-Setup.exe", "BK-Setup/BK-Recomp.exe", "BK-Setup/tools/other-setup.exe"), "BK-Setup.exe")
        self.assertIsNone(setup("kart/kart.exe", "kart/setup/setup.exe", "kart/setup.txt"))


if __name__ == "__main__":
    unittest.main()
