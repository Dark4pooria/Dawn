# Dawn

Keeps programs up to date that can't do it themselves. Give Dawn a program's folder and its GitHub or GitLab link once. From then on, one click checks everything on your list, downloads what's new and unzips it over the old files. For Windows 11.

![Dawn's list of programs, with one being downloaded](docs/dawn.png)

## Installing it

Download `DawnSetup.exe` from the [latest release](https://github.com/Dark4pooria/Dawn/releases/latest), open it and press **Install**. It adds Dawn to the Start menu.
The usual folder needs no administrator.
To remove it, go to **Windows Settings > Apps > Installed apps**.

The installer isn't signed with a paid certificate, so Windows may warn about a copy that was downloaded from the internet.

## Using it

1. Below the list, choose the folder that has the program's `.exe` in it, and paste the link of its project. Press **Add**.
2. Dawn looks at what you have and says whether there's something newer. This only reads your files.
3. Press **Update all**, or **Update** on one line.

Dawn never checks in the background. It checks when you open it, which you can switch off in **Settings**, and when you press the round arrow or F5.

- **What's new?** Click a program that has an update, and read what changed before you install it. **What's new** in the menu behind the three dots shows it larger.
- **Leave this one alone**, in the same menu, makes **Update all** skip a program. Its own **Update** button still works.
- **Your own files stay.** Only the files in the download are replaced. Settings and saved games that aren't in it are left alone.
- **Folders in the download are understood.** If everything in the ZIP sits in one folder, Dawn copies what's inside it, not the folder itself.
- **Several files for Windows?** Dawn asks once which one is yours, and remembers.
- **Your files are newer than the release?** Then Dawn leaves them, unless you say otherwise.
- **Some projects release a Setup** that builds the program. Dawn puts it in the folder and offers to run it.

It works with projects on GitHub, GitLab and Codeberg that have a ZIP, RAR or 7z file for Windows in their releases.

## Keeping Dawn up to date

Dawn does this itself. When there's a newer version, it's downloaded quietly and checked, and **Restart** appears on the left. If you don't press it, the new version is put in when you close Dawn. Your list and settings stay.

## Your list stays on your PC

The list is a small file in `%LOCALAPPDATA%\Dawn`. Dawn only contacts the sites your programs come from, and GitHub for its own updates.

To keep a copy, for example for a new PC, go to **Settings** and press **Save**. **Load** puts the programs from such a copy in your list. It only adds what's missing, and never removes or changes a line. Dawn then looks in the folders to see which versions you have.

## Building it

You need Windows 11, [Python 3.14](https://www.python.org) and Git.

```powershell
git clone https://github.com/Dark4pooria/Dawn
cd Dawn
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python app.py                     # run it from its source code
.venv\Scripts\python -m unittest discover tests # test it
.\build.ps1                                     # make Dawn\Dawn.exe
.\installer\build.ps1                           # make DawnSetup.exe
```

[docs/design.md](docs/design.md) explains how it works.

**To release a new version,** raise `VERSION` in `engine/__init__.py`, commit it, and push a tag with the same number whose message says what's new:

```powershell
git tag -a v1.0.1 -m "What's new, in a few lines"
git push origin main v1.0.1
```

GitHub then tests it, builds the installer and publishes the release, and every installed Dawn finds it by itself.
