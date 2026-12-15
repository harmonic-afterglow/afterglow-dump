<a href="https://github.com/harmonic-afterglow/afterglow"><img src="src/afterglow_dump/branding/dump-icon.svg" alt="Afterglow Dump" width="100" align="right"></a>


[![Discord](https://img.shields.io/badge/-updates-5865f2?logo=discord&logoColor=white&labelColor=gray)](https://discord.gg/GEUdc2FfRH)
      <h1>Afterglow Dump</h1> <!-- removes underline under the h1 -->


**Back up a Logitech Harmony remote, and make a copy of the backup that is safe to share.**

Afterglow Dump reads the configuration off your remote over USB and saves it as a file:
keep it as your way back to the setup you have now, or send a copy to the
[Afterglow](https://github.com/harmonic-afterglow/afterglow) project, which uses shared
copies to support more remotes. It only reads - nothing is ever written to the remote.
It never connects to the internet and sends nothing anywhere.

> [!WARNING]
> Not affiliated with, endorsed by, or connected to Logitech. *Harmony* and *Logitech*
> are trademarks of Logitech International S.A.

## Download

Get the build for your system from [Releases](../../releases). Nothing else needs installing.

- **Windows** - 10 and 11; a separate build covers Windows 7, 8 and 32-bit Windows.
- **macOS** - 13 Ventura and later, Apple Silicon or Intel; a separate build covers
  macOS 10.13 to 12. The app is not notarized, so the first time go to
  **System Settings > Privacy & Security** and choose **Open Anyway**.
- **Linux** - an AppImage for x86_64 or 64-bit ARM (Ubuntu 20.04, Debian 11 or newer).
  Make it executable (`chmod +x`) and run it.

## Using it

1. Plug the remote in with its USB cable and wait until its screen says it is connected.
2. Press **Back up my remote...** and choose where to save. This file is your remote
   exactly as it is - keep it private.
3. When it is saved, say yes to **make a copy to share**. Already have a backup?
   **Clean an existing backup...** does the same from the file.

If the remote does not answer, Afterglow Dump may ask you to unplug it and plug it back
in; some remotes only listen for a moment after they are plugged in.

**What the copy to share leaves out:** your name, your Logitech account ID and email
addresses, replaced by filler of the same length so nothing else in the file moves. Your
devices, activities and buttons stay - they are what makes the copy useful. For a Harmony
900 or 1100 you can also type the name and email you used with Logitech, and it searches
the whole file for them. If it cannot be sure it found everything, it says so.

## Which remotes?

Any Harmony that connects over USB and whose configuration Concordance can read back
should work. A remote that does not allow reading
its configuration is told apart, and nothing on it is changed.

## Running from source

`pip install -e ".[gui,dev]"`, then `afterglow-dump` to run and `pytest` to test. Backing
up needs libconcord from [Afterglow's Concordance fork](https://github.com/harmonic-afterglow/concordance).

## License

GPL-3.0-or-later. The gear on the settings button is from Google's Material Symbols,
Apache License 2.0 (`src/afterglow_dump/symbols/NOTICE.md`).
