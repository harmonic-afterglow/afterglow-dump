"""The settings button, its gear, and the one setting behind it."""
import sys

import pytest

from afterglow_dump import access, windows_awake, windows_driver

A_688 = r"USB\VID_0400&PID_C359\5&1487BDB9&0&2"
OTHER_PORT = r"USB\VID_0400&PID_C359\5&1487BDB9&0&3"


class Pc:
    """The remotes plugged in and whether each is kept awake; the elevated step changes
    them as Windows would, or refuses."""

    def __init__(self, monkeypatch, awake):
        self.awake = dict(awake)
        self.asked = []
        self.answer = None
        monkeypatch.setattr(windows_awake.sys, "platform", "win32")
        monkeypatch.setattr(access, "_sleepers", self.remotes)
        monkeypatch.setattr(access, "_elevated", self.elevated)

    def remotes(self):
        return [{"id": instance, "awake": awake} for instance, awake in self.awake.items()]

    def elevated(self, parent, action):
        self.asked.append(action)
        if self.answer is not None:
            return self.answer
        for instance in self.awake:
            self.awake[instance] = action == windows_awake.KEEP_AWAKE
        return True, "done"


def test_the_gear_is_one_path_that_closes_and_fills_its_box(qapp):
    from afterglow_dump import symbols
    path, box = symbols._drawing("settings")
    assert (box.width(), box.height()) == (960, 960)
    bounds = path.boundingRect()
    assert box.contains(bounds) and bounds.width() > 700 and bounds.height() > 700
    from afterglow_dump.qt.QtCore import QPointF
    assert path.contains(QPointF(482, -480)), "the dot in the middle"
    assert not path.contains(QPointF(672, -480)), "the gap between the dot and the gear"
    assert not path.contains(QPointF(5, -5)), "outside the gear"


def test_the_path_reader_knows_the_commands_and_refuses_the_rest(qapp):
    from afterglow_dump import symbols
    path = symbols.parse("M10 10h20v20H10Zm5 5q5 0 5 5t-5 5")
    assert path.boundingRect().getRect() == (10, 10, 20, 20)
    with pytest.raises(ValueError):
        symbols.parse("M0 0c1 1 2 2 3 3")
    with pytest.raises(ValueError):
        symbols.parse("M0 0L5")
    with pytest.raises(KeyError):
        symbols.icon("no-such-icon")


def test_the_gear_is_drawn_in_the_palette_s_colour_and_follows_it(qapp):
    from afterglow_dump import symbols
    from afterglow_dump.qt.QtCore import QSize
    from afterglow_dump.qt.QtGui import QColor, QPalette
    before = QPalette(qapp.palette())

    def drawn():
        image = symbols.icon("settings").pixmap(QSize(48, 48)).toImage()
        solid = [image.pixelColor(x, y) for x in range(48) for y in range(48)
                 if image.pixelColor(x, y).alpha() == 255]
        assert len(solid) > 200 and image.pixelColor(0, 0).alpha() == 0
        return {colour.name() for colour in solid}
    try:
        for colour in ("#102030", "#f0e0d0"):
            palette = QPalette(before)
            palette.setColor(QPalette.ColorRole.ButtonText, QColor(colour))
            qapp.setPalette(palette)
            assert drawn() == {colour}
    finally:
        qapp.setPalette(before)


def test_the_package_carries_the_icon_with_its_licence_and_notice():
    from afterglow_dump import symbols
    assert {"settings.svg", "LICENSE", "NOTICE.md"} <= {f.name for f in symbols.FOLDER.iterdir()}
    assert "Apache License" in (symbols.FOLDER / "LICENSE").read_text(encoding="utf-8")
    notice = " ".join((symbols.FOLDER / "NOTICE.md").read_text(encoding="utf-8").split())
    assert "Material Symbols" in notice and "Apache License 2.0" in notice


@pytest.mark.parametrize("platform, shown", [("win32", True), ("linux", False),
                                             ("darwin", False)])
def test_the_button_is_there_only_where_there_is_something_to_set(qapp, monkeypatch,
                                                                  platform, shown):
    from afterglow_dump import app
    monkeypatch.setattr(windows_awake.sys, "platform", platform)
    window = app.Window()
    assert (window.settings is not None) == shown
    if shown:
        assert window.settings.toolTip() == "Settings"
        assert window.settings.accessibleName() == "Settings"
        assert window.settings.width() == window.settings.height()
        assert not window.settings.icon().isNull()
        window._busy(True)
        assert not window.settings.isEnabled(), "not while the remote is being read"
        window._busy(False)
        assert window.settings.isEnabled()


def test_on_macos_the_button_is_a_native_push_button_elsewhere_a_tool_button(qapp,
                                                                           monkeypatch):
    from afterglow_dump import settings
    from afterglow_dump.qt.QtWidgets import QPushButton, QToolButton
    monkeypatch.setattr(sys, "platform", "darwin")
    assert isinstance(settings.button(), QPushButton)
    monkeypatch.setattr(sys, "platform", "win32")
    assert isinstance(settings.button(), QToolButton)


def test_the_dialog_shows_what_is_so(qapp, monkeypatch):
    from afterglow_dump import settings
    pc = Pc(monkeypatch, {})
    dialog = settings.SettingsDialog()
    assert not dialog.keep.isEnabled() and not dialog.keep.isChecked()
    assert dialog.state.text() == settings.NONE
    pc.awake[A_688] = False                       # plugged in while it is open
    dialog.refresh()
    assert dialog.keep.isEnabled() and not dialog.keep.isChecked()
    assert dialog.state.text() == settings.ASLEEP
    pc.awake[A_688] = True
    dialog.refresh()
    assert dialog.keep.isChecked() and dialog.state.text() == settings.AWAKE
    pc.awake[OTHER_PORT] = False
    dialog.refresh()
    assert not dialog.keep.isChecked()
    assert dialog.state.text() == settings.ASLEEP_SEVERAL.format(asleep=1, count=2)


def test_ticking_and_unticking_ask_windows_for_the_two_changes(qapp, monkeypatch):
    from afterglow_dump import settings
    pc = Pc(monkeypatch, {A_688: False})
    dialog = settings.SettingsDialog()
    dialog.keep.click()
    assert pc.asked == ["keep-awake"]
    assert dialog.keep.isChecked() and dialog.state.text() == settings.AWAKE
    assert dialog.said.text() == "done" and not dialog.said.isHidden()
    dialog.keep.click()
    assert pc.asked == ["keep-awake", "allow-sleep"]
    assert not dialog.keep.isChecked() and dialog.state.text() == settings.ASLEEP


def test_a_refused_permission_leaves_the_box_as_it_was_and_says_so(qapp, monkeypatch):
    from afterglow_dump import settings
    pc = Pc(monkeypatch, {A_688: False})
    pc.answer = (False, windows_driver.CANCELLED)
    dialog = settings.SettingsDialog()
    dialog.keep.click()
    assert not dialog.keep.isChecked(), "it shows what is so, not what was asked"
    assert dialog.said.text() == access.NO_PERMISSION
    pc.answer = (False, "Windows could not list the USB devices.")
    dialog.keep.click()
    assert dialog.said.text() == "Nothing was changed. Windows could not list the USB devices."
    assert not dialog.keep.isChecked()


def test_every_line_of_it_is_plain_ascii():
    from afterglow_dump import settings
    for text in (settings.TITLE, settings.TIP, settings.KEEP, settings.WHY, settings.NONE,
                 settings.AWAKE, settings.ASLEEP, settings.AWAKE_SEVERAL,
                 settings.ASLEEP_SEVERAL):
        assert text.isascii()
