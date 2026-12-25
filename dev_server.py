"""Run the interface in a normal browser, for development. Not part of the packaged program.

Only answers this PC, and only requests carrying the header the page sends, which other websites can't add.
    python dev_server.py [port]
"""
import json
import sys
import wsgiref.simple_server
from socketserver import ThreadingMixIn

import bottle

from engine import paths
from engine.api import Api
from engine.itself import Itself
from engine.store import Store
from engine.updater import Updater

api = Api(Updater(Store(paths.LIST_FILE), paths.DOWNLOADS), Itself(paths.UPDATE, paths.APP_DIR))


@bottle.post("/api/<name>")
def call(name):
    if bottle.request.get_header("X-Dawn") != "1" or name.startswith("_"):
        bottle.abort(403)
    return getattr(api, name)(*json.loads(bottle.request.body.read() or "[]"))


@bottle.get("/")
@bottle.get("/<path:path>")
def page(path="index.html"):
    return bottle.static_file(path, root=str(paths.UI_DIR), headers={"Cache-Control": "no-store"})


class Server(ThreadingMixIn, wsgiref.simple_server.WSGIServer):
    daemon_threads = True


if __name__ == "__main__":
    bottle.run(host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8766, server_class=Server, quiet=True)
