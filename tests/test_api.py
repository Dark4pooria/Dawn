import json
import unittest
from unittest import mock

from engine import paths, updater
from engine.api import Api
from engine.itself import Itself
from tests.helpers import put
from tests.test_updater import UpdaterTest


class ApiTests(UpdaterTest):
    def setUp(self):
        super().setUp()
        self.api = Api(self.updater, Itself(self.tmp / "update", self.tmp))

    def ask(self, name, *args):
        answer = getattr(self.api, name)(*args)
        json.dumps(answer)  # the window can only get plain data
        return answer

    def test_the_window_gets_the_list_and_the_settings(self):
        self.publish("tool", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        put(self.folder, {"a.exe": b"one"})
        self.assertTrue(self.ask("add", str(self.folder), "https://github.com/someone/tool")["ok"])
        self.finish()
        data = self.ask("state")["data"]
        self.assertEqual([p["status"] for p in data["programs"]], ["current"])
        self.assertEqual((data["check_on_open"], data["app"]["name"]), (True, "Dawn"))

    def test_a_problem_comes_back_in_words(self):
        answer = self.ask("add", "", "https://github.com/a/b")
        self.assertEqual((answer["ok"], answer["error"]["code"]), (False, "folder"))
        self.assertIn("folder", answer["error"]["message"])

    def test_a_mistake_in_dawn_itself_does_not_show_code(self):
        with mock.patch.object(updater.Updater, "view", side_effect=KeyError("x")), mock.patch("traceback.print_exc"):
            answer = self.ask("state")
        self.assertFalse(answer["ok"])
        self.assertNotIn("KeyError", answer["error"]["message"])

    def test_opens_only_the_folder_and_page_of_a_line(self):
        self.publish("tool", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        id = self.add()
        self.finish()
        with mock.patch("os.startfile") as start, mock.patch("webbrowser.open") as browser:
            self.ask("open_folder", id)
            self.ask("open_page", id)
            self.assertFalse(self.ask("open_folder", r"C:\Windows")["ok"])
        start.assert_called_once_with(str(self.folder))
        browser.assert_called_once_with(self.line(id)["page"])

    def test_the_list_is_saved_and_loaded_where_the_person_says(self):
        self.publish("tool", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        id = self.add()
        self.finish()
        file = str(self.tmp / "Dawn list.json")
        self.api._window = mock.Mock()
        self.api._window.create_file_dialog.return_value = None
        self.assertEqual((self.ask("save_list")["data"], self.ask("load_list")["data"]), (None, None))
        self.api._window.create_file_dialog.return_value = (file,)
        self.assertEqual(self.ask("save_list")["data"], {"file": file, "programs": 1})
        self.assertRegex(self.api._window.create_file_dialog.call_args.kwargs["save_filename"], r"^Dawn list \d{4}-\d\d-\d\d\.json$")
        self.ask("remove", id)
        self.assertEqual(self.ask("load_list")["data"], {"added": 1, "already": 0, "unusable": 0})
        self.finish()

    def test_whats_new_and_leaving_alone(self):
        self.publish("tool", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        id = self.add()
        self.finish()
        self.assertEqual([n["text"] for n in self.ask("whats_new", id)["data"]], ["# In v1\n- Better"])
        self.assertTrue(self.ask("leave_alone", id, True)["ok"])
        self.assertEqual(self.ask("state")["data"]["programs"][0]["status"], "alone")

    def test_opening_checks_only_when_wanted(self):
        self.publish("tool", ("v1", 20, {"tool.zip": {"a.exe": b"one"}}))
        self.add()
        self.finish()
        before = len(self.site.asked)
        self.ask("set_check_on_open", False)
        self.api._opened()
        self.finish()
        self.assertEqual(len(self.site.asked), before)
        self.ask("set_check_on_open", True)
        self.api._opened()
        self.finish()
        self.assertGreater(len(self.site.asked), before)


if __name__ == "__main__":
    unittest.main()
