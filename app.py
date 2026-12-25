"""Dawn's window."""
import ctypes
import os
import sys

import webview

from engine import APP_NAME, paths, window as own
from engine.api import Api
from engine.itself import Itself
from engine.store import Store
from engine.updater import Updater

ALREADY_EXISTS = 183
SHOW_AGAIN = 9


def already_running() -> bool:
    kernel32, user32 = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.windll.user32
    already_running.handle = kernel32.CreateMutexW(None, False, f"Local\\{APP_NAME}-running")
    if ctypes.get_last_error() != ALREADY_EXISTS:
        return False
    if found := user32.FindWindowW(None, APP_NAME):
        if user32.IsIconic(found):
            user32.ShowWindow(found, SHOW_AGAIN)
        user32.SetForegroundWindow(found)
    return True


def main():
    if already_running():
        return
    if sys.stdout is None:  # no console when packaged
        sys.stdout = sys.stderr = open(os.devnull, "w")
    webview.settings["ALLOW_FILE_URLS"] = False
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False

    updater = Updater(Store(paths.LIST_FILE), paths.DOWNLOADS)
    itself = Itself(paths.UPDATE, paths.APP_DIR)
    api = Api(updater, itself)
    window = api._window = webview.create_window(APP_NAME, (paths.UI_DIR / "index.html").as_uri(), js_api=api, width=1240, height=860,
                                                 min_size=(1120, 660), background_color=f"#{own.BACK:06X}")

    def closing():
        if updater.updating() and not window.create_confirmation_dialog("Dawn is still updating", "Close it and stop the update?"):
            api._reopen = False
            return False
        updater.close()

    window.events.before_show += lambda: (own.frame(window), own.draggable(window))
    window.events.closing += closing
    window.events.shown += api._opened
    webview.start(private_mode=True)
    itself.install(reopen=api._reopen)


if __name__ == "__main__":
    main()
