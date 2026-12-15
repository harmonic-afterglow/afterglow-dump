"""A QApplication for the tests of the window, with no screen."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qapp():
    try:
        from afterglow_dump.qt.QtWidgets import QApplication
    except ImportError:
        pytest.skip("no Qt binding installed")
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def no_real_devices(monkeypatch):
    """No test sees the machine's own USB devices: on a Windows PC with a remote plugged
    in, a test that reached the offers opened a real dialog and never returned."""
    from afterglow_dump import access, windows_awake, windows_driver
    monkeypatch.setattr(windows_awake, "_present", lambda idents: [])
    monkeypatch.setattr(windows_driver, "remotes", list)
    monkeypatch.setattr(windows_driver, "run_elevated",
                        lambda action: pytest.fail(f"asked Windows to {action}"))
    monkeypatch.setattr(access, "_not_now", [])
