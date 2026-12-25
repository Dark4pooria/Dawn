import hashlib
import json
import time
from pathlib import Path
from unittest import mock

from engine import itself, net
from engine.api import Api
from engine.problems import Problem
from tests.helpers import put
from tests.test_net import NetTest

DATA = b"a newer Dawn" * 50_000
SHA = hashlib.sha256(DATA).hexdigest()


class ItselfTest(NetTest):
    def setUp(self):
        super().setUp()
        put(self.folder, {"installed-files.txt": b"Dawn.exe"})
        for name, value in (("RELEASES", self.base + "/"), ("VERSION", "1.9.0")):
            p = mock.patch.object(itself, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.dawn = itself.Itself(self.tmp / "update", self.folder)

    def publish(self, version="1.10.0", data=DATA, **changes):
        self.page("/latest/download/update.json", json.dumps({"version": version, "size": len(DATA), "sha256": SHA, **changes}).encode())
        self.page(f"/download/v{version}/DawnSetup.exe", data)

    def look(self):
        self.dawn.look()
        end = time.time() + 10
        while self.dawn.view()["step"] in ("looking", "downloading"):
            self.assertLess(time.time(), end)
            time.sleep(0.005)
        return self.dawn.view()

    def started(self, **how):
        with mock.patch("subprocess.Popen") as popen:
            self.dawn.install(**how)
        return popen.call_args and popen.call_args.args[0]


class ItselfTests(ItselfTest):
    def test_a_newer_version_is_downloaded_by_itself(self):
        self.publish()
        now = self.look()
        self.assertEqual((now["step"], now["version"]), ("ready", "1.10.0"))
        self.assertEqual(Path(self.started()[0]).read_bytes(), DATA)

    def test_only_a_higher_number_is_newer(self):
        for number in ("1.9.0", "1.8.9", "0.10.10"):
            self.publish(number)
            self.assertEqual(self.look()["step"], "latest", number)
        self.assertEqual([path for path, _ in self.site.asked], ["/latest/download/update.json"] * 3)
        self.assertIsNone(self.started())

    def test_a_file_that_is_not_the_one_on_github_is_not_used(self):
        for data in (DATA[:-1], DATA + b"x", b"y" * len(DATA)):
            self.publish(data=data)
            self.assertEqual(self.look()["step"], "problem")
            self.assertIsNone(self.started())
        self.assertEqual([p for p in (self.tmp / "update").rglob("*") if p.is_file()], [])

    def test_an_answer_that_makes_no_sense(self):
        for wrong in ({"sha256": None}, {"sha256": "abc"}, {"size": 0}, {"size": 10**12}, {"size": "x"}, {"version": "1.10.0/../../x"}, {"version": 2}):
            self.publish()
            self.page("/latest/download/update.json", json.dumps({"version": "1.10.0", "size": len(DATA), "sha256": SHA, **wrong}).encode())
            self.assertEqual(self.look()["step"], "problem", wrong)
        for answer in (b"", b"[]", b"<html>"):
            self.page("/latest/download/update.json", answer)
            self.assertEqual(self.look()["step"], "problem", answer)

    def test_no_connection_is_not_a_drama(self):
        with mock.patch.object(net, "get", side_effect=Problem("Couldn’t reach github.com.", "network")):
            now = self.look()
        self.assertEqual((now["step"], now["message"]), ("problem", "Couldn’t reach github.com."))
        self.publish()
        self.assertEqual(self.look()["step"], "ready")

    def test_a_downloaded_version_is_not_downloaded_again(self):
        self.publish()
        self.look()
        self.look()
        self.assertEqual([path for path, _ in self.site.asked].count("/download/v1.10.0/DawnSetup.exe"), 1)
        self.publish("1.11.0")  # and an even newer one takes its place
        self.assertEqual(self.look()["version"], "1.11.0")

    def test_what_earlier_updates_left_is_deleted(self):
        put(self.tmp / "update", {"old/DawnSetup.exe": b"x"})
        self.publish()
        self.look()
        self.assertEqual(len(list((self.tmp / "update").iterdir())), 1)

    def test_restarting_shows_the_installer_and_closing_does_not(self):
        self.publish()
        self.look()
        loud, quiet = self.started(reopen=True), self.started()
        self.assertEqual((loud[1:3], quiet[1:3]), (["/now", "/open"], ["/silent", "/nodesktop"]))
        for command in loud, quiet:
            self.assertIn(f"/dir={self.folder}", command)
            self.assertRegex(command[3], r"^/wait=\d+$")

    def test_closing_because_windows_shuts_down_installs_nothing(self):
        self.publish()
        self.look()
        with mock.patch.object(itself, "shutting_down", lambda: True):
            self.assertIsNone(self.started())

    def test_a_copy_that_was_not_installed_leaves_itself_alone(self):
        (self.folder / "installed-files.txt").unlink()
        self.publish()
        self.assertEqual(self.look()["step"], "problem")
        self.assertEqual(self.site.asked, [])


class WindowTests(ItselfTest):
    def setUp(self):
        super().setUp()
        updater = mock.Mock()
        updater.view.return_value = {"programs": []}
        updater.store.check_on_open, updater.store.programs = True, {}
        self.updater, self.api = updater, Api(updater, self.dawn)

    def settle(self):
        while self.dawn.view()["step"] in ("looking", "downloading"):
            time.sleep(0.005)

    def test_opening_and_checking_look_for_a_newer_dawn_too(self):
        self.publish()
        self.api._opened()
        self.settle()
        self.assertEqual(self.api.state()["data"]["app"]["update"]["step"], "ready")
        self.publish("1.11.0")
        self.api.check()
        self.settle()
        self.assertEqual(self.dawn.view()["version"], "1.11.0")

    def test_opening_looks_for_nothing_when_that_is_switched_off(self):
        self.updater.store.check_on_open = False
        self.api._opened()
        self.assertEqual((self.dawn.view()["step"], self.site.asked), ("", []))

    def test_restart_closes_the_window_and_opens_dawn_again(self):
        self.publish()
        self.look()
        self.api._window = mock.Mock()
        self.assertTrue(self.api.restart()["ok"])
        self.api._window.destroy.assert_called_once_with()
        self.assertEqual(self.started(reopen=self.api._reopen)[1], "/now")

    def test_nothing_to_restart_for(self):
        self.api._window = mock.Mock()
        self.assertFalse(self.api.restart()["ok"])
        self.api._window.destroy.assert_not_called()
