"""The Windows 7 driver switch (windows_driver._switch_with_own_inf)."""
import tempfile
from pathlib import Path

import pytest

from afterglow_dump import windows_driver


def _a_remote_on(monkeypatch, tmp_path, helper):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))      # not the real temp folder
    monkeypatch.setattr(windows_driver, "remotes", lambda: [
        {"id": "USB\\VID_046D&PID_C11F\\1", "service": "USBLAN", "started": True}])
    monkeypatch.setattr(windows_driver, "_run_helper", helper)


def test_the_folder_of_the_inf_is_removed_when_the_helper_is_done(monkeypatch, tmp_path):
    calls, written = [], []

    def helper(*arguments):
        calls.append(arguments)
        with open(arguments[1], newline="") as stream:           # as the helper reads it
            written.append(stream.read())
        return ""
    _a_remote_on(monkeypatch, tmp_path, helper)
    assert windows_driver._switch_with_own_inf(windows_driver.INSTALL) is True
    verb, inf, ident = calls[0]
    assert verb == "install" and ident.startswith("USB\\VID_")
    assert written[0] == windows_driver.own_inf_text().replace("\n", "\r\n")
    assert not Path(inf).parent.exists() and list(tmp_path.iterdir()) == []


def test_the_folder_goes_when_the_helper_fails_too(monkeypatch, tmp_path):
    def helper(*arguments):
        raise windows_driver.DriverError("refused")
    _a_remote_on(monkeypatch, tmp_path, helper)
    with pytest.raises(windows_driver.DriverError):
        windows_driver._switch_with_own_inf(windows_driver.INSTALL)
    assert list(tmp_path.iterdir()) == []
