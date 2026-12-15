"""Making sure this program may open the remote before it tries.

Windows: a 900, 1000 or 1100 needs Windows' own USB driver ("direct access") instead
of Logitech's, which `windows_driver` switches with one administrator prompt; an older
HID remote has to be kept from being put to sleep (`windows_awake`), one prompt too.
Linux: the signed-in user needs access to the remote's USB device, which a one-line udev
rule gives, installed with one password prompt. macOS needs nothing.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import windows_awake, windows_driver
from .qt.QtCore import QEventLoop, Qt, QTimer
from .qt.QtWidgets import QMessageBox, QProgressDialog

RULE_PATH = "/etc/udev/rules.d/70-afterglow-dump.rules"
RULE = """\
# Lets the signed-in user open a Logitech Harmony remote over USB (Afterglow Dump).
SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_device", ATTR{idVendor}=="046d", ATTR{idProduct}=="c1[1-4][0-9a-f]", TAG+="uaccess"
SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_device", ATTR{idVendor}=="0400", ATTR{idProduct}=="c359", TAG+="uaccess"
"""
TITLE = "Afterglow Dump"


def _harmony_nodes() -> list[Path]:
    """The device files of every Harmony plugged in (Linux)."""
    nodes = []
    for device in Path("/sys/bus/usb/devices").glob("*"):
        try:
            vendor = (device / "idVendor").read_text().strip()
            product = int((device / "idProduct").read_text().strip(), 16)
            bus = int((device / "busnum").read_text())
            number = int((device / "devnum").read_text())
        except (OSError, ValueError):
            continue
        if (vendor == "046d" and 0xC110 <= product <= 0xC14F) or \
                (vendor == "0400" and product == 0xC359):
            nodes.append(Path(f"/dev/bus/usb/{bus:03d}/{number:03d}"))
    return nodes


def _ask(parent, text: str) -> bool:
    return QMessageBox.question(parent, TITLE, text) == QMessageBox.StandardButton.Yes


def _tell(parent, text: str, warn: bool = False) -> None:
    (QMessageBox.warning if warn else QMessageBox.information)(parent, TITLE, text)


def _linux_ready(parent) -> bool:
    blocked = [node for node in _harmony_nodes() if not os.access(node, os.R_OK | os.W_OK)]
    if not blocked:
        return True          # nothing plugged in, or already allowed: let libconcord say
    if not _ask(parent, "This computer does not let programs open the remote yet. Allow "
                        "it? This asks for your password once."):
        return False
    with tempfile.NamedTemporaryFile("w", suffix=".rules", delete=False) as handle:
        handle.write(RULE)
    install = (f'install -Dm644 "$1" {RULE_PATH} && udevadm control --reload-rules '
               f'&& udevadm trigger --subsystem-match=usb --action=change')
    try:
        if not shutil.which("pkexec"):
            _tell(parent, "Run this in a terminal, then try again:\n\n"
                          f"sudo sh -c '{install}' sh {handle.name}")
            return False
        done = subprocess.run(["pkexec", "sh", "-c", install, "sh", handle.name], check=False)
    finally:
        if shutil.which("pkexec"):
            os.unlink(handle.name)
    if done.returncode != 0:
        _tell(parent, "Nothing was changed.")
        return False
    time.sleep(1)
    if any(not os.access(node, os.R_OK | os.W_OK) for node in _harmony_nodes()):
        _tell(parent, "Done. Unplug the remote and plug it back in, then try again.")
        return False
    return True


# "Not now" holds until the window is closed: asking before every backup would be
# nagging. Nothing is stored, so the next start asks again.
_not_now = []
# One remote, and several: (title, text, more, button).
_UNDO = "Nothing else on the PC changes, and it can be put back in Settings (the gear in this window)."
KEEP_ONE = (
    "Keep the remote awake?",
    ("Windows puts this remote to sleep a few seconds after each use, and it answers "
     "again only after it is unplugged and plugged back in."),
    ("Keep it awake changes one power setting of this remote on this USB port, after "
     f"asking for administrator permission. {_UNDO}\n\nWithout it, Afterglow Dump asks "
     "you to unplug the remote and plug it back in when it does not answer."),
    "Keep it awake")
KEEP_SEVERAL = (
    "Keep the remotes awake?",
    ("Windows puts these remotes to sleep a few seconds after each use, and they answer "
     "again only after they are unplugged and plugged back in."),
    ("Keep them awake changes one power setting of each of these remotes on its USB "
     f"port, after asking for administrator permission. {_UNDO}\n\nWithout it, "
     "Afterglow Dump asks you to unplug a remote and plug it back in when it does not "
     "answer."),
    "Keep them awake")
NO_PERMISSION = "Nothing was changed: Windows did not get permission."


WAITING = "Waiting for Windows to allow the change..."
NO_ANSWER = ("Windows did not say whether the change was made. Unplug the remote, plug it "
             "back in, and try again.")


def _elevated(parent, action: str) -> tuple[bool, str]:
    """Do `action` elevated, off the interface thread, with a small window saying it is
    working. `run_elevated` waits for the administrator prompt for as long as it is left
    open and then for the device to restart, up to 15 seconds more: called on the
    interface thread, the window was frozen and Windows called it "Not responding".

    There is no Cancel: the prompt is Windows' own and cannot be taken back from here,
    and once it is answered the change is under way in another process - stopping the
    wait would leave it running with nothing to report it. Saying no at the prompt is
    the way out."""
    dialog = QProgressDialog(WAITING, None, 0, 0, parent)
    dialog.setWindowTitle(TITLE)
    dialog.setWindowModality(Qt.WindowModality.WindowModal)
    dialog.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
    dialog.setMinimumDuration(0)
    dialog.setCancelButton(None)
    outcome = {}
    loop = QEventLoop()

    def work():
        try:
            outcome["result"] = windows_driver.run_elevated(action)
        except Exception as exc:                                   # noqa: BLE001
            outcome["result"] = (False, f"{type(exc).__name__}: {exc}")

    thread = threading.Thread(target=work, name="elevated", daemon=True)
    thread.start()
    timer = QTimer()
    timer.timeout.connect(lambda: loop.quit() if not thread.is_alive() else None)
    timer.start(100)
    dialog.show()
    loop.exec()
    timer.stop()
    dialog.close()
    dialog.deleteLater()
    return outcome.get("result") or (False, NO_ANSWER)


def _sleepers() -> list[dict]:
    """The plugged-in remotes Windows puts to sleep; none off Windows."""
    try:
        return windows_awake.remotes()
    except Exception:                                              # noqa: BLE001
        return []


def _offer_to_keep_awake(parent) -> None:
    """Offer to stop Windows putting a HID remote to sleep. The backup goes ahead
    either way: without it the window asks for the remote to be plugged in again when
    it has stopped answering."""
    found = _sleepers()
    if _not_now or not windows_awake.needs_step(found):
        return
    several = sum(1 for remote in found if not remote["awake"]) > 1
    title, text, more, button = KEEP_SEVERAL if several else KEEP_ONE
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setText(text)
    box.setInformativeText(more)
    keep = box.addButton(button, QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    if box.clickedButton() is not keep:
        _not_now.append(True)
        return
    ok, message = _elevated(parent, windows_awake.KEEP_AWAKE)
    # Said only when it did not happen: when it did, the backup that follows shows it.
    if message == windows_driver.CANCELLED:
        _tell(parent, NO_PERMISSION)
    elif not ok:
        _tell(parent, f"Nothing was changed.\n\n{message}", warn=True)


def _windows_ready(parent) -> bool:
    _offer_to_keep_awake(parent)
    try:
        found = windows_driver.remotes()
    except Exception:                                              # noqa: BLE001
        return True
    if not windows_driver.needs_switch(found):
        return True
    on = " and ".join(sorted({windows_driver.describe(remote) for remote in found}))
    if not _ask(
            parent, f"The remote is connected through {on}. Afterglow Dump talks to it "
            "directly over USB instead, using a driver that comes with Windows - faster "
            "and more reliable than Logitech's.\n\nTurn on direct access? Windows asks "
            "for administrator permission once."):
        return True          # Logitech's driver may still work
    ok, message = _elevated(parent, windows_driver.INSTALL)
    if message == windows_driver.CANCELLED:
        return True
    if not ok:
        _tell(parent, f"Direct access was not turned on.\n\n{message}", warn=True)
    return True


def ready(parent) -> bool:
    """Whether to go ahead with a backup, after offering whatever access is missing."""
    if sys.platform.startswith("linux"):
        return _linux_ready(parent)
    if sys.platform == "win32":
        return _windows_ready(parent)
    return True
