"""The administrator step runs off the interface thread: the window stays alive while
Windows waits at its prompt and the device restarts."""
import threading
import time

import pytest

from afterglow_dump import access, windows_driver


@pytest.fixture
def ticks(qapp):
    """Counts the interface thread's event loop turning while something else runs."""
    from afterglow_dump.qt.QtCore import QTimer
    seen = []
    timer = QTimer()
    timer.timeout.connect(lambda: seen.append(time.monotonic()))
    timer.start(10)
    yield seen
    timer.stop()


def test_the_window_keeps_running_while_windows_waits(ticks, monkeypatch):
    where = []

    def slow(action):
        where.append((action, threading.current_thread() is threading.main_thread()))
        time.sleep(0.5)                          # the prompt left open, the device restarting
        return True, "The remote now uses direct access."
    monkeypatch.setattr(windows_driver, "run_elevated", slow)
    assert access._elevated(None, windows_driver.INSTALL) == (
        True, "The remote now uses direct access.")
    assert where == [("install", False)], "not on the interface thread"
    assert len(ticks) >= 10, "the interface thread went on turning meanwhile"


def test_the_little_window_says_it_is_waiting_and_cannot_be_dismissed(qapp, monkeypatch):
    from afterglow_dump.qt.QtCore import Qt, QTimer
    from afterglow_dump.qt.QtWidgets import QProgressDialog, QPushButton
    seen = {}

    def look():                                  # on the interface thread, mid-wait
        dialog = next(w for w in qapp.topLevelWidgets() if isinstance(w, QProgressDialog))
        seen["text"] = dialog.labelText()
        seen["modal"] = dialog.windowModality() == Qt.WindowModality.WindowModal
        seen["close"] = bool(dialog.windowFlags() & Qt.WindowType.WindowCloseButtonHint)
        seen["buttons"] = len(dialog.findChildren(QPushButton))

    def declined(action):
        time.sleep(0.4)
        return False, windows_driver.CANCELLED
    monkeypatch.setattr(windows_driver, "run_elevated", declined)
    QTimer.singleShot(150, look)
    assert access._elevated(None, "keep-awake") == (False, windows_driver.CANCELLED)
    assert seen == {"text": access.WAITING, "modal": True, "close": False, "buttons": 0}
    assert not [w for w in qapp.topLevelWidgets()
                if isinstance(w, QProgressDialog) and w.isVisible()]


def test_a_step_that_breaks_is_reported_not_left_hanging(qapp, monkeypatch):
    def broken(action):
        raise OSError("no shell32")
    monkeypatch.setattr(windows_driver, "run_elevated", broken)
    assert access._elevated(None, "install") == (False, "OSError: no shell32")
