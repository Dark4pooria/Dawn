# How Dawn works

A one-click updater for programs that can't update themselves. Every line in it is a **folder** and a **repository
link**. Dawn finds the newest release, downloads its ZIP, and puts what's inside over what's in the folder.

## Rules

- Keep it simple: only put the unzipped contents into the folder. No old versions, no history, no "never replace" list.
  Files that the ZIP doesn't have, such as a program's own settings, are left alone.
- **Root folder:** if everything in the ZIP sits in one single folder, that folder is opened first and only what's in it
  is copied. If that again holds just one folder, go one deeper. Folders and files side by side mean there is no root folder.
- The folder in a line is the one that holds the program's .exe. If it's in a folder further down, Dawn asks.
- Never go back to an older version. If the files in a folder are newer than the release, leave them.
- Tests never write into a real program's folder.

## How it's made

Python and pywebview, with the page in `ui/`.

| Part | Job |
|---|---|
| `engine/links.py` | Understands a repository link (GitHub, GitLab, Codeberg), and gives a program its name |
| `engine/releases.py` | Asks for the releases and picks the file for Windows |
| `engine/notes.py` | Turns a release's notes into plain lines |
| `engine/package.py` | What's in a ZIP, the root folder rule, comparing with a folder, putting it in |
| `engine/net.py` | Downloading, and reading a ZIP's table of contents without downloading it |
| `engine/store.py` | The list, saved so that a crash can't damage it |
| `engine/updater.py` | Checks and updates the lines, one download at a time |
| `engine/itself.py` | Keeps Dawn itself up to date |
| `engine/api.py`, `engine/window.py`, `ui/`, `app.py` | The window, which draws its own title bar |
| `installer/` | `DawnSetup.exe` and `Uninstall.exe` |

## Which file

The newest normal release that has a file for Windows. If there is none, the newest test release that isn't a nightly.
Names for Linux, Mac, Android, ARM, source code, diagnostics and the like are skipped. When several files are left, Dawn
asks once and remembers the kind of file. Another one can be chosen later from the line's menu.

## What's new

The answer with the releases also has each release's notes. Dawn keeps those of the newest version and the ones just
before it, at most 10,000 characters for a program, in the list's file. The window shows the notes of every version since
the one in the folder, or only the newest when it doesn't know which one that is. Notes are Markdown and web code
written by strangers, so the engine turns them into plain text first, and the page never treats them as code.

## Leave this one alone

A line with this switch on has the status "Left alone" instead of "Update ready", so **Update all** passes it over. Dawn
still checks it and shows the newest version, and the line's own button still updates it.

## A copy of the list

It holds what the person gave or chose: name, folder, link, kind of file and "Leave this one alone". It doesn't hold the versions,
because by the time it's loaded, the folders can hold something else. Dawn compares the files again instead. Loading only
adds lines. A line whose folder isn't there is kept, because its drive may just not be connected.

## Checking without using up GitHub

GitHub answers 60 questions an hour. So Dawn reads each project's news feed, which has no such limit, and only asks for
the releases when the feed has changed or the last answer is over a day old.

## What a folder has now

The first time, Dawn compares the folder with the ZIP's table of contents (every file's size and checksum), without
downloading; twelve files at once, because a virus scanner makes each one wait. All the same: it's up to date. Different,
and the program's .exe is newer than the release: leave it. Different otherwise: update ready. After an update Dawn
knows, because it did it.

## Safe on a PC that may crash

A download is checked (size, SHA-256 when the site gives one, and the ZIP's own checksums). New files are unpacked in a
`.dawn-new` folder inside the program's folder first, and only then moved into place, so a file is never half written.
A line counts as updated only after the last file is in, so an interrupted update simply runs again.

## Updating Dawn itself

Every release has a small `update.json` with its version, and the size and SHA-256 of `DawnSetup.exe`. Dawn reads it when
it opens and with every check, downloads a newer installer, and only keeps it if the size and SHA-256 are right. **Restart**
closes Dawn and starts the installer, which opens the new Dawn. Closing Dawn without it installs the new version silently.

The installer unpacks everything beside the old files first. It then moves the old ones aside and the new ones in. If a
file is in use, all of it is turned back, so there's never a mix of two versions.
