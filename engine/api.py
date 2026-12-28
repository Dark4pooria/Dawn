"""What the window can ask for. Every answer is {"ok": True, "data": …} or {"ok": False, "error": {"message", "code"}}."""
import functools
import os
import time
import traceback
import webbrowser
from pathlib import Path

from . import APP_NAME, VERSION
from .problems import Problem, in_words


def answer(work):
    @functools.wraps(work)
    def wrapped(*args):
        try:
            return {"ok": True, "data": work(*args)}
        except Exception as e:
            if not isinstance(e, (Problem, OSError)):
                traceback.print_exc()
            return {"ok": False, "error": {"message": in_words(e), "code": getattr(e, "code", "problem")}}
    return wrapped


class Api:
    def __init__(self, updater, itself):
        self._updater, self._itself, self._window = updater, itself, None  # pywebview only offers the page what has no underscore
        self._reopen = False  # after closing

    @answer
    def state(self):
        return {**self._updater.view(), "check_on_open": self._updater.store.check_on_open, "app": {"name": APP_NAME, "version": VERSION, "update": self._itself.view()}}

    @answer
    def check(self):
        self._updater.check()
        self._itself.look()

    @answer
    def look_for_dawn(self):
        self._itself.look()

    @answer
    def restart(self):
        """Put the new Dawn in and open it. app.py does it once the window is gone; closing() can still say no."""
        if not self._itself.view()["ready"]:
            raise Problem("There’s no newer Dawn waiting.")
        self._reopen = True
        self._window.destroy()

    @answer
    def update(self, id=None):
        """One program, or everything that has an update."""
        self._updater.update([id] if id else None)

    @answer
    def stop(self):
        self._updater.stop()

    @answer
    def add(self, folder, link):
        return self._updater.add(folder, link)

    @answer
    def choose(self, id, file):
        self._updater.choose(id, file)

    @answer
    def rename(self, id, name):
        self._updater.rename(id, name)

    @answer
    def whats_new(self, id):
        return self._updater.whats_new(id)

    @answer
    def leave_alone(self, id, on):
        self._updater.leave_alone(id, bool(on))

    @answer
    def remove(self, id):
        self._updater.remove(id)

    @answer
    def compare_again(self, id):
        self._updater.compare_again(id)

    @answer
    def use_hint(self, id, yes):
        self._updater.use_hint(id, bool(yes))

    @answer
    def run_setup(self, id):
        self._updater.run_setup(id)

    @answer
    def open_folder(self, id):
        folder = self._line(id)["folder"]
        if not os.path.isdir(folder):
            raise Problem("This folder isn’t there. Is its drive connected?")
        os.startfile(folder)

    @answer
    def open_page(self, id):
        webbrowser.open(self._line(id)["page"])

    @answer
    def set_check_on_open(self, on):
        self._updater.store.check_on_open = bool(on)
        self._updater._save()

    @answer
    def save_list(self):
        """Nothing when they changed their mind, as with load_list."""
        import webview
        file = self._pick(webview.FileDialog.SAVE, save_filename=f"Dawn list {time.strftime('%Y-%m-%d')}.json")
        return file and {"file": file, "programs": self._updater.save_list(Path(file))}

    @answer
    def load_list(self):
        import webview
        file = self._pick(webview.FileDialog.OPEN)
        return file and self._updater.load_list(Path(file))

    def _pick(self, kind, **more):
        picked = self._window and self._window.create_file_dialog(kind, file_types=("Dawn list (*.json)",), **more)
        return picked[0] if picked else None

    @answer
    def browse(self):
        """Let the person pick a folder; None when they changed their mind."""
        import webview
        picked = self._window and self._window.create_file_dialog(webview.FileDialog.FOLDER)
        return picked[0] if picked else None

    @answer
    def window(self, what):
        """The window's own buttons: the page draws them."""
        from . import window
        window.press(self._window, what)

    def _line(self, id):
        self._updater._program(id)
        return next(p for p in self._updater.view()["programs"] if p["id"] == id)

    def _opened(self):
        if self._updater.store.check_on_open:
            self._itself.look()
            if self._updater.store.programs:
                self._updater.check()
