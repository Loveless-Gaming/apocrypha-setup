# Apocrypha Setup

The source of the Windows app on [apocrypha.guide/setup](https://apocrypha.guide/setup). It reads your LoreRim mod list and makes a setup file, so [Apocrypha](https://apocrypha.guide) can mark the mods you added and show console IDs for your load order.

## What it does

1. Finds your LoreRim folder (the one with `ModOrganizer.exe`) and your Mod Organizer profile.
2. Downloads the standard LoreRim data from apocrypha.guide and keeps a copy in `%LOCALAPPDATA%\Apocrypha`.
3. Reads your plugins and compares them with that data.
4. Saves the result as `overlay-<name>.json.gz` in `Documents\Apocrypha`.
5. Opens apocrypha.guide in your browser and hands it the file from your own PC (`127.0.0.1`, a random port, only for a few minutes).

It only reads your LoreRim folder. Nothing in it is changed, and the app uploads nothing.

## Run it from the source

You need Windows and Python 3 from [python.org](https://www.python.org/downloads/) (we use 3.15).

```
py -m pip install lz4
py setup_app.py
```

## Compile it yourself

You also need the C++ tools from [Visual Studio Build Tools](https://visualstudio.microsoft.com/downloads/) ("Desktop development with C++").

```
py -m pip install -r requirements.txt
py build.py
```

The program ends up in `build\release\Apocrypha Setup`, with a zip of it next to that folder. This is the script our own download is built with. Your file won't have the same SHA-256 as ours, because the compiler writes things like the build time into it.

## Where to look

| File | What it does |
|---|---|
| `setup_app.py` | The window |
| `lrdb/setupjob.py` | Finds LoreRim, downloads the data, saves the file, hands it to the site. All network code is here |
| `lrdb/profile.py` | Reads the Mod Organizer profile |
| `lrdb/esp.py`, `bsa.py`, `strings.py` | Read plugins, archives and text tables |
| `lrdb/build.py`, `entities.py`, `builderdata.py`, `alchemy.py`, `food.py` | Turn the records into items, spells, perks and so on |
| `lrdb/emit.py` | Compares your setup with standard LoreRim |
| `lrdb/tables.py`, `gamedata.py` | Lists of names and numbers the game uses |

A few comments mention files of the website. Those aren't part of this repo; the app doesn't need them.

## License

Copyright (C) 2026 Loveless Gaming. Free software under the [GNU General Public License, version 3](LICENSE), without any warranty. It covers the code in this repo, not the Apocrypha website, its data or its artwork.

The lists in `lrdb/tables.py` are generated from [Mutagen](https://github.com/Mutagen-Modding/Mutagen) (GPL-3.0).

Fan-made. Not made or endorsed by Bethesda or the LoreRim team. Made with AI assistance (Claude).
