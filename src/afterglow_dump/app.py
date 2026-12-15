"""The window: back up the remote, and make a copy to share."""
from __future__ import annotations

import datetime
import sys
import threading
from pathlib import Path

from . import __version__, access, clean, concord, settings
from .qt import prepare_application
from .qt.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal
from .qt.QtGui import QColor, QGuiApplication, QIcon, QImageReader, QPalette, QPixmap
from .qt.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStyle,
    QVBoxLayout,
    QWidget,
)

TITLE = "Afterglow Dump"
NO_OWNER = (
    "This remote's configuration does not record its owner's name or Logitech account, so "
    "there was nothing personal of that kind to remove. The copy was still searched for "
    "email addresses.")
NO_LIBRARY = (
    "This copy of Afterglow Dump cannot reach a remote: the part that talks to it over "
    "USB (libconcord) is missing. Nothing is wrong with the remote or the cable.\n\n"
    "Use the download from the releases page, which includes it. Cleaning an existing "
    "backup works in this copy as it is.")
UNKNOWN_FORMAT = (
    "Afterglow Dump did not find your details where it knows to look, so it searched the "
    "whole file instead. It cannot promise it found every place they are kept - check "
    "with the person you share it with first.")


def _luminance(colour: QColor) -> float:
    def channel(value: int) -> float:
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    return (0.2126 * channel(colour.red()) + 0.7152 * channel(colour.green())
            + 0.0722 * channel(colour.blue()))


