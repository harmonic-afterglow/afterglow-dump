"""The window itself."""


def _hints(window):
    from afterglow_dump.qt.QtGui import QPalette
    from afterglow_dump.qt.QtWidgets import QLabel
    return [label for label in window.findChildren(QLabel)
            if label.foregroundRole() == QPalette.ColorRole.PlaceholderText]


def test_the_quiet_text_takes_its_colour_from_the_palette_so_it_follows_dark_and_light(qapp):
    from afterglow_dump import app
    from afterglow_dump.qt.QtGui import QColor, QPalette
    window = app.Window()
    hints = _hints(window)
    assert len(hints) == 3                       # under each button, and the version
    assert all(not label.styleSheet() for label in hints)
    # a live switch: the palette changes under the open window
    dark = QPalette(qapp.palette())
    dark.setColor(QPalette.ColorRole.PlaceholderText, QColor(200, 200, 200))
    window.setPalette(dark)
    role = hints[0].foregroundRole()
    assert hints[0].palette().color(role) == QColor(200, 200, 200)


def test_without_libconcord_backing_up_says_so_before_asking_for_anything(qapp, monkeypatch):
    from afterglow_dump import access, app, concord
    from afterglow_dump.qt.QtWidgets import QFileDialog, QMessageBox
    asked, said = [], []
    monkeypatch.setattr(concord, "available", lambda: False)
    monkeypatch.setattr(access, "ready", lambda parent: asked.append("access") or True)
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *a, **k: asked.append("file") or ("", ""))
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, text: said.append(text))
    window = app.Window()
    window.do_backup()
    assert asked == []                           # no driver step, no file to choose
    assert said == [app.NO_LIBRARY]
    assert "libconcord" in said[0] and "plugged in" not in said[0]
    assert window.backup.isEnabled() and window.share.isEnabled()


def test_a_missing_library_found_later_is_not_blamed_on_the_cable(qapp, monkeypatch):
    from afterglow_dump import app, concord
    from afterglow_dump.qt.QtWidgets import QMessageBox
    said = []
    monkeypatch.setattr(QMessageBox, "critical", lambda _p, _t, text: said.append(text))
    window = app.Window()
    window._backed_up(None, concord.NotAvailable("libconcord was not found."))
    assert said == ["libconcord was not found."]


def test_any_other_failure_still_says_to_check_the_remote(qapp, monkeypatch):
    from afterglow_dump import app, concord
    from afterglow_dump.qt.QtWidgets import QMessageBox
    said = []
    monkeypatch.setattr(QMessageBox, "critical", lambda _p, _t, text: said.append(text))
    window = app.Window()
    window._backed_up(None, concord.RemoteError("Could not identify the remote: error 1"))
    assert "Check the remote is plugged in" in said[0]


def test_the_window_grows_for_the_ask_and_shrinks_back_when_it_goes(qapp):
    from afterglow_dump import app, concord
    window = app.Window()
    window.show()
    said = window.status.text()
    window._fit()
    qapp.processEvents()
    qapp.processEvents()
    idle = window.height()
    window._busy(True)
    window._waiting(concord.REPLUG_ASK)
    qapp.processEvents()
    qapp.processEvents()
    assert window.height() > idle + window.ask.height() // 2
    window._busy(False)
    window.status.setText(said)
    qapp.processEvents()
    qapp.processEvents()
    assert abs(window.height() - idle) <= 2
    window.close()
