# Afterglow Dump

Back up a Logitech Harmony remote, and make a copy of the backup that is safe to share.

Made by the [Afterglow](https://github.com/harmonic-afterglow/afterglow) project, which
builds configurations for Harmony remotes now that Logitech's service is gone. Copies
people share help it support more remotes.

## Using it

1. Plug the remote in with its USB cable and wait until its screen says it is connected.
2. Press **Back up my remote...** and choose where to save. This is your remote exactly as
   it is: keep it, it is how you get back to where you started. It is private.
3. When the backup is saved, it offers to **make a copy to share**. For a Harmony 900 or
   1100 you can type the name and email you used with Logitech (optional) so it can look
   for them everywhere; no other remote's configuration records them, so for those it
   does not ask.

If the remote does not answer, it says so after a few seconds. Some remotes only listen
for a moment after they are plugged in: it then asks you to unplug the remote and plug it
back in, and connects the moment it is back. Cancel stops the wait.

On Windows the usual reason is that Windows puts an older Harmony to sleep a few seconds
after it was last used, and those remotes do not wake up again until they are plugged in
anew. When such a remote is plugged in, Afterglow Dump offers to **keep it awake**: one
power setting of that remote on that USB port, changed after Windows asks for
administrator permission. Nothing else on the PC changes. The gear button in the window
opens **Settings**, where it can be turned on and off, with the remote plugged into the
same USB port. The same from a Command Prompt opened as administrator:
`afterglow-dump-windows-x86_64.exe --usb-driver allow-sleep` (or `keep-awake`); and
Settings > Remote connection in Afterglow does it too.

Already have a backup? **Clean an existing backup...** makes the copy to share from it.

Afterglow Dump never connects to the internet and sends nothing anywhere: you decide
what to share, and with whom.

## What the copy to share leaves out

Your name, your Logitech account ID and email addresses. Your devices, activities and
buttons stay - they are what makes a copy useful.

- In the zip-based format of the Harmony 900, 1000 and 1100, it cleans the places the
  owner is recorded, and any name, email, phone, address or account field. Only the 900's
  and 1100's configurations have been found to record the owner.
- In every format it then searches the whole file for what it found and for what you
  typed, as whole words and in the text encodings these files use.
- Everything is replaced by a filler of exactly the same length, so nothing else in the
  file moves.

If the format is one it does not know, or it found nothing in the usual places, it tells
you it cannot be sure it found everything - check with whoever you share it with.

## Download

Get the file for your system from the [Releases](../../releases) page. Nothing else
needs installing.

- **Windows** (`afterglow-dump-windows-x86_64.exe`): run it. For a Harmony 900, 1000 or
  1100 it offers to turn on *direct access* the first time: it then talks to the remote
  through a USB driver that comes with Windows, which is faster and more reliable than
  Logitech's. Windows asks for administrator permission once. Needs Windows 10 or later.
- **Windows 7 and 8, or 32-bit Windows** (`afterglow-dump-windows7-x86.exe`): the same,
  on Qt 5, for Windows 7 SP1 and anything newer. Windows 7 has no ready-made entry for
  direct access, so there it brings a small driver file of Afterglow's for Windows' own
  USB driver; it is not signed, so Windows asks once whether to install it anyway.
- **macOS** (`afterglow-dump-macos-arm64.zip` for Apple Silicon, `-x86_64.zip` for
  Intel, both for macOS 13 Ventura and later; `-x86_64-legacy.zip` for a Mac on macOS
  10.13 High Sierra to 12, built for Intel - an Apple Silicon Mac on macOS 11 or 12 runs
  it through Rosetta): unzip it and open the app - no need to move it to
  Applications. It is not notarized, so the first time macOS refuses: go to System
  Settings > Privacy & Security (System Preferences > Security & Privacy before macOS 13)
  and choose Open Anyway.
- **Linux** (`afterglow-dump-linux-x86_64.AppImage`, or `-aarch64.AppImage` for 64-bit
  ARM): an AppImage, which runs on Ubuntu 20.04, Debian 11 and anything newer. Make it
  executable (`chmod +x afterglow-dump-linux-x86_64.AppImage`) and run it. Where FUSE is
  missing, run it with `--appimage-extract-and-run`. If the remote cannot be opened yet,
  it offers to allow it, which asks for your password once.

Every Harmony remote that connects over USB and that Concordance can read should work.
It has been tested with a Harmony 900; Afterglow, which reads remotes the same way, has
read many more.

## Command line

    afterglow-dump --backup my-remote.ezhex
    afterglow-dump --share my-remote.ezhex my-copy.ezhex [--name "Your Name"] [--email you@example.com]

## Building

Needs Python 3.11 or later with PyQt6 (the `gui` extra) or, for the legacy builds,
PyQt5 (`gui-legacy`; `AFTERGLOW_DUMP_QT=pyqt5` picks it when both are installed); the
command line needs neither. And libconcord from Afterglow's fork of
Concordance ([harmonic-afterglow/concordance](https://github.com/harmonic-afterglow/concordance),
branch `usbnet-link`), which reaches the Harmony 900, 1000 and 1100 over USB without any
driver. `.github/workflows/build.yml` builds for every system and architecture Afterglow
does, with Afterglow's scripts in `packaging/`.

    pip install -e ".[gui,dev]"
    pytest

The Linux AppImage is built in an Ubuntu 20.04 container, so that it runs on older
systems too:

    podman run --rm -v "$PWD:/src" -w /src ubuntu:20.04 packaging/linux/build-bundle.sh

The icon is drawn in `src/afterglow_dump/branding/dump-icon.svg`, with its own simpler
drawings for 16, 24 and 32 px (`dump-icon-16.svg` and so on); `packaging/make-icons.sh`
makes the `.png`, `.ico` and `.icns` from them.

## License

GPL-3.0-or-later. The gear on the settings button is from Google's Material Symbols,
Apache License 2.0 (`src/afterglow_dump/symbols/NOTICE.md`).
