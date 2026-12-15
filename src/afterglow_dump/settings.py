"""The settings button and what it opens.

There is one setting, and only on Windows: whether Windows may put an older HID remote
to sleep (`windows_awake`). So the button is shown only there - on Linux and macOS it
would open an empty dialog.
"""
from __future__ import annotations

import sys

from . import access, symbols, windows_awake, windows_driver
from .qt.QtCore import QSize, QTimer
from .qt.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
)

TITLE = "Settings"
TIP = "Settings"
KEEP = "Keep the remote awake while it is plugged in"
WHY = ("Windows puts an older Harmony to sleep a few seconds after each use, and it "
       "answers again only after it is unplugged and plugged back in. This changes one "
       "power setting of the remote on the USB port it is plugged into, after asking for "
       "administrator permission. Nothing else on the PC changes.")
NONE = ("No remote that Windows puts to sleep is plugged in. Plug the remote in to "
        "change this.")
AWAKE = "The remote that is plugged in is kept awake."
ASLEEP = "Windows may put the remote that is plugged in to sleep."
AWAKE_SEVERAL = "The {count} remotes that are plugged in are kept awake."
ASLEEP_SEVERAL = "Windows may put {asleep} of the {count} remotes that are plugged in to sleep."


def applicable() -> bool:
    """Whether there is anything to set on this system."""
    return windows_awake.applicable()


def button(parent=None):
    """The small square button with the gear. A tool button, except on macOS: there a
    tool button outside a toolbar is drawn as an old square bevelled box beside the
    rounded push buttons, so it is a native push button with only an icon."""
    gear = symbols.icon("settings")
    if sys.platform == "darwin":
        made = QPushButton(gear, "", parent)
        made.setIconSize(QSize(16, 16))
        side = made.sizeHint().height()
        made.setFixedSize(side, side)
    else:
        made = QToolButton(parent)
        made.setIcon(gear)
        side = QPushButton("X").sizeHint().height()
        made.setIconSize(QSize(side * 5 // 8, side * 5 // 8))
        made.setFixedSize(side, side)
    made.setToolTip(TIP)
    made.setAccessibleName(TIP)
    return made


def describe(found: list[dict]) -> str:
    """One line on the remotes plugged in."""
    asleep = sum(1 for remote in found if not remote["awake"])
    if not found:
        return NONE
    if len(found) == 1:
        return ASLEEP if asleep else AWAKE
    if not asleep:
        return AWAKE_SEVERAL.format(count=len(found))
    return ASLEEP_SEVERAL.format(asleep=asleep, count=len(found))


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(TITLE)
        layout = QVBoxLayout(self)
        self.keep = QCheckBox(KEEP)
        self.keep.clicked.connect(self._change)
        layout.addWidget(self.keep)
        self.state = QLabel()
        self.state.setWordWrap(True)
        layout.addWidget(self.state)
        from .app import Hint
        layout.addWidget(Hint(WHY))
        self.said = QLabel()
        self.said.setWordWrap(True)
        self.said.setVisible(False)
        layout.addWidget(self.said)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.setFixedWidth(self.fontMetrics().averageCharWidth() * 62)
        self._changing = False
        self.refresh()
        # A remote plugged in or out while this is open shows without reopening it.
        self._watch = QTimer(self)
        self._watch.timeout.connect(self.refresh)
        self._watch.start(2000)

    def refresh(self):
        if self._changing:
            return
        found = access._sleepers()
        self.keep.setEnabled(bool(found))
        self.keep.setChecked(bool(found) and all(remote["awake"] for remote in found))
        self.state.setText(describe(found))

    def _change(self, checked: bool):
        action = windows_awake.KEEP_AWAKE if checked else windows_awake.ALLOW_SLEEP
        self._changing = True
        try:
            ok, message = access._elevated(self, action)
        finally:
            self._changing = False
        if message == windows_driver.CANCELLED:
            message = access.NO_PERMISSION
        elif not ok:
            message = f"Nothing was changed. {message}"
        self.said.setText(message)
        self.said.setVisible(True)
        self.refresh()                   # the box shows what is so, not what was asked


def open_settings(parent=None) -> None:
    SettingsDialog(parent).exec()
