<h1 align="center"><a href="https://apocrypha.guide/setup"><img src=".github/readme/banner.png" width="100%" alt="Apocrypha Setup"></a></h1>

<p align="center">
  <a href="https://apocrypha.guide/setup"><img src=".github/readme/btn-download.png" height="40" alt="Download"></a>
  <a href="https://apocrypha.guide"><img src=".github/readme/btn-open-apocrypha.png" height="40" alt="Open Apocrypha"></a>
  <a href="#compile-it-yourself"><img src=".github/readme/btn-compile-it.png" height="40" alt="Compile it"></a>
  <a href="https://discord.gg/qcmgVa2Fx6"><img src=".github/readme/btn-discord.png" height="40" alt="Discord"></a>
</p>

A small Windows app that reads your LoreRim mod list and makes a setup file, so [Apocrypha](https://apocrypha.guide) can mark the mods you added and show console IDs for your load order.

This page holds the source code. The finished program is on [apocrypha.guide/setup](https://apocrypha.guide/setup), with its SHA-256 and VirusTotal results.

## <img src=".github/readme/ico-tools.png" width="28" alt=""> What it does

1. Finds your LoreRim folder (the one with `ModOrganizer.exe`) and your Mod Organizer profile.
2. Downloads the standard LoreRim data from apocrypha.guide and keeps a copy in `%LOCALAPPDATA%\Apocrypha`.
3. Reads your plugins and compares them with that data.
4. Saves the result as `overlay-<name>.json.gz` in `Documents\Apocrypha`.
5. Opens apocrypha.guide in your browser and hands it the file from your own PC (`127.0.0.1`, a random port, only for a few minutes).

## <img src=".github/readme/ico-shield.png" width="28" alt=""> Before you download

- **It reads, it doesn't change.** Nothing in your LoreRim folder is touched.
- **It uploads nothing.** It goes online only to download the standard LoreRim data from apocrypha.guide.
- **It isn't signed.** Windows may show a blue "Windows protected your PC" window the first time: click **More info**, then **Run anyway**.

## <img src=".github/readme/ico-start.png" width="28" alt=""> Run it from the source

You need Windows and Python 3 from [python.org](https://www.python.org/downloads/) (we use 3.15).

```
py -m pip install lz4
py setup_app.py
```

<a name="compile-it-yourself"></a>

## <img src=".github/readme/ico-start.png" width="28" alt=""> Compile it yourself

You also need the C++ tools from [Visual Studio Build Tools](https://visualstudio.microsoft.com/downloads/) ("Desktop development with C++").

```
py -m pip install -r requirements.txt
py build.py
```

The program ends up in `build\release\Apocrypha Setup`, with a zip of it next to that folder. This is the script our own download is built with. Your file won't have the same SHA-256 as ours, because the compiler writes things like the build time into it.

## <img src=".github/readme/ico-folder.png" width="28" alt=""> Where to look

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

## <img src=".github/readme/ico-talk.png" width="28" alt=""> Questions and bugs

Ask in the [Loveless Gaming Discord](https://discord.gg/qcmgVa2Fx6).

## <img src=".github/readme/ico-scroll.png" width="28" alt=""> License

© 2026 Loveless Gaming. Free software under the [GNU General Public License, version 3](LICENSE), without any warranty. It covers the code in this repo, not the Apocrypha website, its data or its artwork, and not the pictures on this page.

The lists in `lrdb/tables.py` are generated from [Mutagen](https://github.com/Mutagen-Modding/Mutagen) (GPL-3.0).

---

Made with AI assistance (Claude), with artwork made in Google Gemini. This is a fan-made tool: it isn't made or endorsed by Bethesda or by the LoreRim team.

<p align="center"><a href="https://apocrypha.guide"><img src=".github/readme/footer.png" width="100%" alt="apocrypha.guide"></a></p>
