"""Checking the programs in the list, and updating them one after the other."""
import os
import shutil
import threading
import time
import traceback
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import asdict
from pathlib import Path

from . import links, net, notes, package, releases
from .problems import Problem, Stopped, in_words
from .store import Program, Store

ASK_AGAIN = 24 * 3600  # seconds after which an unchanged feed isn't enough any more
FRESH = 15 * 60  # one click looks for updates first when the last look was longer ago
AT_ONCE = 6  # projects asked at the same time
SPEED_OVER = 3  # seconds
NEWS_ROOM = 10_000  # characters of release notes kept for one program, because they're in the list's file
NEWS_VERSIONS = 10
UPDATING = ("waiting", "downloading", "unzipping")  # what can be happening to a program that's being updated
PASSING = ("network", "limit")  # problems that say nothing about the program itself


class Updater:
    def __init__(self, store: Store, downloads: Path):
        self.store, self._downloads = store, downloads
        self._lock = threading.RLock()
        self._now = {}  # id -> what's happening to it: {"status", "got", "share"}
        self._problems, self._notice = {}, None
        self._done = set()  # updated since Dawn was opened
        self._turn = 0  # goes up when everything has to stop
        self._tasks = 0
        self._run = {"total": 0, "done": 0}  # bytes of all updates in this go
        self._speed = deque()  # (time, bytes that arrived)
        self._drives, self._room = defaultdict(threading.Lock), (0.0, [])
        self._asking = ThreadPoolExecutor(AT_ONCE, "check")
        self._updating = ThreadPoolExecutor(1, "update")
        package.remove(downloads)  # what an interrupted update left

    # Running things

    def _start(self, pool, work, *args):
        with self._lock:
            self._tasks += 1

        def run():
            try:
                work(*args)
            except Stopped:
                pass
            except Exception:
                traceback.print_exc()
            finally:
                with self._lock:
                    self._tasks -= 1
        return pool.submit(run)

    def busy(self) -> bool:
        return self._tasks > 0

    def updating(self) -> bool:
        return any(now["status"] in UPDATING for now in list(self._now.values()))

    def _stopper(self):
        turn = self._turn

        def stop():
            if self._turn != turn:
                raise Stopped
        return stop

    def stop(self) -> None:
        self._turn += 1

    def close(self) -> None:
        self._asking.shutdown(wait=False)  # no new checks
        self.stop()  # the queued ones see this and end; cancelling them would leave _checked waiting for them for ever
        self._asking.shutdown()
        self._updating.shutdown(cancel_futures=True)

    def _save(self) -> None:
        with self._lock:
            self.store.save()

    def _program(self, id: str) -> Program:
        try:
            return self.store.programs[id]
        except KeyError:
            raise Problem("This program isn’t in the list any more.") from None

    def _set(self, id, status, **more) -> None:
        self._now[id] = {"status": status, "got": 0, "share": 0.0, **more}

    # Looking for updates

    def check(self, ids=None) -> list:
        stop, tasks = self._stopper(), []
        with self._lock:
            wanted = [i for i in (self.store.programs if ids is None else ids) if i in self.store.programs and i not in self._now]
            if ids is None:
                self._notice = None
            answers = []
            for id in wanted:
                self._set(id, "checking")
                tasks.append(self._start(self._asking, self._check, id, stop, answers))
        if ids is None and tasks:
            self._start(self._updating, self._checked, tasks, answers, stop)
        return tasks

    def _checked(self, tasks, answers, stop) -> None:
        wait(tasks)
        stop()
        if any(answers):
            self.store.checked = time.time()
            self._save()

    def _check(self, id, stop, answers) -> None:
        program = self.store.programs.get(id)
        try:
            stop()
            if not program:
                return
            folder = Path(program.folder)
            if not folder.is_dir():
                raise Problem("This folder isn’t there. Is its drive connected?")
            self._look(program)
            self._compare(program, folder, stop)
            self._problems.pop(id, None)
            answers.append(True)
        except Stopped:
            pass
        except Exception as e:
            self._failed(program, e)
        finally:
            self._now.pop(id, None)
            self._save()

    def _failed(self, program, e) -> None:
        if not isinstance(e, (Problem, OSError)):
            traceback.print_exc()
        if getattr(e, "code", "") in PASSING and program.newest and program.id not in self._problems:
            self._notice = str(e)
        else:
            self._problems[program.id] = in_words(e)

    def _look(self, program) -> None:
        """Find the newest release."""
        repo, mark = links.parse(program.link), None
        if feed := releases.feed(repo):
            mark = releases.feed_mark(net.get(feed))
            if program.newest and "news" in program.newest and mark == program.feed and time.time() - program.asked < ASK_AGAIN:
                return
        choice = releases.pick(releases.read(repo, net.get(releases.address(repo))), program.kind)
        program.newest = {"version": choice.release.version, "date": choice.release.date, "options": [asdict(f) for f in choice.options],
                          "news": self._news([choice.release, *choice.earlier])}
        if choice.file:
            self._take(program, asdict(choice.file))
        program.feed, program.asked = mark, time.time()

    @staticmethod
    def _news(found) -> list:
        news, room = [], NEWS_ROOM
        for release in found[:NEWS_VERSIONS]:
            text = notes.plain(release.notes, room)
            news.append({"version": release.version, "date": release.date, "text": text})
            room -= len(text)
            if room <= 0 or text.endswith(notes.CUT):
                break
        return news

    @staticmethod
    def _take(program, file) -> None:
        program.newest["file"] = file
        program.newest["mark"] = file["sha256"] or "|".join(str(v) for v in (program.newest["version"], file["name"], file["size"], file["changed"]))

    def _compare(self, program, folder, stop) -> None:
        """Find out what's in a folder that Dawn hasn't updated yet."""
        newest = program.newest
        if "file" not in newest or program.installed or program.compared == newest["mark"]:
            return
        self._set(program.id, "comparing")
        own = hint = None
        try:
            if not newest["file"]["name"].lower().endswith(".zip"):
                raise Problem("Only a ZIP can be looked into from here.", "whole")
            with net.remote_zip(newest["file"]["url"]) as z:
                what = package.contents(z)
            with self._drives[folder.drive.lower()]:
                stop()
                if what.items and package.same(what, folder, stop):
                    self._now_has(program)
                own, hint = package.program_date(what, folder), package.deeper(what, folder)
        except Problem as e:
            if e.code != "whole":
                raise
        program.compared, program.own = newest["mark"], own
        if program.hint != "":
            program.hint = hint and str(hint)

    @staticmethod
    def _now_has(program) -> None:
        program.installed = {k: program.newest[k] for k in ("version", "date", "mark")}

    # Updating

    def update(self, ids=None) -> None:
        """Without ids: everything that has an update and isn't left alone."""
        stop = self._stopper()
        if ids is None:
            looking = any(now["status"] in ("checking", "comparing") for now in list(self._now.values()))
            if looking or time.time() - self.store.checked > FRESH:
                self._start(self._updating, self._check_then_update, self.check(), stop)
            else:
                self._queue([i for i, p in list(self.store.programs.items()) if self._status(p) == "ready"], stop)
            return
        for id in ids:
            program = self._program(id)
            if id in self._now:
                continue
            self._problems.pop(id, None)
            if self._status(program) in ("ready", "alone", "newer") and program.feed != "again":
                self._queue([id], stop)
            else:
                self._start(self._updating, self._check_then_update, self.check([id]), stop, [id])

    def _check_then_update(self, tasks, stop, ids=None) -> None:
        wait(tasks)
        stop()
        wanted = ("ready",) if ids is None else ("ready", "alone")
        self._queue([i for i, p in list(self.store.programs.items()) if (ids is None or i in ids) and self._status(p) in wanted], stop)

    def _queue(self, ids, stop) -> None:
        with self._lock:
            if not self.updating():
                self._run = {"total": 0, "done": 0}
            for id in ids:
                size = self.store.programs[id].newest["file"]["size"] or 0
                self._run["total"] += size
                self._set(id, "waiting")
                self._start(self._updating, self._update, id, stop, size)

    def _update(self, id, stop, size) -> None:
        program, place = self.store.programs.get(id), self._downloads / id
        try:
            stop()
            if not program:
                return
            newest, folder = program.newest, Path(program.folder)
            if not folder.is_dir():
                raise Problem("This folder isn’t there. Is its drive connected?")
            place.mkdir(parents=True, exist_ok=True)
            if package.free(place) < size + package.SPARE:
                raise Problem(f"There isn’t enough room on {place.drive} for the download. Make some room, then try again.")
            archive = place / f"new{Path(newest['file']['name']).suffix.lower()}"
            self._set(id, "downloading")
            self._download(program, archive, stop)
            self._set(id, "unzipping", got=size)
            with self._drives[folder.drive.lower()]:
                what = package.install(archive, folder, lambda share: self._now[id].update(share=share), stop)
            self._now_has(program)
            program.setup, program.hint, program.own = package.setup_in(what.items), None, None
            self._done.add(id)
        except Stopped:
            pass
        except Exception as e:
            if not isinstance(e, (Problem, OSError)):
                traceback.print_exc()
            self._problems[id] = in_words(e)
        finally:
            package.remove(place)
            self._run["done"] += size
            self._now.pop(id, None)
            self._save()

    def _download(self, program, archive, stop) -> None:
        now, before = self._now[program.id], 0

        def show(got):
            nonlocal before
            self._speed.append((time.monotonic(), got - before))
            before = now["got"] = got
        try:
            net.download(releases.File(**program.newest["file"]), archive, show, stop)
        except Problem as e:
            if e.code != "missing":
                raise
            program.feed = "again"  # some projects replace their newest files all the time
            raise Problem("The newest version was replaced a moment ago. Try again.") from None

    # The list

    def add(self, folder: str, link: str) -> str:
        repo = links.parse(link)
        place = self._place(folder)
        if there := self._already(place, repo):
            raise Problem(f"This is in the list already, as {there.name}.")
        name = links.name_for(str(place), repo.name)
        if any(p.name.lower() == name.lower() for p in self.store.programs.values()):
            name = f"{name} ({repo.name})"
        program = self.store.add(Program(name=name, folder=str(place), link=repo.page))
        self._save()
        self.check([program.id])
        return program.id

    def _already(self, place, repo) -> Program | None:
        return next((p for p in list(self.store.programs.values())
                     if p.folder.lower() == str(place).lower() and links.parse(p.link).path.lower() == repo.path.lower()), None)

    def save_list(self, file: Path) -> int:
        return self.store.save_copy(file)

    def load_list(self, file: Path) -> dict:
        """Add the lines of a saved list. The ones that are here already stay as they are."""
        new, already, lines = [], 0, self.store.read_copy(file)
        for line in lines:
            try:
                name, kind, repo = line["name"].strip()[:120], line.get("kind"), links.parse(line["link"])
                place = self._own_folder(Path(line["folder"]))  # it may be missing, such as when its drive isn't connected
                if not name or not isinstance(kind, str | None):
                    continue
            except (Problem, KeyError, TypeError, AttributeError, ValueError):
                continue
            if self._already(place, repo):
                already += 1
            else:
                new.append(self.store.add(Program(name=name, folder=str(place), link=repo.page, kind=kind, alone=line.get("alone") is True)).id)
        if new:
            self._save()
            self.check(new)
        return {"added": len(new), "already": already, "unusable": len(lines) - len(new) - already}

    @staticmethod
    def _place(folder: str) -> Path:
        text = folder.strip().strip('"').strip()
        if not text:
            raise Problem("Choose the folder that the program is in.", "folder")
        place = Path(text)
        if not place.is_absolute() or not place.is_dir():
            raise Problem("That folder doesn’t exist. Choose the folder that has the program’s .exe in it.", "folder")
        return Updater._own_folder(place)

    @staticmethod
    def _own_folder(place: Path) -> Path:
        if not place.is_absolute():
            raise Problem("Give the whole path of the program’s folder.", "folder")
        place = Path(os.path.abspath(place))
        windows = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        if place == Path(place.anchor) or place == windows or windows in place.parents:
            raise Problem("Choose the program’s own folder, not a whole drive or Windows itself.", "folder")
        return place

    def rename(self, id: str, name: str) -> None:
        if name.strip():
            self._program(id).name = name.strip()[:120]
            self._save()

    def leave_alone(self, id: str, on: bool) -> None:
        """Whether "Update all" skips it. Its own button still updates it."""
        with self._lock:
            if on and self._now.get(id, {}).get("status") in UPDATING:
                raise Problem("Dawn is updating this one right now. Wait a moment, or press Stop first.")
            self._program(id).alone = on
        self._save()

    def remove(self, id: str) -> None:
        """Take the line off the list. The program's files stay."""
        with self._lock:
            if id in self._now:
                raise Problem("Dawn is busy with this one. Wait a moment, or press Stop first.")
            self.store.programs.pop(id, None)
            self._problems.pop(id, None)
        self._save()

    def choose(self, id: str, file: str) -> None:
        program = self._program(id)
        chosen = next((o for o in (program.newest or {}).get("options", ()) if o["name"] == file), None)
        if not chosen:
            raise Problem("That file isn’t there any more. Check for updates again.")
        program.kind = releases.shape(file)
        self._take(program, chosen)
        self._save()
        self.check([id])

    def use_hint(self, id: str, yes: bool) -> None:
        program = self._program(id)
        if yes and program.hint:
            program.folder = program.hint
            self.compare_again(id)
        program.hint = None if yes else ""
        self._save()

    def compare_again(self, id: str) -> None:
        """Forget what Dawn knows about the folder and look at its files again."""
        program = self._program(id)
        program.installed = program.compared = program.own = program.setup = None
        self._done.discard(id)
        self.check([id])

    def run_setup(self, id: str) -> None:
        program = self._program(id)
        if program.setup:
            try:
                os.startfile(str(Path(program.folder) / program.setup), cwd=program.folder)
            except OSError as e:
                if e.winerror == 1223:  # they said no when Windows asked
                    return
                raise Problem(f"Windows couldn’t start {program.setup}.") from None
            program.setup = None
            self._save()

    def whats_new(self, id: str) -> list:
        """The newest version's notes, and those of the versions between it and the one in the folder, when that's known."""
        program = self._program(id)
        news, have = (program.newest or {}).get("news", []), program.installed
        since = [n for n in news[1:] if have and releases.seconds(n["date"]) > releases.seconds(have["date"])]
        return [{"version": releases.shown(n["version"]), "date": releases.seconds(n["date"]), "text": n["text"]} for n in news[:1] + since]

    # What the window shows

    def _status(self, program) -> str:
        if now := self._now.get(program.id):
            return now["status"]
        newest = program.newest
        if program.id in self._problems:
            return "problem"
        if not newest:
            return "new"
        if "file" not in newest:
            return "choose"
        if program.installed:
            if program.installed["mark"] != newest["mark"] and newest["date"] >= program.installed["date"]:
                return "alone" if program.alone else "ready"
            return "setup" if program.setup else "done" if program.id in self._done else "current"
        if program.hint:
            return "place"
        if program.own and program.own > releases.seconds(newest["date"]):
            return "newer"
        return "alone" if program.alone else "ready"

    def view(self) -> dict:
        lines = [self._line(p) for p in list(self.store.programs.values())]
        now = time.monotonic()
        while self._speed and self._speed[0][0] < now - SPEED_OVER:
            self._speed.popleft()
        speed = sum(n for _, n in list(self._speed)) / SPEED_OVER
        got = self._run["done"] + sum(p["got"] for p in lines if p["status"] in ("downloading", "unzipping"))
        return {"programs": lines, "busy": self.busy(), "updating": self.updating(), "checked": self.store.checked, "notice": self._notice,
                "speed": speed, "got": got, "total": self._run["total"], "drives": self._free_room()}

    def _line(self, p) -> dict:
        repo, now, newest, file = links.parse(p.link), self._now.get(p.id, {}), p.newest, (p.newest or {}).get("file")
        have = {"version": p.installed and releases.shown(p.installed["version"]),
                "date": releases.seconds(p.installed["date"]) if p.installed else p.own}
        return {"id": p.id, "name": p.name, "folder": p.folder, "project": repo.name, "owner": repo.owner, "site": repo.kind, "page": repo.page,
                "status": self._status(p), "have": have, "got": now.get("got", 0), "share": now.get("share", 0.0),
                "newest": newest and {"version": releases.shown(newest["version"]), "date": releases.seconds(newest["date"]), "size": file and file["size"]},
                "file": file and file["name"],
                "options": [{"name": o["name"], "size": o["size"]} for o in newest["options"]] if newest and len(newest["options"]) > 1 else [],
                "alone": p.alone, "news": len((newest or {}).get("news", ())), "problem": self._problems.get(p.id), "hint": p.hint or None, "setup": p.setup}

    def _free_room(self) -> list:
        when, room = self._room
        if time.monotonic() - when > 5 or not when:
            room = []
            for drive in sorted({Path(p.folder).drive.upper() for p in list(self.store.programs.values())}):
                try:
                    room.append({"drive": drive, "free": shutil.disk_usage(drive + "\\").free})
                except OSError:
                    pass
            self._room = time.monotonic(), room
        return room