def contrast(one: QColor, other: QColor) -> float:
    """The contrast ratio of two colours, 1 to 21, as WCAG counts it."""
    lighter, darker = sorted((_luminance(one), _luminance(other)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def quiet_colour(palette: QPalette) -> QColor:
    """The colour of the quiet text: the palette's text colour taken most of the way
    from its window colour, and further if that is what it takes to keep 4.5 to 1
    against the window. Qt's own placeholder colour is the text at half strength, which
    on Windows' light palette came out paler than the fixed grey it replaced."""
    text = palette.color(QPalette.ColorRole.WindowText)
    window = palette.color(QPalette.ColorRole.Window)
    share = 0.6
    while True:
        mixed = QColor(*(round(t * share + w * (1 - share)) for t, w in (
            (text.red(), window.red()), (text.green(), window.green()),
            (text.blue(), window.blue()))))
        if share >= 1 or contrast(mixed, window) >= 4.5:
            return mixed
        share = min(1.0, share + 0.05)


class Hint(QLabel):
    """Quieter text under a button. Its colour is made from the palette, not a fixed
    grey: it reads on a dark window as on a light one, and is made again when the
    system switches between them while the window is open."""

    def __init__(self, text: str):
        super().__init__(text)
        self.setWordWrap(True)
        self._colouring = False
        self._colour()

    def _colour(self):
        self._colouring = True
        try:
            # Only this one colour is the label's own: the rest stays inherited, so a
            # change of the application's palette still reaches it.
            palette = QPalette()
            palette.setColor(QPalette.ColorRole.WindowText,
                             quiet_colour(QGuiApplication.palette()))
            self.setPalette(palette)
        finally:
            self._colouring = False

    def changeEvent(self, event):
        if not self._colouring and event.type() in (
                QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            self._colour()
        super().changeEvent(event)


def _hint(text: str) -> QLabel:
    return Hint(text)


class ExtraDialog(QDialog):
    """The person's name and email, to search for as well. Both optional."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Make a copy to share")
        layout = QVBoxLayout(self)
        intro = QLabel("Afterglow Dump removes your name, Logitech account ID and email "
                       "addresses. To be thorough, type the name and email you used with "
                       "Logitech too - it searches the whole file for them. Both optional.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self.name, self.email = QLineEdit(), QLineEdit()
        form.addRow("Your name", self.name)
        form.addRow("Your email", self.email)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Continue")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> tuple[str, ...]:
        name, email = self.name.text().strip(), self.email.text().strip()
        # A full name is also searched for word by word.
        return tuple(value for value in (name, email, *name.split()) if value)


class Ask(QFrame):
    """Something the person has to do before the backup can go on - unplug the remote,
    plug it back in - set apart from the status line: a framed box with the warning
    sign, what to do in bold and why under it. As a line of the status text it read
    like the progress messages around it, and the backup sat waiting unnoticed."""

    def __init__(self):
        super().__init__()
        self.setFrameShape(QFrame.Shape.StyledPanel)
        row = QHBoxLayout(self)
        sign = QLabel()
        side = self.fontMetrics().height() * 2
        sign.setPixmap(self.style().standardIcon(
            QStyle.StandardPixmap.SP_MessageBoxWarning).pixmap(side, side))
        sign.setAlignment(Qt.AlignmentFlag.AlignTop)
        row.addWidget(sign)
        words = QVBoxLayout()
        self.what, self.why = QLabel(), QLabel()
        font = self.what.font()
        font.setBold(True)
        self.what.setFont(font)
        for label in (self.what, self.why):
            label.setWordWrap(True)
            words.addWidget(label)
        row.addLayout(words, 1)
        self.setVisible(False)

    def ask(self, what: str, why: str):
        self.what.setText(what)
        self.why.setText(why)
        self.setVisible(True)


class _Signals(QObject):
    status = pyqtSignal(str)
    wait = pyqtSignal(str)
    finished = pyqtSignal(object, object)       # result, error


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.last_dump: Path | None = None
        self._target: Path | None = None
        self.signals = _Signals()
        self.signals.status.connect(self._say)
        self.signals.wait.connect(self._waiting)
        self.signals.finished.connect(self._backed_up)

        layout = QVBoxLayout(self)
        self.status = QLabel("Plug your Harmony in with its USB cable, wait for its screen "
                             "to say it is connected, then press Back up my remote.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.ask = Ask()
        layout.addWidget(self.ask)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)      # Windows keeps room for one otherwise
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.cancel = QPushButton("Cancel")
        self.cancel.setVisible(False)
        self.cancel.clicked.connect(self._cancel)
        layout.addWidget(self.cancel)

        self.backup = QPushButton("Back up my remote...")
        self.backup.setDefault(True)
        self.backup.clicked.connect(self.do_backup)
        layout.addWidget(self.backup)
        layout.addWidget(_hint("Saves your remote exactly as it is - keep that file "
                               "private. Then it offers to make a copy you can share."))
        layout.addSpacing(8)
        self.share = QPushButton("Clean an existing backup...")
        self.share.clicked.connect(lambda: self.do_share())
        layout.addWidget(self.share)
        layout.addWidget(_hint("Already have a backup? Make a copy of it to share, with "
                               "your name, account ID and email addresses removed."))
        layout.addSpacing(8)
        foot = QHBoxLayout()
        foot.addWidget(_hint(f"Version {__version__}"), 1)
        # Only where there is something to set: nothing on Linux and macOS.
        self.settings = settings.button() if settings.applicable() else None
        if self.settings is not None:
            self.settings.clicked.connect(lambda: settings.open_settings(self))
            foot.addWidget(self.settings)
        layout.addLayout(foot)
        self.setFixedWidth(self.fontMetrics().averageCharWidth() * 62)

    def _fit(self):
        """As tall as what is showing needs, and no taller. The window grows by itself
        when the ask, the bar and Cancel appear, but nothing made it shrink when they
        went: it stayed tall, the lines under the buttons spread over the gap. After
        the pending show and hide events, hence the timer."""
        def fit():
            self.layout().activate()
            self.resize(self.width(), self.layout().totalHeightForWidth(self.width()))
        QTimer.singleShot(0, fit)

    def _status(self, text: str):
        """Set the status line, and fit the window to it: a shorter line than the one
        before left a gap under it otherwise (first seen on the missing-libconcord
        path, where two lines become one)."""
        self.status.setText(text)
        self._fit()

    def _say(self, text: str):
        """An ordinary status line: whatever was being asked for has happened."""
        self.ask.setVisible(False)
        self._status(text)

    def _waiting(self, text: str):
        """What libconcord's wait says: an ask to replug stands out, the rest is status."""
        what = concord.replug_ask(text)
        if what is None:
            self._say(text)
            return
        self.ask.ask(what, text)
        self._status("Waiting for the remote.")

    def _busy(self, busy: bool):
        if not busy:
            self.ask.setVisible(False)
        self.backup.setEnabled(not busy)
        self.share.setEnabled(not busy)
        if self.settings is not None:            # not while the remote is being read:
            self.settings.setEnabled(not busy)   # the change restarts the device
        self.progress.setVisible(busy)
        self.cancel.setVisible(busy)
        self.cancel.setEnabled(True)
        self._fit()

    def _cancel(self):
        self.cancel.setEnabled(False)
        self._status("Cancelling...")
        concord.cancel()

    # backing up -------------------------------------------------------------------------
    def do_backup(self):
        # Asked first: without the library there is no use in the driver step or in
        # choosing where to save, and the failure after them blamed the cable.
        if not concord.available():
            self._status("Backing up is not possible with this copy of Afterglow "
                                "Dump.")
            QMessageBox.warning(self, TITLE, NO_LIBRARY)
            return
        if not access.ready(self):
            return
        stamp = datetime.datetime.now().astimezone().date().isoformat()
        target, _ = QFileDialog.getSaveFileName(
            self, "Save the backup", str(Path.home() / f"harmony-backup-{stamp}.ezhex"),
            "Harmony configuration (*.ezhex)")
        if not target:
            return
        self._target = Path(target)
        self._busy(True)
        self._status("Connecting to the remote... (this can take up to 20 seconds)")

        def work():
            try:
                result = concord.dump(self._target,
                                      lambda stage, *_: self.signals.status.emit(f"{stage}..."),
                                      self.signals.wait.emit)
                self.signals.finished.emit(result, None)
            except Exception as exc:                               # noqa: BLE001
                self.signals.finished.emit(None, exc)
        threading.Thread(target=work, daemon=True).start()

    def _backed_up(self, identity, error):
        self._busy(False)
        if isinstance(error, concord.Cancelled):
            self._status("Cancelled. Nothing was saved.")
            return
        if error:
            self._status("The backup did not work.")
            said = str(error)
            # a remote with nothing to read, or a message that already says what to try,
            # gets no "check it is plugged in"
            if said not in (concord.DAMAGED, concord.UNREADABLE) \
                    and concord.NOT_CONNECTED not in said \
                    and not isinstance(error, concord.NotAvailable):
                said += ("\n\nCheck the remote is plugged in and its screen says it is "
                         "connected, then try again.")
            QMessageBox.critical(self, TITLE, said)
            return
        self.last_dump = self._target
        self._status(f"Saved a backup of your {identity['model']} "
                            f"({identity['bytes']:,} bytes) to {self._target.name}.")
        answer = QMessageBox.question(self, TITLE, "Your backup is saved. Make a copy to "
                                      "share as well?")
        if answer == QMessageBox.StandardButton.Yes:
            self.do_share(self._target)

    # sharing ----------------------------------------------------------------------------
    def do_share(self, source: Path | None = None):
        if source is None:
            start = str(self.last_dump.parent) if self.last_dump else str(Path.home())
            name, _ = QFileDialog.getOpenFileName(
                self, "Choose a backup to make a shareable copy of", start,
                "Harmony configuration (*.ezhex *.EZHex);;All files (*)")
            if not name:
                return
            source = Path(name)
        # Only a 900's or 1100's configuration records its owner: nobody else is asked.
        extra_values: tuple[str, ...] = ()
        if clean.records_owner(source):
            extra = ExtraDialog(self)
            if not extra.exec():
                return
            extra_values = extra.values()
        target, _ = QFileDialog.getSaveFileName(
            self, "Save the copy to share",
            str(source.parent / f"{source.stem}-shareable.ezhex"),
            "Harmony configuration (*.ezhex)")
        if not target:
            return
        try:
            result = clean.make_shareable(source, target, extra_values)
        except (clean.NotShareable, ValueError, OSError) as exc:
            QMessageBox.critical(self, TITLE, str(exc))
            return
        self._status(f"Saved {Path(target).name}.")
        removed = "\n".join(f"- {line}" for line in result.lines()) or "- Nothing was found"
        if not result.records_owner:
            found = (f"Removed from the copy:\n\n{removed}\n\n" if result.lines() else "")
            QMessageBox.information(self, TITLE, f"{found}{NO_OWNER}\n\nIt is safe to share.")
        elif result.known_format:
            QMessageBox.information(self, TITLE, f"Removed from the copy:\n\n{removed}"
                                    "\n\nIt is safe to share.")
        else:
            QMessageBox.warning(self, TITLE, f"Removed from the copy:\n\n{removed}\n\n"
                                + UNKNOWN_FORMAT)


def window_icon() -> QIcon:
    """The window icon: every size in dump-icon.ico, each from its own drawing.

    On X11 without the 256 px one: X11 drops a window icon bigger than one request,
    which 256 x 256 alone is, and the window then has none at all. On Wayland only the
    256 px one: there (KDE Plasma, Qt 6.11) the title bar shows any of them with
    coloured fringes at its edges, smaller ones more.
    """
    branding = Path(__file__).parent / "branding"
    platform = QGuiApplication.platformName()
    frames = []
    reader = QImageReader(str(branding / "dump-icon.ico"))
    for index in range(reader.imageCount()):
        reader.jumpToImage(index)
        frame = reader.read()
        if not frame.isNull():
            frames.append(frame)
    if not frames or platform.startswith("wayland"):
        return QIcon(str(branding / "dump-icon.png"))
    icon = QIcon()
    for frame in frames:
        if platform != "xcb" or frame.width() <= 128:
            icon.addPixmap(QPixmap.fromImage(frame))
    return icon


def set_application_icon(app) -> None:
    """The icon windows and the taskbar show. Not in the macOS app: there Qt's window
    icon becomes the Dock's, over the icon the bundle carries for macOS (the Icon
    Composer one, compiled into it), and a Mac title bar shows no icon anyway. Run from
    source on a Mac there is no bundle icon, so it is still set: better than Python's."""
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        return
    app.setWindowIcon(window_icon())


def main():
    prepare_application()
    app = QApplication([])
    app.setApplicationName(TITLE)
    app.setDesktopFileName("afterglow-dump")
    set_application_icon(app)
    window = Window()
    window.show()
    return app.exec()
