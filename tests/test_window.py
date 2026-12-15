"""The window itself."""
import pytest


def _hints(window):
    from afterglow_dump import app
    return window.findChildren(app.Hint)


def _palette(window, text):
    from afterglow_dump.qt.QtGui import QColor, QPalette
    palette = QPalette()
    for role, colour in ((QPalette.ColorRole.Window, window), (QPalette.ColorRole.WindowText, text)):
        palette.setColor(role, QColor(colour))
    return palette


@pytest.mark.parametrize("window, text", [
    ("#f0f0f0", "#000000"),      # Windows, light
    ("#1e1e1e", "#ffffff"),      # Fusion, dark
    ("#ececec", "#262626"),      # macOS, light
    ("#323232", "#dfdfdf"),      # macOS, dark
    ("#808080", "#8c8c8c"),      # a palette with almost no contrast to give
])
def test_the_quiet_colour_is_between_text_and_window_and_still_readable(qapp, window, text):
    from afterglow_dump import app
    from afterglow_dump.qt.QtGui import QColor
    palette = _palette(window, text)
    quiet = app.quiet_colour(palette)
    against = app.contrast(quiet, QColor(window))
    full = app.contrast(QColor(text), QColor(window))
    assert against >= min(4.5, full - 0.01)
    if full > 7:
        assert against < full, "quieter than the text itself"
        assert quiet not in (QColor(text), QColor(window))


def test_the_quiet_text_is_darker_than_qt_s_placeholder_on_windows_light_palette(qapp):
    from afterglow_dump import app
    from afterglow_dump.qt.QtGui import QColor
    quiet = app.quiet_colour(_palette("#f0f0f0", "#000000"))
    assert app.contrast(quiet, QColor("#f0f0f0")) > app.contrast(QColor("#808080"),
                                                                 QColor("#f0f0f0"))


def test_the_quiet_text_follows_the_system_switching_between_light_and_dark(qapp):
    from afterglow_dump import app
    from afterglow_dump.qt.QtGui import QPalette
    before = QPalette(qapp.palette())
    window = app.Window()
    hints = _hints(window)
    assert len(hints) == 3                       # under each button, and the version
    assert all(not label.styleSheet() for label in hints)
    try:
        for colours in (("#1e1e1e", "#ffffff"), ("#f0f0f0", "#000000")):
            palette = _palette(*colours)
            qapp.setPalette(palette)
            qapp.processEvents()
            for label in hints:
                assert label.palette().color(label.foregroundRole()) == \
                    app.quiet_colour(palette)
    finally:
        qapp.setPalette(before)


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


def test_a_shorter_status_line_leaves_no_gap_whichever_path_set_it(qapp, monkeypatch):
    from afterglow_dump import app, concord
    from afterglow_dump.qt.QtWidgets import QMessageBox
    monkeypatch.setattr(concord, "available", lambda: False)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: None)
    window = app.Window()
    window.show()
    for _ in range(3):
        qapp.processEvents()

    def fitted():
        window.layout().activate()
        return window.layout().totalHeightForWidth(window.width())
    window.do_backup()                           # two lines of status become one
    for _ in range(3):
        qapp.processEvents()
    assert window.status.text().startswith("Backing up is not possible")
    assert window.height() == fitted()
    window._backed_up(None, concord.Cancelled())
    for _ in range(3):
        qapp.processEvents()
    assert window.height() == fitted()
    window.close()
